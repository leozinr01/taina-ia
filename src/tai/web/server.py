# Chat web local da Tainá.
# Sobe um site em http://localhost:8000 com as secoes:
#   - Consultar: pergunta e a IA acha o caso parecido (ou diz "nao sei"), mostrando o caso-fonte.
#   - Registrar: cadastra um atendimento novo, que ja fica disponivel para consulta.
#   - Casos / Perguntas / Manuais / Cadastro.
# Usa Ollama (modelos locais) + banco SQLite. Tudo roda local.
# Rodar:  python -m tai   e abrir http://localhost:8000

import json, secrets, sys, time, re
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .. import db as banco, search as busca, ai as ia  # banco de dados, busca (RAG) e IA local

# A pagina (HTML/CSS/JS) mora num template separado.
PAGINA = (Path(__file__).resolve().parent / "templates" / "index.html").read_text(encoding="utf-8")

# Sessoes em memoria: token -> {"u": usuario, "exp": timestamp}. (Num sistema real, ficaria no servidor/BD.)
SESSOES = {}
SESSAO_TTL = 12 * 3600          # a sessao expira em 12 h

# Memoria de conversa por sessao: token -> [(papel, texto), ...] (ultimos turnos).
HISTORICO = {}
MAX_HIST = 6                    # guarda ate 3 trocas (user+assistente)

# Rate limiting do login (por IP): no maximo N falhas numa janela de tempo.
_LOGIN_FALHAS = {}              # ip -> [timestamps de falhas recentes]
LOGIN_MAX_FALHAS = 8
LOGIN_JANELA = 300              # 5 min

# Tamanho maximo do corpo de um POST (protege contra upload/payload gigante -> DoS de memoria).
MAX_BODY = 25 * 1024 * 1024     # 25 MB (suficiente para PDFs de manual)

# Limites de relevancia: caso (historico) e trecho de manual.
LIMITE_RELEVANCIA = 0.62
LIMITE_MANUAL = 0.52

def _login_bloqueado(ip):
    agora = time.time()
    recentes = [t for t in _LOGIN_FALHAS.get(ip, []) if agora - t < LOGIN_JANELA]
    _LOGIN_FALHAS[ip] = recentes
    return len(recentes) >= LOGIN_MAX_FALHAS

def _registrar_falha_login(ip):
    _LOGIN_FALHAS.setdefault(ip, []).append(time.time())

def _fmt_historico(hist):
    if not hist:
        return ""
    linhas = [f"{'Usuário' if papel=='user' else 'Tainá'}: {texto}" for papel, texto in hist[-MAX_HIST:]]
    return "CONVERSA ATE AGORA:\n" + "\n".join(linhas) + "\n\n"

def rotear(pergunta, hist):
    # UMA chamada ao modelo: classifica a intencao, acha o segmento e reescreve a pergunta
    # como consulta independente (resolve "disso", "e a causa?", referencias ao contexto).
    segs = banco.listar_segmentos()
    prompt = (
        "Voce e o roteador da Taina, assistente de manutencao industrial. "
        "Leia a CONVERSA e a ULTIMA MENSAGEM e devolva SOMENTE um JSON com 3 campos:\n"
        "- intencao: 'pergunta' (duvida tecnica, sobre maquina/defeito/caso/manual), "
        "'comando' (pedido de ACAO: registrar, agendar, marcar, abrir) ou "
        "'conversa' (saudacao, agradecimento, bate-papo). Na duvida, use 'pergunta'.\n"
        f"- segmento: um de [{', '.join(segs)}] ou \"\".\n"
        "- busca: a ULTIMA MENSAGEM reescrita como pergunta COMPLETA e independente "
        "(troque pronomes/referencias pelo assunto real da conversa).\n"
        'Responda so o JSON. Ex.: {"intencao":"pergunta","segmento":"Mecanica","busca":"qual a causa do aquecimento da injetora 02?"}\n\n'
        f"{_fmt_historico(hist)}"
        f"ULTIMA MENSAGEM: {pergunta}\nJSON:"
    )
    intencao, segmento, consulta = "pergunta", None, pergunta
    try:
        r = ia.responder(prompt)
        m = re.search(r"\{.*\}", r, re.S)
        d = json.loads(m.group(0)) if m else {}
        intencao = d.get("intencao", "pergunta")
        if intencao not in ("pergunta", "comando", "conversa"):
            intencao = "pergunta"
        seg = (d.get("segmento") or "").strip()
        segmento = next((s for s in segs if s.lower() == seg.lower()), None)
        consulta = (d.get("busca") or "").strip() or pergunta
    except Exception:
        pass
    return intencao, segmento, consulta

def _prompt_caso(pergunta, achados, hist):
    trechos = "\n\n".join(texto for _id, nota, texto in achados)
    return (
        "Voce e a Taina, assistente de manutencao. Responda SOMENTE com base nos casos abaixo. "
        "Resuma em 1 ou 2 frases o que foi feito, citando o numero do CASO. "
        "Se os casos nao respondem a pergunta, diga: 'sem informacao nos casos'. "
        "Nunca invente. Responda em portugues, curto.\n\n"
        f"{_fmt_historico(hist)}"
        f"CASOS ENCONTRADOS:\n{trechos}\n\n"
        f"PERGUNTA DO TECNICO: {pergunta}\n\nRESPOSTA:"
    )

def _prompt_manual(pergunta, man, hist):
    blocos = "\n\n".join(f"[{t} · pág {p}]\n{tx}" for (_n, t, p, tx) in man[:3])
    return (
        "Voce e a Taina, assistente de manutencao. Responda à pergunta USANDO SO os trechos de manual abaixo. "
        "Deixe claro que a informacao veio do manual. Se os trechos nao respondem, diga que nao encontrou. "
        "Responda em portugues, curto.\n\n"
        f"{_fmt_historico(hist)}"
        f"TRECHOS DO MANUAL:\n{blocos}\n\n"
        f"PERGUNTA: {pergunta}\n\nRESPOSTA:"
    )

def _prompt_conversa(pergunta, hist):
    return (
        "Voce e a Taina, assistente de manutencao industrial. Responda em portugues, de forma "
        "breve e cordial. NAO invente informacoes tecnicas; se for um problema de maquina, "
        "peca para a pessoa descrever o defeito.\n\n"
        f"{_fmt_historico(hist)}"
        f"Usuario: {pergunta}\nTaina:"
    )

def preparar_consulta(pergunta, empresa_id=None, hist=None):
    # Roteia a intencao (com memoria) e, se for pergunta, faz a RECUPERACAO (RAG) usando a
    # consulta reescrita. Devolve o 'prompt' a gerar (ou uma resposta fixa); a geracao fica
    # separada, para ser transmitida (streaming).
    hist = hist or []
    intencao, seg, consulta = rotear(pergunta, hist)

    if intencao == "conversa":
        return {"intencao": "conversa", "segmento": None, "fonte": None, "fonte_manual": None,
                "prompt": _prompt_conversa(pergunta, hist), "resposta": None}

    if intencao == "comando":
        return {"intencao": "comando", "segmento": seg, "fonte": None, "fonte_manual": None,
                "prompt": None,
                "resposta": "Entendi um pedido de acao (como registrar ou agendar). Ainda nao "
                            "executo acoes — isso esta chegando. Por enquanto posso consultar o "
                            "historico e os manuais pra voce."}

    achados = busca.buscar(consulta, k=3, segmento=seg, empresa_id=empresa_id)
    man = banco.buscar_manual(consulta, k=3, empresa_id=empresa_id)
    tem_caso = bool(achados) and achados[0][1] >= LIMITE_RELEVANCIA
    tem_manual = bool(man) and man[0][0] >= LIMITE_MANUAL

    if tem_caso:
        f = banco.obter(achados[0][0])
        fonte = {"numero": f["id"], "maquina": f["maquina"], "data": f["data"],
                 "defeito": f["defeito"], "causa": f["causa"], "pecas": f["pecas"],
                 "solucao": f["solucao"], "tecnico": f["tecnico"],
                 "setor": f["setor"], "status": f["status"], "nota": achados[0][1]} if f else None
        return {"intencao": "pergunta", "segmento": seg, "fonte": fonte, "fonte_manual": None,
                "prompt": _prompt_caso(pergunta, achados, hist), "resposta": None}

    if tem_manual:
        nota, titulo, pagina, trecho = man[0]
        fonte_manual = {"titulo": titulo, "pagina": pagina, "trecho": trecho, "nota": nota}
        return {"intencao": "pergunta", "segmento": seg, "fonte": None, "fonte_manual": fonte_manual,
                "prompt": _prompt_manual(pergunta, man, hist), "resposta": None}

    return {"intencao": "pergunta", "segmento": seg, "fonte": None, "fonte_manual": None,
            "prompt": None, "resposta": "Nao encontrei caso parecido registrado."}

def perguntar_ia(pergunta, empresa_id=None, hist=None):
    # Versao sem streaming (uso programatico). A rota /perguntar usa o streaming.
    plano = preparar_consulta(pergunta, empresa_id, hist)
    resposta = ia.responder(plano["prompt"]) if plano["prompt"] else plano["resposta"]
    return {"resposta": resposta, "fonte": plano["fonte"],
            "fonte_manual": plano["fonte_manual"], "segmento": plano["segmento"]}

# ---------- ACOES: fluxo guiado de "registrar caso" (por texto ou voz) ----------
# Maquina de estados por sessao. Deterministico (nao depende do modelo), logo confiavel.
FLUXO = {}   # token -> {"passo": str, "dados": {...}}

_GATILHO_REGISTRAR = re.compile(
    r"\b(registr\w*|cadastr\w*|anot\w*|lan[çc]\w*|abrir)\b.{0,25}\b(caso|atendimento|ocorr[êe]ncia|defeito|conserto|manuten[çc][ãa]o)\b"
    r"|\bnovo (caso|atendimento)\b", re.I)
_SIM = re.compile(r"\b(sim|pode|confirmo|isso|ok|certo|claro|registra|manda|beleza)\b", re.I)
_NAO = re.compile(r"\b(n[ãa]o|cancela\w*|refaz\w*|esquece\w*|deixa)\b", re.I)

def _plano_fluxo(texto):
    return {"intencao": "acao", "segmento": None, "fonte": None, "fonte_manual": None,
            "prompt": None, "resposta": texto, "fluxo": True}

def _resolver_maquina(nome, empresa_id):
    # Casa o nome falado com uma maquina cadastrada (da empresa do usuario).
    est = banco.listar_estrutura(empresa_id)
    maqs = [(m, s) for e in est for s in e.get("setores", []) for m in s.get("maquinas", [])]
    alvo = (nome or "").strip().lower()
    for m, s in maqs:
        if m["nome"].strip().lower() == alvo:
            return m, s
    for m, s in maqs:
        if alvo and (alvo in m["nome"].lower() or m["nome"].lower() in alvo):
            return m, s
    return None, None

def processar_fluxo(tok, pergunta, usuario):
    # Devolve um 'plano' se esta mensagem inicia OU continua um fluxo de acao; senao None.
    if not tok:
        return None
    msg = (pergunta or "").strip()
    estado = FLUXO.get(tok)

    if estado is None:
        if _GATILHO_REGISTRAR.search(msg):
            FLUXO[tok] = {"passo": "maquina", "dados": {}}
            return _plano_fluxo("Vamos registrar um caso. Em qual máquina? (diga 'cancelar' para desistir)")
        return None

    if _NAO.search(msg) and estado["passo"] != "confirma":
        FLUXO.pop(tok, None)
        return _plano_fluxo("Ok, cancelei o registro.")

    passo, dados = estado["passo"], estado["dados"]
    if passo == "maquina":
        m, s = _resolver_maquina(msg, usuario.get("empresa_id"))
        if not m:
            return _plano_fluxo(f"Não encontrei a máquina “{msg}”. Diga o nome como está no cadastro, ou 'cancelar'.")
        dados.update(maquina_id=m["id"], maquina=m["nome"], setor=s["nome"])
        estado["passo"] = "defeito"
        return _plano_fluxo(f"Máquina: {m['nome']}. Qual é o defeito?")
    if passo == "defeito":
        dados["defeito"] = msg
        estado["passo"] = "solucao"
        return _plano_fluxo("Anotado. E qual foi a solução (o que resolveu)?")
    if passo == "solucao":
        dados["solucao"] = msg
        estado["passo"] = "confirma"
        resumo = (f"Máquina: {dados['maquina']}\nDefeito: {dados['defeito']}\nSolução: {dados['solucao']}")
        return _plano_fluxo("Confere o caso:\n" + resumo + "\n\nPosso registrar? (sim / não)")
    if passo == "confirma":
        if _SIM.search(msg):
            try:
                n = banco.inserir(maquina=dados["maquina"], defeito=dados["defeito"],
                                  solucao=dados["solucao"], tecnico=usuario["nome"],
                                  setor=dados.get("setor", ""), maquina_id=dados.get("maquina_id"))
            except Exception as e:
                FLUXO.pop(tok, None)
                print(f"[erro] registrar caso: {e}", file=sys.stderr)
                return _plano_fluxo("Deu um erro ao registrar. Tente de novo mais tarde.")
            FLUXO.pop(tok, None)
            return _plano_fluxo(f"Pronto! Registrei como CASO {n:03d}. Já dá para consultar.")
        if _NAO.search(msg):
            FLUXO.pop(tok, None)
            return _plano_fluxo("Beleza, não registrei. É só pedir de novo quando quiser.")
        return _plano_fluxo("Só confirmando: posso registrar o caso? Responda 'sim' ou 'não'.")

    FLUXO.pop(tok, None)   # estado inesperado: reseta
    return None

class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, cookie=None):
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode("utf-8"))

    def _token(self):
        bruto = self.headers.get("Cookie", "")
        for parte in bruto.split(";"):
            if parte.strip().startswith("sessao="):
                return parte.strip()[7:]
        return None

    def _usuario(self):
        # Le o token do cookie e devolve o usuario logado (se a sessao nao expirou), ou None.
        tok = self._token()
        if not tok:
            return None
        ent = SESSOES.get(tok)
        if not ent:
            return None
        if time.time() > ent["exp"]:
            SESSOES.pop(tok, None)
            return None
        return ent["u"]

    def _erro_interno(self, e):
        # Loga o detalhe no servidor, mas devolve mensagem generica (nao vaza interno).
        print(f"[erro] {self.path}: {e}", file=sys.stderr)
        self._json({"erro": "Erro interno ao processar a solicitacao."})

    def _pode_mexer(self, usuario, emp_alvo):
        # Usuario global (empresa_id None) mexe em tudo; os demais, so na sua empresa
        # (ou em itens sem empresa). Mesma regra da leitura (banco.visivel).
        return banco.visivel(emp_alvo, usuario.get("empresa_id"))

    def do_GET(self):
        if self.path == "/eu":
            u = self._usuario()
            self._json({"logado": bool(u), "usuario": u}); return
        u = self._usuario()
        emp = u.get("empresa_id") if u else None
        if self.path == "/stats":
            self._json(banco.resumo()); return
        if self.path == "/casos":
            casos = [{k: v for k, v in c.items() if k != "embedding"}
                     for c in banco.listar() if banco.visivel(c.get("empresa_id"), emp)]
            self._json({"casos": casos}); return
        if self.path == "/conversas":
            self._json({"conversas": banco.listar_conversas(100, emp)}); return
        if self.path == "/estrutura":
            self._json({"empresas": banco.listar_estrutura(emp)}); return
        if self.path == "/segmentos":
            self._json({"segmentos": banco.listar_segmentos()}); return
        if self.path == "/manuais":
            self._json({"manuais": banco.listar_manuais(emp)}); return
        self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(PAGINA.encode("utf-8"))

    def do_POST(self):
        # Content-Length confiavel + teto de tamanho (protege contra payload gigante -> DoS).
        try:
            tam = int(self.headers.get("Content-Length", 0))
        except (TypeError, ValueError):
            self._json({"erro": "Content-Length invalido."}); return
        if tam < 0 or tam > MAX_BODY:
            self._json({"erro": "Corpo da requisicao grande demais."}); return
        try:
            corpo = json.loads(self.rfile.read(tam) or b"{}")
        except (ValueError, json.JSONDecodeError):
            self._json({"erro": "JSON invalido."}); return
        if not isinstance(corpo, dict):
            self._json({"erro": "Formato invalido."}); return

        ip = self.client_address[0] if self.client_address else "?"

        # --- login / logout nao exigem sessao ---
        if self.path == "/login":
            if _login_bloqueado(ip):
                self._json({"ok": False, "erro": "Muitas tentativas. Tente novamente em alguns minutos."}); return
            u = banco.autenticar(corpo.get("usuario",""), corpo.get("senha",""))
            if not u:
                _registrar_falha_login(ip)
                self._json({"ok": False, "erro": "Usuário ou senha inválidos."}); return
            _LOGIN_FALHAS.pop(ip, None)   # zera as falhas no login bem-sucedido
            token = secrets.token_hex(24)
            SESSOES[token] = {"u": u, "exp": time.time() + SESSAO_TTL}
            self._json({"ok": True, "usuario": u},
                       cookie=f"sessao={token}; Path=/; HttpOnly; SameSite=Lax")
            return
        if self.path == "/logout":
            tok = self._token()
            if tok:
                SESSOES.pop(tok, None)
                HISTORICO.pop(tok, None)
                FLUXO.pop(tok, None)
            self._json({"ok": True}, cookie="sessao=; Path=/; Max-Age=0"); return

        # --- daqui para baixo, precisa estar logado ---
        usuario = self._usuario()
        if not usuario:
            self._json({"erro": "Precisa entrar.", "naoLogado": True}); return

        if self.path == "/registrar":
            try:
                # a maquina e o setor vem do cadastro (pela maquina escolhida); o tecnico, do login
                maquina_id = corpo.get("maquina_id")
                maq_nome, setor_nome = corpo.get("maquina",""), corpo.get("setor","")
                mid = int(maquina_id) if maquina_id else None
                if mid is not None:
                    m = banco.obter_maquina(mid)
                    if not m:
                        self._json({"erro": "Máquina não encontrada."}); return
                    # so registra em maquina da propria empresa (evita IDOR entre empresas)
                    if not self._pode_mexer(usuario, banco.empresa_da_maquina(mid)):
                        self._json({"erro": "Sem permissão para esta máquina."}); return
                    maq_nome, setor_nome = m["nome"], (m.get("setor_nome") or "")
                n = banco.inserir(maquina=maq_nome, defeito=corpo.get("defeito",""),
                                  solucao=corpo.get("solucao",""), causa=corpo.get("causa",""),
                                  pecas=corpo.get("pecas",""), tecnico=usuario["nome"],
                                  setor=setor_nome, segmento=corpo.get("segmento",""),
                                  maquina_id=mid)
                self._json({"numero": n})
            except Exception as e:
                self._erro_interno(e)
        elif self.path in ("/empresa", "/setor", "/maquina", "/maquina_edit"):
            # cadastro da estrutura: so o supervisor mexe
            if usuario["papel"] != "supervisor":
                self._json({"erro": "Só o supervisor pode editar o cadastro."}); return
            try:
                if self.path == "/empresa":
                    # criar empresa nova e so para supervisor global (sem empresa fixada)
                    if usuario.get("empresa_id") is not None:
                        self._json({"erro": "Sem permissão para criar empresas."}); return
                    self._json({"id": banco.criar_empresa(corpo.get("nome","").strip())})
                elif self.path == "/setor":
                    eid = int(corpo.get("empresa_id"))
                    if not self._pode_mexer(usuario, eid):
                        self._json({"erro": "Sem permissão para esta empresa."}); return
                    self._json({"id": banco.criar_setor(eid, corpo.get("nome","").strip())})
                elif self.path == "/maquina":
                    sid = int(corpo.get("setor_id"))
                    if not self._pode_mexer(usuario, banco.empresa_do_setor(sid)):
                        self._json({"erro": "Sem permissão para este setor."}); return
                    self._json({"id": banco.criar_maquina(sid,
                                corpo.get("nome","").strip(), corpo.get("codigo","").strip(),
                                corpo.get("marca","").strip(), corpo.get("modelo","").strip())})
                else:  # /maquina_edit
                    mid = int(corpo.get("id"))
                    if not banco.maquina_existe(mid):
                        self._json({"erro": "Máquina não encontrada."}); return
                    if not self._pode_mexer(usuario, banco.empresa_da_maquina(mid)):
                        self._json({"erro": "Sem permissão para esta máquina."}); return
                    banco.atualizar_maquina(mid, nome=corpo.get("nome"),
                                codigo=corpo.get("codigo"), marca=corpo.get("marca"),
                                modelo=corpo.get("modelo"))
                    self._json({"ok": True})
            except Exception as e:
                self._erro_interno(e)
        elif self.path == "/manual_upload":
            # recebe o PDF em base64, indexa e guarda os trechos
            import base64, tempfile, os as _os
            try:
                mid = int(corpo.get("maquina_id"))
                if not banco.maquina_existe(mid):
                    self._json({"erro": "Máquina não encontrada."}); return
                if not self._pode_mexer(usuario, banco.empresa_da_maquina(mid)):
                    self._json({"erro": "Sem permissão para esta máquina."}); return
                pdf_b64 = corpo.get("pdf", "")
                if "," in pdf_b64:  # tira o prefixo data:...;base64,
                    pdf_b64 = pdf_b64.split(",", 1)[1]
                dados = base64.b64decode(pdf_b64)
                fd, caminho = tempfile.mkstemp(suffix=".pdf")
                with _os.fdopen(fd, "wb") as fh:
                    fh.write(dados)
                try:
                    r = banco.indexar_manual(mid, corpo.get("titulo") or "Manual", caminho)
                finally:
                    _os.remove(caminho)
                self._json(r)
            except Exception as e:
                self._erro_interno(e)
        elif self.path == "/revisar":
            # SO o supervisor pode revisar.
            if usuario["papel"] != "supervisor":
                self._json({"ok": False, "erro": "Só o supervisor pode revisar."}); return
            try:
                cid = int(corpo.get("id"))
                if not banco.obter(cid):
                    self._json({"ok": False, "erro": "Caso não encontrado."}); return
                if not self._pode_mexer(usuario, banco.empresa_do_caso(cid)):
                    self._json({"ok": False, "erro": "Sem permissão para este caso."}); return
                banco.definir_status(cid, "revisado")
                self._json({"ok": True})
            except Exception as e:
                self._erro_interno(e)
        elif self.path == "/stt":
            # transcreve audio (fala -> texto) 100% local, via Whisper
            import base64, tempfile, os as _os
            try:
                from .. import stt
                audio_b64 = corpo.get("audio", "")
                if "," in audio_b64:  # tira o prefixo data:...;base64,
                    audio_b64 = audio_b64.split(",", 1)[1]
                dados = base64.b64decode(audio_b64)
                fd, caminho = tempfile.mkstemp(suffix=".webm")
                with _os.fdopen(fd, "wb") as fh:
                    fh.write(dados)
                try:
                    texto = stt.transcrever(caminho)
                finally:
                    _os.remove(caminho)
                self._json({"texto": texto})
            except Exception as e:
                self._erro_interno(e)
        else:
            # /perguntar: resposta em STREAMING (NDJSON). Primeiro a fase de recuperacao
            # (segmento + busca) e, assim que a fonte e decidida, enviamos o 'meta' e depois
            # os pedacos do texto conforme o modelo gera — a resposta aparece aos poucos.
            pergunta = corpo.get("pergunta", "")
            tok = self._token()
            plano = processar_fluxo(tok, pergunta, usuario)   # acao guiada tem prioridade sobre o RAG
            if plano is None:
                hist = HISTORICO.get(tok, [])
                try:
                    plano = preparar_consulta(pergunta, usuario.get("empresa_id"), hist)
                except Exception as e:
                    print(f"[erro] /perguntar (preparo): {e}", file=sys.stderr)
                    self._json({"resposta": "Nao consegui falar com a IA. O Ollama esta rodando?",
                                "fonte": None, "fonte_manual": None, "segmento": None})
                    return
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            def _envia(obj):
                self.wfile.write((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))
                self.wfile.flush()
            try:
                aviso = (plano.get("intencao") == "pergunta" and not plano["fonte"] and not plano["fonte_manual"])
                _envia({"tipo": "meta", "segmento": plano["segmento"], "aviso": aviso,
                        "fonte": plano["fonte"], "fonte_manual": plano["fonte_manual"]})
                partes = []
                if plano["prompt"]:
                    for parte in ia.responder_stream(plano["prompt"]):
                        partes.append(parte)
                        _envia({"tipo": "token", "t": parte})
                else:
                    partes.append(plano["resposta"] or "")
                    _envia({"tipo": "token", "t": partes[-1]})
                resposta_final = "".join(partes).strip()
                f = plano["fonte"]
                achou = bool(f) or bool(plano["fonte_manual"])
                banco.registrar_conversa(usuario["nome"], pergunta, resposta_final,
                                         achou, f["numero"] if f else None,
                                         empresa_id=usuario.get("empresa_id"))
                # memoria da conversa (por sessao) para perguntas de acompanhamento
                if tok and resposta_final and not plano.get("fluxo"):
                    h = HISTORICO.setdefault(tok, [])
                    h.append(("user", pergunta)); h.append(("assistant", resposta_final))
                    del h[:-MAX_HIST]
                _envia({"tipo": "fim"})
            except Exception as e:
                print(f"[erro] /perguntar (stream): {e}", file=sys.stderr)
                try:
                    _envia({"tipo": "erro", "t": "Erro ao gerar a resposta."})
                except Exception:
                    pass
    def log_message(self, *a): pass

def main():
    banco.iniciar()
    if banco.quantidade() == 0:
        n = banco.migrar_do_txt()
        if n:
            print(f"Primeira vez: migrei {n} casos do legacy/casos.txt para o banco.")
    print(f"Banco com {banco.quantidade()} casos.")
    print("Chat no ar em  http://localhost:8000   (Ctrl+C para parar)")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()

if __name__ == "__main__":
    main()
