# Chat web local da demo TAI.
# Sobe um site em http://localhost:8000 com as secoes:
#   - Consultar: pergunta e a IA acha o caso parecido (ou diz "nao sei"), mostrando o caso-fonte.
#   - Registrar: cadastra um atendimento novo, que ja fica disponivel para consulta.
#   - Casos / Perguntas / Manuais / Cadastro.
# Usa Ollama (modelos locais) + banco SQLite. Tudo roda local.
# Rodar:  python -m tai   e abrir http://localhost:8000

import json, secrets, re
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .. import db as banco, search as busca, ai as ia  # banco de dados, busca (RAG) e IA local

# A pagina (HTML/CSS/JS) mora num template separado.
PAGINA = (Path(__file__).resolve().parent / "templates" / "index.html").read_text(encoding="utf-8")

def _nao_ajuda(resp):
    # True quando a resposta do historico nao resolve (ai vale ir pro manual)
    return bool(re.search(r"n[ãa]o h[áa]|nenhum|n[ãa]o encontr|n[ãa]o sei|sem informa", resp, re.I))

def identificar_segmento(pergunta):
    # A IA classifica a pergunta numa disciplina (pneumatica, eletrica, ...).
    segs = banco.listar_segmentos()
    if not segs:
        return None
    prompt = (
        "Classifique a pergunta de manutencao em UM destes segmentos tecnicos: "
        f"{', '.join(segs)}. Se nenhum se aplicar, responda 'Nenhum'. "
        "Responda APENAS o nome do segmento, sem explicar.\n\n"
        f"Pergunta: {pergunta}\nSegmento:"
    )
    try:
        r = ia.responder(prompt).strip().lower()
    except Exception:
        return None
    for s in segs:
        if s.lower() in r:
            return s
    return None

# Sessoes em memoria: token -> usuario logado. (Num sistema real, ficaria no servidor/BD.)
SESSOES = {}

# Limites de relevancia: caso (historico) e trecho de manual.
LIMITE_RELEVANCIA = 0.62
LIMITE_MANUAL = 0.52

def _resposta_manual(pergunta, man):
    # man = lista de (nota, titulo, pagina, trecho). Manda os melhores trechos para a IA.
    blocos = "\n\n".join(f"[{t} · pág {p}]\n{tx}" for (_n, t, p, tx) in man[:3])
    prompt = (
        "Voce e um assistente de manutencao. Responda à pergunta USANDO SO os trechos de manual abaixo. "
        "Deixe claro que a informacao veio do manual. Se os trechos nao respondem, diga que nao encontrou. "
        "Responda em portugues, curto.\n\n"
        f"TRECHOS DO MANUAL:\n{blocos}\n\n"
        f"PERGUNTA: {pergunta}\n\nRESPOSTA:"
    )
    resposta = ia.responder(prompt)
    nota, titulo, pagina, trecho = man[0]
    fonte_manual = {"titulo": titulo, "pagina": pagina, "trecho": trecho, "nota": nota}
    return resposta, fonte_manual

def perguntar_ia(pergunta, empresa_id=None):
    seg = identificar_segmento(pergunta)               # IA identifica a disciplina
    achados = busca.buscar(pergunta, k=3, segmento=seg, empresa_id=empresa_id)  # historico da empresa
    man = banco.buscar_manual(pergunta, k=3, empresa_id=empresa_id)             # manuais da empresa
    tem_caso = bool(achados) and achados[0][1] >= LIMITE_RELEVANCIA
    tem_manual = bool(man) and man[0][0] >= LIMITE_MANUAL

    # 1. HISTORICO PRIMEIRO
    if tem_caso:
        trechos = "\n\n".join(texto for _id, nota, texto in achados)
        prompt = (
            "Voce e um assistente de manutencao. Responda SOMENTE com base nos casos abaixo. "
            "Resuma em 1 ou 2 frases o que foi feito, citando o numero do CASO. "
            "Se os casos nao respondem a pergunta, diga: 'sem informacao nos casos'. "
            "Nunca invente. Responda em portugues, curto.\n\n"
            f"CASOS ENCONTRADOS:\n{trechos}\n\n"
            f"PERGUNTA DO TECNICO: {pergunta}\n\nRESPOSTA:"
        )
        resposta = ia.responder(prompt)
        f = banco.obter(achados[0][0])
        fonte = {"numero": f["id"], "maquina": f["maquina"], "data": f["data"],
                 "defeito": f["defeito"], "causa": f["causa"], "pecas": f["pecas"],
                 "solucao": f["solucao"], "tecnico": f["tecnico"],
                 "setor": f["setor"], "status": f["status"], "nota": achados[0][1]} if f else None
        # O historico resolveu? entao fica no historico.
        if not _nao_ajuda(resposta):
            return {"resposta": resposta, "fonte": fonte, "fonte_manual": None, "segmento": seg}
        # Historico nao resolveu -> cai pro manual (se houver).
        if tem_manual:
            resposta_m, fonte_manual = _resposta_manual(pergunta, man)
            return {"resposta": resposta_m, "fonte": None, "fonte_manual": fonte_manual, "segmento": seg}
        return {"resposta": resposta, "fonte": fonte, "fonte_manual": None, "segmento": seg}

    # 2. SEM CASO: vai direto no manual
    if tem_manual:
        resposta_m, fonte_manual = _resposta_manual(pergunta, man)
        return {"resposta": resposta_m, "fonte": None, "fonte_manual": fonte_manual, "segmento": seg}

    # 3. Nem historico, nem manual.
    return {"resposta": "Nao encontrei caso parecido registrado.", "fonte": None, "fonte_manual": None, "segmento": seg}

class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, cookie=None):
        self.send_response(200)
        self.send_header("Content-Type","application/json; charset=utf-8")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode("utf-8"))

    def _usuario(self):
        # Le o token do cookie e devolve o usuario logado, ou None.
        bruto = self.headers.get("Cookie", "")
        for parte in bruto.split(";"):
            if parte.strip().startswith("sessao="):
                return SESSOES.get(parte.strip()[7:])
        return None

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
            self._json({"conversas": banco.listar_conversas(100)}); return
        if self.path == "/estrutura":
            self._json({"empresas": banco.listar_estrutura(emp)}); return
        if self.path == "/segmentos":
            self._json({"segmentos": banco.listar_segmentos()}); return
        if self.path == "/manuais":
            self._json({"manuais": banco.listar_manuais(emp)}); return
        self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(PAGINA.encode("utf-8"))

    def do_POST(self):
        tam = int(self.headers.get("Content-Length", 0))
        corpo = json.loads(self.rfile.read(tam) or b"{}")

        # --- login / logout nao exigem sessao ---
        if self.path == "/login":
            u = banco.autenticar(corpo.get("usuario",""), corpo.get("senha",""))
            if not u:
                self._json({"ok": False, "erro": "Usuário ou senha inválidos."}); return
            token = secrets.token_hex(24); SESSOES[token] = u
            self._json({"ok": True, "usuario": u},
                       cookie=f"sessao={token}; Path=/; HttpOnly; SameSite=Lax")
            return
        if self.path == "/logout":
            u = self._usuario()
            bruto = self.headers.get("Cookie", "")
            for parte in bruto.split(";"):
                if parte.strip().startswith("sessao="):
                    SESSOES.pop(parte.strip()[7:], None)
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
                if maquina_id:
                    m = banco.obter_maquina(int(maquina_id))
                    if m:
                        maq_nome, setor_nome = m["nome"], (m.get("setor_nome") or "")
                n = banco.inserir(maquina=maq_nome, defeito=corpo.get("defeito",""),
                                  solucao=corpo.get("solucao",""), causa=corpo.get("causa",""),
                                  pecas=corpo.get("pecas",""), tecnico=usuario["nome"],
                                  setor=setor_nome, segmento=corpo.get("segmento",""),
                                  maquina_id=int(maquina_id) if maquina_id else None)
                self._json({"numero": n})
            except Exception as e:
                self._json({"erro": str(e)})
        elif self.path in ("/empresa", "/setor", "/maquina", "/maquina_edit"):
            # cadastro da estrutura: so o supervisor mexe
            if usuario["papel"] != "supervisor":
                self._json({"erro": "Só o supervisor pode editar o cadastro."}); return
            try:
                if self.path == "/empresa":
                    self._json({"id": banco.criar_empresa(corpo.get("nome","").strip())})
                elif self.path == "/setor":
                    self._json({"id": banco.criar_setor(int(corpo.get("empresa_id")),
                                                        corpo.get("nome","").strip())})
                elif self.path == "/maquina":
                    self._json({"id": banco.criar_maquina(int(corpo.get("setor_id")),
                                corpo.get("nome","").strip(), corpo.get("codigo","").strip(),
                                corpo.get("marca","").strip(), corpo.get("modelo","").strip())})
                else:  # /maquina_edit
                    banco.atualizar_maquina(int(corpo.get("id")), nome=corpo.get("nome"),
                                codigo=corpo.get("codigo"), marca=corpo.get("marca"),
                                modelo=corpo.get("modelo"))
                    self._json({"ok": True})
            except Exception as e:
                self._json({"erro": str(e)})
        elif self.path == "/manual_upload":
            # recebe o PDF em base64, indexa e guarda os trechos
            import base64, tempfile, os as _os
            try:
                pdf_b64 = corpo.get("pdf", "")
                if "," in pdf_b64:  # tira o prefixo data:...;base64,
                    pdf_b64 = pdf_b64.split(",", 1)[1]
                dados = base64.b64decode(pdf_b64)
                fd, caminho = tempfile.mkstemp(suffix=".pdf")
                with _os.fdopen(fd, "wb") as fh:
                    fh.write(dados)
                try:
                    r = banco.indexar_manual(int(corpo.get("maquina_id")),
                                             corpo.get("titulo") or "Manual", caminho)
                finally:
                    _os.remove(caminho)
                self._json(r)
            except Exception as e:
                self._json({"erro": str(e)})
        elif self.path == "/revisar":
            # SO o supervisor pode revisar.
            if usuario["papel"] != "supervisor":
                self._json({"ok": False, "erro": "Só o supervisor pode revisar."}); return
            try:
                banco.definir_status(int(corpo.get("id")), "revisado")
                self._json({"ok": True})
            except Exception as e:
                self._json({"ok": False, "erro": str(e)})
        else:
            try:
                pergunta = corpo.get("pergunta","")
                res = perguntar_ia(pergunta, usuario.get("empresa_id"))
                f = res.get("fonte")
                achou = bool(f) or bool(res.get("fonte_manual"))
                banco.registrar_conversa(usuario["nome"], pergunta, res.get("resposta",""),
                                         achou, f["numero"] if f else None)
                self._json(res)
            except Exception as e:
                self._json({"resposta": "Erro: " + str(e), "fonte": None})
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
