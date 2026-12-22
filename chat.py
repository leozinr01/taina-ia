# Chat web local da demo TAI.
# Sobe um site em http://localhost:8000 com duas secoes:
#   - Consultar: pergunta e a IA acha o caso parecido (ou diz "nao sei"), mostrando o caso-fonte.
#   - Registrar: cadastra um atendimento novo, que ja fica disponivel para consulta.
# Usa Ollama (modelos locais) + banco SQLite. Tudo roda local.
# Rodar:  python chat.py   e abrir http://localhost:8000

import json, secrets, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import banco, busca, ia  # banco de dados, busca (RAG) e IA local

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

PAGINA = """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>TAI Project - Assistente de Manutenção</title>
<style>
  *{box-sizing:border-box}
  :root{--navy:#0b1f38;--navy2:#143061;--blue:#2f6bff;--blue-d:#1e4fd6;--bg:#f0f3f9;--card:#fff;
    --ink:#0f1b2d;--mut:#64748b;--line:#e4e9f2;--ok:#17935a;--ok-bg:#e8f7ef;--warn:#b45309;--warn-bg:#fdf3e3}
  html,body{height:100%}
  body{margin:0;font-family:"Segoe UI",system-ui,-apple-system,sans-serif;color:var(--ink);
    background:linear-gradient(135deg,#091a30,#15346a);display:flex;align-items:center;justify-content:center;padding:16px}
  .app{width:100%;max-width:1040px;height:min(93vh,920px);background:var(--card);border-radius:22px;
    box-shadow:0 30px 80px rgba(0,0,0,.4);display:flex;overflow:hidden}

  /* ---- barra lateral ---- */
  .side{width:230px;flex:none;background:linear-gradient(170deg,var(--navy),var(--navy2));color:#fff;display:flex;flex-direction:column;padding:18px 14px}
  .brand{display:flex;align-items:center;gap:10px;padding:0 4px 16px}
  .logo{width:38px;height:38px;border-radius:11px;background:rgba(255,255,255,.13);display:flex;align-items:center;justify-content:center;flex:none}
  .logo svg{width:22px;height:22px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .brand b{font-size:13.5px;display:block;letter-spacing:.2px}.brand span{font-size:10.5px;color:#9fb4d6}
  .stat{background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.1);border-radius:13px;padding:11px;margin-bottom:8px;text-align:center}
  .stat .n{font-size:24px;font-weight:800;line-height:1}.stat .l{font-size:10.5px;color:#9fb4d6;margin-top:3px}
  .ministats{display:flex;gap:8px;margin-bottom:18px}
  .ms{flex:1;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.08);border-radius:11px;padding:9px 6px;text-align:center}
  .ms .mn{font-size:16px;font-weight:700;line-height:1}.ms .ml{font-size:9.5px;color:#9fb4d6;margin-top:3px}
  .navlabel{font-size:10px;font-weight:800;letter-spacing:1.6px;color:#6f84a6;padding:2px 8px 7px}
  .nav{display:flex;flex-direction:column;gap:4px}
  .navb{display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:10px;border:0;background:none;color:#c6d4ec;font-size:13px;font-weight:600;cursor:pointer;text-align:left}
  .navb svg{width:16px;height:16px;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .navb.on{background:rgba(47,107,255,.22);color:#fff;box-shadow:inset 3px 0 0 var(--blue)}
  .navb:hover:not(.on){background:rgba(255,255,255,.06)}
  .side .pe{margin-top:auto;display:flex;align-items:center;gap:7px;color:#9fb4d6;font-size:10.5px;padding:4px}
  .side .pe svg{width:13px;height:13px;stroke:#34d57f;fill:none;stroke-width:2}

  /* ---- area principal ---- */
  .main{flex:1;display:flex;flex-direction:column;min-width:0;background:var(--bg)}
  .topbar{background:#fff;border-bottom:1px solid var(--line);padding:15px 22px;display:flex;align-items:center;gap:10px}
  .topbar h2{margin:0;font-size:15px}.topbar .d{margin-left:auto;display:flex;align-items:center;gap:6px;color:var(--mut);font-size:11.5px}
  .dot{width:8px;height:8px;border-radius:50%;background:#2fbf71;box-shadow:0 0 0 3px rgba(47,191,113,.2)}
  .pane{flex:1;display:none;flex-direction:column;min-height:0}.pane.on{display:flex}

  #chat{flex:1;overflow-y:auto;padding:22px;display:flex;flex-direction:column;gap:16px}
  .row{display:flex;gap:10px;align-items:flex-end;max-width:88%}
  .row.eu{align-self:flex-end;flex-direction:row-reverse}.row.ia{align-self:flex-start}
  .av{width:30px;height:30px;border-radius:50%;flex:none;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700}
  .av.ia{background:var(--navy);color:#fff}.av.eu{background:#d7e2f7;color:var(--navy)}
  .col{display:flex;flex-direction:column;gap:8px;min-width:0}
  .bubble{padding:10px 14px;border-radius:15px;white-space:pre-wrap;line-height:1.5;font-size:13px;box-shadow:0 1px 2px rgba(15,27,45,.05)}
  .eu .bubble{background:var(--blue);color:#fff;border-bottom-right-radius:5px}
  .ia .bubble{background:#fff;color:var(--ink);border:1px solid var(--line);border-bottom-left-radius:5px}
  .ia .bubble.naosei{border-left:4px solid var(--warn);background:var(--warn-bg);color:#7c4a09}
  /* cartao de caso (fonte) */
  .caso{background:#fff;border:1px solid var(--line);border-left:4px solid var(--ok);border-radius:14px;overflow:hidden;box-shadow:0 2px 6px rgba(15,27,45,.06)}
  .caso .ch{background:var(--ok-bg);padding:9px 14px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .caso .ch b{font-size:13.5px;color:#0f5132}.caso .ch .maq{font-weight:700}
  .badge{font-size:10.5px;font-weight:700;padding:2px 9px;border-radius:999px;text-transform:uppercase;letter-spacing:.03em}
  .badge.rev{background:#d7f0e1;color:#0f5132}.badge.nrev{background:#fde9cf;color:#8a4b09}
  .caso .ci{font-size:11px;color:var(--mut);margin-left:auto}
  .caso .cb{padding:11px 14px;display:grid;grid-template-columns:auto 1fr;gap:6px 12px;font-size:13px}
  .caso .cb .k{color:var(--mut);font-weight:600}.caso .cb .v{color:var(--ink)}
  .caso .cf{border-top:1px solid var(--line);padding:8px 14px;font-size:11.5px;color:var(--mut);display:flex;gap:14px}

  .hero{background:linear-gradient(120deg,var(--navy),#1b4488);color:#fff;border-radius:15px;padding:15px 18px;margin-bottom:6px;display:flex;gap:14px;align-items:center}
  .hero .hl{width:44px;height:44px;border-radius:12px;background:rgba(255,255,255,.14);display:flex;align-items:center;justify-content:center;flex:none}
  .hero .hl svg{width:25px;height:25px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .hero .ia-pill{display:inline-block;font-size:9.5px;font-weight:800;letter-spacing:1.3px;color:#9fd9ff;margin-bottom:4px}
  .hero h3{margin:0 0 3px;font-size:15px;color:#fff}.hero p{margin:0;font-size:11.5px;color:#c9d9f0;line-height:1.5}
  .pensando{display:flex;gap:4px;padding:14px 16px;background:#fff;border:1px solid var(--line);border-radius:16px;border-bottom-left-radius:5px}
  .pensando i{width:8px;height:8px;border-radius:50%;background:#9fb0c7;animation:bl 1.2s infinite}
  .pensando i:nth-child(2){animation-delay:.2s}.pensando i:nth-child(3){animation-delay:.4s}
  @keyframes bl{0%,60%,100%{opacity:.25;transform:translateY(0)}30%{opacity:1;transform:translateY(-4px)}}
  .sugs{display:flex;flex-wrap:wrap;gap:8px;padding:0 22px 12px}
  .sug{font-size:11.5px;color:var(--navy);background:#fff;border:1px solid var(--line);padding:6px 11px;border-radius:999px;cursor:pointer}
  .sug:hover{background:var(--navy);color:#fff}
  form.barra{display:flex;gap:10px;padding:14px 18px;background:#fff;border-top:1px solid var(--line)}
  input,textarea,select{width:100%;padding:13px 16px;border:1px solid #cfd8e8;border-radius:12px;font-size:14px;outline:none;font-family:inherit}
  select{appearance:none;cursor:pointer;background-image:linear-gradient(45deg,transparent 50%,#8aa0bd 50%),linear-gradient(135deg,#8aa0bd 50%,transparent 50%);background-position:calc(100% - 18px) 19px,calc(100% - 13px) 19px;background-size:5px 5px,5px 5px;background-repeat:no-repeat}
  input:focus,textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(47,107,255,.15)}
  button.send{padding:0 20px;border:0;border-radius:12px;background:var(--blue);color:#fff;font-weight:700;cursor:pointer;display:flex;align-items:center;gap:8px;white-space:nowrap}
  button.send:hover{background:var(--blue-d)}button.send:disabled{opacity:.5}
  button.send svg{width:17px;height:17px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  #casos{flex:1;overflow-y:auto;padding:18px 22px}
  .maqbloco{background:#fff;border:1px solid var(--line);border-radius:14px;margin-bottom:12px;overflow:hidden;box-shadow:0 1px 3px rgba(15,27,45,.05)}
  .maqh{display:flex;align-items:center;gap:10px;padding:13px 16px;cursor:pointer;user-select:none}
  .maqh:hover{background:#f7f9fd}
  .maqh .ico{width:34px;height:34px;border-radius:9px;background:var(--navy);color:#fff;display:flex;align-items:center;justify-content:center;flex:none}
  .maqh .ico svg{width:18px;height:18px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .maqh b{font-size:15px}.maqh .q{margin-left:auto;font-size:12px;color:var(--mut);background:#eef2f8;padding:3px 10px;border-radius:999px}
  .maqh .seta{color:var(--mut);transition:transform .2s}.maqbloco.aberto .maqh .seta{transform:rotate(90deg)}
  .maqlista{display:none;border-top:1px solid var(--line)}.maqbloco.aberto .maqlista{display:block}
  .citem{padding:12px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px}
  .citem:last-child{border-bottom:0}
  .citem .marca{width:26px;flex:none;color:var(--mut);font-size:11px;font-weight:700;text-align:right;padding-top:2px}
  .citem .corpo{flex:1;min-width:0}
  .citem .top{display:flex;align-items:center;gap:8px;margin-bottom:3px}
  .citem .top .dt{font-size:12px;color:var(--mut)}
  .citem .def{font-weight:600;font-size:13.5px}
  .citem .sol{font-size:13px;color:#334155;margin-top:2px}
  .citem .sol b{color:var(--ok)}
  .revbtn{margin-left:auto;font-size:11.5px;font-weight:700;color:var(--ok);background:var(--ok-bg);border:1px solid #bfe6cf;padding:4px 10px;border-radius:999px;cursor:pointer;white-space:nowrap}
  .revbtn:hover{background:#d7f0e1}.revbtn:disabled{opacity:.5;cursor:default}
  #reg{overflow-y:auto;padding:22px;max-width:620px}
  #reg .campo{margin-bottom:14px}
  #reg label{display:block;font-size:13px;font-weight:700;color:var(--navy);margin-bottom:5px}
  #reg textarea{min-height:58px;resize:vertical}
  #reg .acao{display:flex;gap:12px;align-items:center;margin-top:4px}
  .okmsg{color:var(--ok);font-weight:700;font-size:13.5px}
  .userbox{margin-top:auto;border-top:1px solid rgba(255,255,255,.1);padding-top:11px}
  .userbox .u{display:flex;align-items:center;gap:8px;padding:2px 4px}
  .userbox .ua{width:30px;height:30px;border-radius:50%;background:rgba(255,255,255,.15);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:12.5px;flex:none}
  .userbox .un{font-size:12px;font-weight:600}.userbox .up{font-size:10px;color:#9fb4d6}
  .userbox .sair{margin-top:8px;width:100%;background:rgba(255,255,255,.08);color:#c6d4ec;border:0;border-radius:9px;padding:7px;font-size:11.5px;font-weight:600;cursor:pointer}
  .userbox .sair:hover{background:rgba(255,255,255,.15)}
  .side .pe{margin-top:11px}
  .overlay{position:fixed;inset:0;background:linear-gradient(135deg,#091a30,#143163);display:flex;align-items:center;justify-content:center;z-index:50;padding:18px}
  .login{display:flex;width:760px;max-width:100%;min-height:440px;background:#fff;border-radius:22px;overflow:hidden;box-shadow:0 40px 90px rgba(0,0,0,.5)}
  /* painel esquerdo (marca) */
  .promo{width:320px;flex:none;background:linear-gradient(165deg,#0c2a4f,#15346a);color:#fff;padding:30px 28px;display:flex;flex-direction:column}
  .promo .logo{width:48px;height:48px;border-radius:13px;background:rgba(255,255,255,.14);display:flex;align-items:center;justify-content:center;margin-bottom:20px}
  .promo .logo svg{width:28px;height:28px;stroke:#fff;fill:none;stroke-width:2;stroke-linecap:round;stroke-linejoin:round}
  .promo .marca{font-size:11px;font-weight:800;letter-spacing:2.5px;color:#7fa8e6;margin-bottom:8px}
  .promo h2{margin:0;font-size:22px;line-height:1.25}
  .promo .sub{color:#aec2e6;font-size:13px;margin:8px 0 22px;line-height:1.5}
  .promo ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:13px}
  .promo li{display:flex;gap:10px;font-size:13px;color:#dce7f6;align-items:flex-start}
  .promo li svg{width:18px;height:18px;flex:none;stroke:#49d98a;fill:none;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round;margin-top:1px}
  .promo .pe{margin-top:auto;display:flex;align-items:center;gap:7px;color:#9fb4d6;font-size:11.5px}
  .promo .pe svg{width:14px;height:14px;stroke:#49d98a;fill:none;stroke-width:2}
  /* painel direito (form) */
  .formside{flex:1;padding:36px 34px;display:flex;flex-direction:column;justify-content:center}
  .formside h3{margin:0;font-size:21px}.formside .oi{color:var(--mut);font-size:13px;margin:5px 0 22px}
  .login label{display:block;font-size:12.5px;font-weight:700;color:var(--navy);margin:0 0 6px}
  .login input{margin-bottom:16px}
  .pwrap{position:relative}
  .pwrap .olho{position:absolute;right:12px;top:12px;cursor:pointer;color:var(--mut);background:none;border:0;padding:0}
  .pwrap .olho svg{width:19px;height:19px;stroke:currentColor;fill:none;stroke-width:2}
  .login .erro{color:#b91c1c;font-size:12.5px;margin-bottom:12px;display:none;background:#fdecec;border:1px solid #f3c2c2;border-radius:9px;padding:9px 11px}
  .login #l-btn{width:100%;justify-content:center;padding:13px}
  .login .dica{margin-top:18px;font-size:11.5px;color:var(--mut);background:#f1f5fb;border-radius:10px;padding:10px 12px;line-height:1.6}
  .hidden{display:none!important}
  @media(max-width:640px){.login{flex-direction:column;width:380px;min-height:0}.promo{display:none}.formside{padding:30px 26px}}
  @media(max-width:720px){.app{height:100vh;border-radius:0;flex-direction:column}.side{width:100%;flex-direction:row;align-items:center;padding:10px 14px;gap:12px}
    .stat,.ministats,.navlabel,.side .pe,.userbox,.brand span{display:none}.brand{padding:0}.nav{flex-direction:row;margin-left:auto}.navb span{display:none}.row{max-width:94%}}

  /* ---- tema escuro da area do chat (mais suave para a vista) ---- */
  .main{background:#0f1826;color:#e7edf5}
  .topbar{background:#131f2e;border-bottom-color:#243244}
  .topbar h2{color:#e7edf5}
  .ia .bubble{background:#1a2535;border-color:#2a3a4e;color:#e7edf5}
  .ia .bubble.naosei{background:#3a2e16;border-left-color:var(--warn);color:#f0cf9a}
  .pensando{background:#1a2535;border-color:#2a3a4e}
  .sug{background:#1a2535;border-color:#2e3e52;color:#cdd9ea}
  .sug:hover{background:#243244;color:#fff;border-color:#243244}
  form.barra{background:#131f2e;border-top-color:#243244}
  .barra input,#pane-reg input,#pane-reg textarea,#pane-reg select{background:#0f1826;border-color:#2e3e52;color:#e7edf5}
  #pane-reg select option{background:#0f1826;color:#e7edf5}
  .barra input::placeholder,#pane-reg input::placeholder,#pane-reg textarea::placeholder{color:#6b7c93}
  #reg label{color:#cdd9ea}
  #reg p{color:#93a4bd!important}
  /* cartao de caso no tema escuro */
  .caso{background:#1a2535;border-color:#2a3a4e}
  .caso .ch{background:#15311f}
  .caso .ch b{color:#8fe6b4}
  .caso .ci{color:#8aa0bd}
  .caso .cb .k{color:#93a4bd}.caso .cb .v{color:#e7edf5}
  .caso .cf{border-top-color:#2a3a4e;color:#93a4bd}
  .badge.rev{background:#16402a;color:#79e3a6}.badge.nrev{background:#3a2e16;color:#e6b562}
  /* lista de casos no tema escuro */
  .maqbloco{background:#1a2535;border-color:#2a3a4e}
  .maqh:hover{background:#1f2c3d}
  .maqh b{color:#e7edf5}.maqh .q{background:#243244;color:#9fb0c7}
  .maqh .seta{color:#8aa0bd}
  .maqlista{border-top-color:#2a3a4e}
  .citem{border-bottom-color:#2a3a4e}
  .citem .marca{color:#8aa0bd}
  .citem .def{color:#e7edf5}.citem .sol{color:#b7c4d6}
  .citem .top .dt{color:#8aa0bd}
  /* tela de perguntas */
  #perguntas{flex:1;overflow-y:auto;padding:18px 22px}
  .qfilter{display:flex;gap:10px;align-items:center;margin-bottom:14px;flex-wrap:wrap}
  .qfilter .ttl{font-size:14px;font-weight:700;color:#e7edf5}
  .qfilter .sr{color:#e6b562;font-size:12.5px}
  .qfilter label{margin-left:auto;font-size:12.5px;color:#9fb0c7;display:flex;gap:7px;align-items:center;cursor:pointer}
  .qrow{background:#1a2535;border:1px solid #2a3a4e;border-radius:12px;padding:12px 14px;margin-bottom:9px}
  .qrow .qp{font-weight:600;font-size:13.5px;color:#e7edf5}
  .qrow .qm{display:flex;gap:10px;align-items:center;margin-top:6px;font-size:11.5px;color:#8aa0bd}
  .badge2{font-size:10.5px;font-weight:700;padding:2px 9px;border-radius:999px}
  .badge2.ok{background:#16402a;color:#79e3a6}
  .badge2.no{background:#3a2e16;color:#e6b562}
  /* tela de manuais */
  .mbox{flex:1;overflow-y:auto;padding:20px 22px;max-width:680px}
  #pane-manuais label{display:block;font-size:13px;font-weight:700;color:#cdd9ea;margin:0 0 5px}
  #pane-manuais .campo{margin-bottom:14px}
  #pane-manuais input,#pane-manuais select{background:#0f1826;border-color:#2e3e52;color:#e7edf5}
  #pane-manuais input[type=file]{padding:9px 12px;color:#cdd9ea}
  #pane-manuais h3{color:#e7edf5;font-size:14px;margin:20px 0 10px}
  .manrow{background:#1a2535;border:1px solid #2a3a4e;border-radius:12px;padding:12px 14px;margin-bottom:9px;display:flex;align-items:center;gap:12px}
  .manrow .mt{font-weight:600;font-size:13.5px;color:#e7edf5}
  .manrow .ms{font-size:11.5px;color:#8aa0bd;margin-top:3px}
  .manrow .cnt{margin-left:auto;font-size:11px;color:#9fb0c7;background:#243244;padding:3px 10px;border-radius:999px;white-space:nowrap}
  /* cartao de manual na resposta */
  .caso.manual{border-left-color:#5b8cff}
  .caso.manual .ch{background:#17243f}
  .caso.manual .ch b{color:#9fc0ff}
  .segchip{align-self:flex-start;font-size:10px;font-weight:700;letter-spacing:.04em;color:#9fc0ff;background:#17243f;border:1px solid #2a3a4e;border-radius:999px;padding:2px 10px}
  /* tela de cadastro (estrutura) */
  #cadastro .empbloco{background:#141f33;border:1px solid #2a3a4e;border-radius:14px;padding:14px 16px;margin-bottom:14px}
  #cadastro .emph{font-size:15px;font-weight:700;color:#e7edf5;margin-bottom:10px;display:flex;align-items:center;gap:8px}
  #cadastro .emph::before{content:"";width:9px;height:9px;border-radius:2px;background:#6b9bff}
  #cadastro .setbloco{background:#1a2535;border:1px solid #2a3a4e;border-radius:11px;padding:11px 13px;margin:8px 0 8px 8px}
  #cadastro .seth{font-size:13px;font-weight:700;color:#bcd0ee;margin-bottom:8px}
  #cadastro .maqrow{display:flex;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid #223049}
  #cadastro .maqrow:last-of-type{border-bottom:0}
  #cadastro .mi b{font-size:13px;color:#e7edf5}
  #cadastro .mi .mm{font-size:11.5px;color:#8aa0bd;margin-left:6px}
  #cadastro .link{margin-left:auto;background:none;border:0;color:#6b9bff;font-size:12px;font-weight:700;cursor:pointer}
  #cadastro .addrow{display:flex;gap:8px;margin-top:9px;flex-wrap:wrap}
  #cadastro .addrow input{background:#0f1826;border:1px solid #2e3e52;color:#e7edf5;border-radius:9px;padding:8px 11px;font-size:12.5px;width:auto;flex:1;min-width:120px}
  #cadastro .send.sm{padding:8px 13px;font-size:12.5px;border-radius:9px}
  #cadastro .edit{display:flex;gap:8px;flex-wrap:wrap;width:100%;margin-top:4px}
  #cadastro .edit input{background:#0f1826;border:1px solid #2e3e52;color:#e7edf5;border-radius:9px;padding:7px 10px;font-size:12.5px;width:auto;flex:1;min-width:110px}
  #cadastro .aviso{color:#8aa0bd;font-size:12.5px;margin-bottom:14px}
</style></head>
<body>
  <div class="overlay" id="overlay">
    <div class="login">
      <aside class="promo">
        <div class="logo"><svg viewBox="0 0 24 24"><circle cx="6.5" cy="8" r="2.2"/><circle cx="17.5" cy="8" r="2.2"/><circle cx="12" cy="16.5" r="2.6"/><path d="M8.6 8.9 L15.4 8.9 M8 9.9 L10.6 14.4 M16 9.9 L13.4 14.4"/></svg></div>
        <div class="marca">TAI PROJECT</div>
        <h2>Inteligência Artificial Privada</h2>
        <p class="sub">A IA da TAI Project que aprende com o conhecimento da sua manutenção — e roda dentro da empresa.</p>
        <ul>
          <li><svg viewBox="0 0 24 24"><path d="M20 6L9 17l-5-5"/></svg>Encontre soluções que já foram usadas</li>
          <li><svg viewBox="0 0 24 24"><path d="M20 6L9 17l-5-5"/></svg>Histórico completo de cada máquina</li>
          <li><svg viewBox="0 0 24 24"><path d="M20 6L9 17l-5-5"/></svg>Respostas com a fonte, nunca inventadas</li>
        </ul>
        <div class="pe"><svg viewBox="0 0 24 24"><rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>100% local &mdash; nada sai da empresa</div>
      </aside>
      <form class="formside" id="loginf">
        <h3>Entrar</h3>
        <p class="oi">Use seu usuário para acessar o sistema.</p>
        <div class="erro" id="l-erro"></div>
        <label>Usuário</label><input id="l-user" autocomplete="username" autofocus placeholder="seu usuário">
        <label>Senha</label>
        <div class="pwrap"><input id="l-senha" type="password" autocomplete="current-password" placeholder="sua senha">
          <button type="button" class="olho" id="l-olho" title="mostrar senha"><svg viewBox="0 0 24 24"><path d="M1 12s4-7 11-7 11 7 11 7-4 7-11 7-11-7-11-7z"/><circle cx="12" cy="12" r="3"/></svg></button></div>
        <button class="send" id="l-btn"><span>Entrar</span></button>
      </form>
    </div>
  </div>
  <div class="app">
    <aside class="side">
      <div class="brand">
        <div class="logo"><svg viewBox="0 0 24 24"><circle cx="6.5" cy="8" r="2.2"/><circle cx="17.5" cy="8" r="2.2"/><circle cx="12" cy="16.5" r="2.6"/><path d="M8.6 8.9 L15.4 8.9 M8 9.9 L10.6 14.4 M16 9.9 L13.4 14.4"/></svg></div>
        <div><b>TAI Project</b><span>IA de Manutenção</span></div>
      </div>
      <div class="stat"><div class="n" id="stat-n">—</div><div class="l">casos na memória</div></div>
      <div class="ministats">
        <div class="ms"><div class="mn" id="stat-maq">—</div><div class="ml">máquinas</div></div>
        <div class="ms"><div class="mn" id="stat-rev">—</div><div class="ml">revisados</div></div>
      </div>
      <div class="navlabel">MENU</div>
      <nav class="nav">
        <button class="navb on" data-p="pane-chat"><svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.3-4.3"/></svg><span>Consultar</span></button>
        <button class="navb" data-p="pane-reg"><svg viewBox="0 0 24 24"><path d="M12 5v14M5 12h14"/></svg><span>Registrar</span></button>
        <button class="navb" data-p="pane-casos"><svg viewBox="0 0 24 24"><path d="M3 6h18M3 12h18M3 18h18"/></svg><span>Casos</span></button>
        <button class="navb" data-p="pane-perguntas"><svg viewBox="0 0 24 24"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg><span>Perguntas</span></button>
        <button class="navb" data-p="pane-manuais"><svg viewBox="0 0 24 24"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg><span>Manuais</span></button>
        <button class="navb" data-p="pane-cadastro"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg><span>Cadastro</span></button>
      </nav>
      <div class="userbox" id="userbox">
        <div class="u"><div class="ua" id="u-ini">?</div><div><div class="un" id="u-nome">—</div><div class="up" id="u-papel"></div></div></div>
        <button class="sair" id="sair">Sair</button>
      </div>
      <div class="pe"><svg viewBox="0 0 24 24"><rect x="4" y="11" width="16" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/></svg>100% local &mdash; nada sai daqui</div>
    </aside>

    <div class="main">
      <div class="topbar"><h2 id="titulo">Consultar</h2><span class="d"><span class="dot"></span>IA local online</span></div>

      <div class="pane on" id="pane-chat">
        <div id="chat">
          <div class="hero">
            <div class="hl"><svg viewBox="0 0 24 24"><circle cx="6.5" cy="8" r="2.2"/><circle cx="17.5" cy="8" r="2.2"/><circle cx="12" cy="16.5" r="2.6"/><path d="M8.6 8.9 L15.4 8.9 M8 9.9 L10.6 14.4 M16 9.9 L13.4 14.4"/></svg></div>
            <div><span class="ia-pill">INTELIGÊNCIA ARTIFICIAL &middot; TAI PROJECT</span>
              <h3>Assistente de Manutenção</h3>
              <p>Descreva um problema de máquina e eu trago as soluções que já funcionaram, com a fonte &mdash; ou digo que não sei, sem inventar.</p></div>
          </div>
          <div class="row ia"><div class="av ia">IA</div><div class="col"><div class="bubble">Olá! Sou o assistente de manutenção. Como posso te ajudar?</div></div></div>
        </div>
        <div class="sugs" id="sugs">
          <span class="sug">a injetora 02 está esquentando e com barulho</span>
          <span class="sug">a esteira 05 fica travando</span>
          <span class="sug">compressor perdendo pressão</span>
        </div>
        <form class="barra" id="f">
          <input id="p" placeholder="Descreva o problema da máquina..." autocomplete="off">
          <button class="send" id="b"><span>Enviar</span><svg viewBox="0 0 24 24"><path d="M22 2L11 13M22 2l-7 20-4-9-9-4 20-7z"/></svg></button>
        </form>
      </div>

      <div class="pane" id="pane-reg">
        <form id="reg">
          <p style="color:var(--mut);font-size:13px;margin:0 0 16px">Registre um atendimento. Ele entra na memória na hora e já pode ser consultado.</p>
          <div class="campo" style="display:flex;gap:12px">
            <div style="flex:1"><label>Máquina</label><select id="r-maq" required></select></div>
            <div style="flex:1"><label>Segmento</label><select id="r-seg"></select></div>
          </div>
          <div class="campo"><label>Defeito</label><textarea id="r-def" placeholder="O que estava acontecendo?" required></textarea></div>
          <div class="campo"><label>Causa</label><textarea id="r-cau" placeholder="O que estava causando?"></textarea></div>
          <div class="campo"><label>Peças trocadas</label><input id="r-pec" placeholder="Ex: Rolamento 6205 (opcional)"></div>
          <div class="campo"><label>Solução</label><textarea id="r-sol" placeholder="O que foi feito para resolver?" required></textarea></div>
          <p style="font-size:12px;color:var(--mut);margin:-2px 0 12px">Registrando como <b id="reg-eu">—</b></p>
          <div class="acao">
            <button class="send" id="r-b" type="submit"><span>Registrar</span></button>
            <span class="okmsg" id="r-ok" style="display:none"></span>
          </div>
        </form>
      </div>

      <div class="pane" id="pane-casos">
        <div id="casos"><p style="color:var(--mut);padding:22px">Carregando...</p></div>
      </div>

      <div class="pane" id="pane-perguntas">
        <div id="perguntas"><p style="color:#8aa0bd;padding:22px">Carregando...</p></div>
      </div>

      <div class="pane" id="pane-cadastro">
        <div id="cadastro" style="flex:1;overflow-y:auto;padding:20px 22px;max-width:760px"><p style="color:#8aa0bd">Carregando...</p></div>
      </div>

      <div class="pane" id="pane-manuais">
        <div class="mbox">
          <div class="campo" style="display:flex;gap:12px">
            <div style="flex:1"><label>Máquina</label><select id="man-maq"></select></div>
            <div style="flex:1"><label>Título (opcional)</label><input id="man-tit" placeholder="Ex: Manual Compressor GA30"></div>
          </div>
          <div class="campo"><label>Arquivo PDF</label><input type="file" id="man-file" accept="application/pdf"></div>
          <div style="display:flex;gap:12px;align-items:center">
            <button class="send" id="man-btn"><span>Enviar manual</span></button>
            <span class="okmsg" id="man-ok" style="display:none"></span>
          </div>
          <h3>Manuais cadastrados</h3>
          <div id="man-lista"><p style="color:#8aa0bd">Nenhum manual ainda.</p></div>
        </div>
      </div>
    </div>
  </div>
<script>
const chat=document.getElementById('chat'),f=document.getElementById('f'),p=document.getElementById('p'),b=document.getElementById('b'),sugs=document.getElementById('sugs');
const titulos={'pane-chat':'Consultar','pane-reg':'Registrar atendimento','pane-casos':'Casos registrados','pane-perguntas':'Perguntas','pane-manuais':'Manuais','pane-cadastro':'Cadastro — Empresas, setores e máquinas'};
document.querySelectorAll('.navb').forEach(t=>t.onclick=()=>{
  document.querySelectorAll('.navb').forEach(x=>x.classList.remove('on'));t.classList.add('on');
  document.querySelectorAll('.pane').forEach(x=>x.classList.remove('on'));
  document.getElementById(t.dataset.p).classList.add('on');
  document.getElementById('titulo').textContent=titulos[t.dataset.p];
  if(t.dataset.p==='pane-casos')carregarCasos();
  if(t.dataset.p==='pane-perguntas')carregarConversas();
  if(t.dataset.p==='pane-manuais')carregarManuais();
  if(t.dataset.p==='pane-cadastro')carregarCadastro();});

function esc(s){const d=document.createElement('div');d.textContent=s||'';return d.innerHTML;}
async function stats(){try{const j=await (await fetch('/stats')).json();
  document.getElementById('stat-n').textContent=j.casos;
  document.getElementById('stat-maq').textContent=j.maquinas;
  document.getElementById('stat-rev').textContent=j.revisados;}catch(e){}}

// ---- login ----
let EU=null;
function entrarApp(){
  document.getElementById('overlay').classList.add('hidden');
  document.getElementById('u-nome').textContent=EU.nome;
  document.getElementById('u-papel').textContent=EU.papel==='supervisor'?'Supervisor':'Técnico';
  document.getElementById('u-ini').textContent=((EU.nome||'?').trim()[0]||'?').toUpperCase();
  document.getElementById('reg-eu').textContent=EU.nome;
  stats();
  carregarEstrutura();
}
async function carregarEstrutura(){
  try{
    const est=(await (await fetch('/estrutura')).json()).empresas;
    const sel=document.getElementById('r-maq');
    sel.innerHTML='<option value="">Selecione a máquina...</option>';
    const selM=document.getElementById('man-maq');selM.innerHTML='<option value="">Selecione a máquina...</option>';
    est.forEach(e=>(e.setores||[]).forEach(s=>{
      if(!s.maquinas||!s.maquinas.length)return;
      const og=document.createElement('optgroup');og.label=s.nome;
      const og2=og.cloneNode(false);
      s.maquinas.forEach(m=>{
        const o=document.createElement('option');o.value=m.id;o.textContent=m.nome;og.appendChild(o);
        const o2=o.cloneNode(true);og2.appendChild(o2);});
      sel.appendChild(og);selM.appendChild(og2);
    }));
    const segs=(await (await fetch('/segmentos')).json()).segmentos;
    document.getElementById('r-seg').innerHTML='<option value="">—</option>'+segs.map(s=>`<option>${esc(s)}</option>`).join('');
  }catch(e){}
}
async function carregarManuais(){
  const alvo=document.getElementById('man-lista');
  try{const ms=(await (await fetch('/manuais')).json()).manuais;
    alvo.innerHTML = ms.length ? ms.map(m=>`<div class="manrow"><div>
      <div class="mt">${esc(m.titulo||'Manual')}</div>
      <div class="ms">${esc(m.maquina_nome||'(sem máquina)')}</div></div>
      <span class="cnt">${m.trechos} trechos</span></div>`).join('')
      : '<p style="color:#8aa0bd">Nenhum manual ainda.</p>';
  }catch(e){alvo.innerHTML='<p style="color:#8aa0bd">Erro ao carregar.</p>';}
}
// ---- cadastro da estrutura ----
function atrib(s){return (s||'').replace(/&/g,'&amp;').replace(/'/g,'&#39;').replace(/"/g,'&quot;').replace(/</g,'&lt;');}
async function postJSON(url,dados){const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(dados)});return r.json();}
async function carregarCadastro(){
  const alvo=document.getElementById('cadastro');
  const sup = EU && EU.papel==='supervisor';
  let est;
  try{est=(await (await fetch('/estrutura')).json()).empresas;}catch(e){alvo.innerHTML='<p style="color:#8aa0bd">Erro ao carregar.</p>';return;}
  let h = sup ? '' : '<p class="aviso">Só o supervisor pode adicionar ou editar. Você está vendo o cadastro.</p>';
  if(sup) h+=`<div class="addrow"><input id="ce-nome" placeholder="Nova empresa..."><button class="send sm" onclick="addEmpresa()">+ Empresa</button></div>`;
  est.forEach(e=>{
    h+=`<div class="empbloco"><div class="emph">${esc(e.nome)}</div>`;
    (e.setores||[]).forEach(s=>{
      h+=`<div class="setbloco"><div class="seth">${esc(s.nome)}</div>`;
      (s.maquinas||[]).forEach(m=>{
        const info=[m.codigo,m.marca,m.modelo].filter(Boolean).join(' · ')||'sem marca/modelo';
        h+=`<div class="maqrow" id="mq-${m.id}"><div class="mi"><b>${esc(m.nome)}</b><span class="mm">${esc(info)}</span></div>`;
        if(sup) h+=`<button class="link" onclick="editMaq(${m.id},'${atrib(m.nome)}','${atrib(m.codigo)}','${atrib(m.marca)}','${atrib(m.modelo)}')">editar</button>`;
        h+=`</div>`;
      });
      if(sup) h+=`<div class="addrow"><input id="cm-${s.id}" placeholder="Nova máquina"><input id="ck-${s.id}" placeholder="código"><input id="cmar-${s.id}" placeholder="marca"><input id="cmod-${s.id}" placeholder="modelo"><button class="send sm" onclick="addMaquina(${s.id})">+ Máquina</button></div>`;
      h+=`</div>`;
    });
    if(sup) h+=`<div class="addrow" style="margin-left:8px"><input id="cs-${e.id}" placeholder="Novo setor..."><button class="send sm" onclick="addSetor(${e.id})">+ Setor</button></div>`;
    h+=`</div>`;
  });
  alvo.innerHTML = h || '<p style="color:#8aa0bd">Nenhuma empresa cadastrada.</p>';
}
async function addEmpresa(){const n=document.getElementById('ce-nome').value.trim();if(!n)return;await postJSON('/empresa',{nome:n});carregarCadastro();carregarEstrutura();}
async function addSetor(eid){const el=document.getElementById('cs-'+eid);const n=el.value.trim();if(!n)return;await postJSON('/setor',{empresa_id:eid,nome:n});carregarCadastro();carregarEstrutura();}
async function addMaquina(sid){const n=document.getElementById('cm-'+sid).value.trim();if(!n)return;
  await postJSON('/maquina',{setor_id:sid,nome:n,codigo:document.getElementById('ck-'+sid).value.trim(),marca:document.getElementById('cmar-'+sid).value.trim(),modelo:document.getElementById('cmod-'+sid).value.trim()});
  carregarCadastro();carregarEstrutura();}
function editMaq(id,nome,codigo,marca,modelo){
  const row=document.getElementById('mq-'+id);if(!row)return;
  row.querySelector('.mi').style.display='none';const lk=row.querySelector('.link');if(lk)lk.style.display='none';
  const ed=document.createElement('div');ed.className='edit';
  ed.innerHTML=`<input id="em-n-${id}" value="${atrib(nome)}" placeholder="nome"><input id="em-c-${id}" value="${atrib(codigo)}" placeholder="código"><input id="em-mar-${id}" value="${atrib(marca)}" placeholder="marca"><input id="em-mod-${id}" value="${atrib(modelo)}" placeholder="modelo"><button class="send sm" onclick="salvarMaq(${id})">Salvar</button>`;
  row.appendChild(ed);
}
async function salvarMaq(id){
  await postJSON('/maquina_edit',{id:id,nome:document.getElementById('em-n-'+id).value.trim(),codigo:document.getElementById('em-c-'+id).value.trim(),marca:document.getElementById('em-mar-'+id).value.trim(),modelo:document.getElementById('em-mod-'+id).value.trim()});
  carregarCadastro();carregarEstrutura();}

const manBtn=document.getElementById('man-btn'),manOk=document.getElementById('man-ok');
manBtn.onclick=async()=>{
  const mid=document.getElementById('man-maq').value, file=document.getElementById('man-file').files[0];
  if(!mid){manOk.textContent='Escolha a máquina.';manOk.style.display='inline';return;}
  if(!file){manOk.textContent='Escolha o PDF.';manOk.style.display='inline';return;}
  manBtn.disabled=true;manOk.style.display='inline';manOk.textContent='Lendo e indexando o manual... (pode demorar)';
  const b64=await new Promise(res=>{const fr=new FileReader();fr.onload=()=>res(fr.result);fr.readAsDataURL(file);});
  try{const r=await fetch('/manual_upload',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({maquina_id:mid,titulo:document.getElementById('man-tit').value.trim()||file.name,pdf:b64})});
    const j=await r.json();
    manOk.textContent = j.erro ? ('Erro: '+j.erro) : ('Manual indexado! '+j.trechos+' trechos.');
    document.getElementById('man-file').value='';document.getElementById('man-tit').value='';
    carregarManuais();
  }catch(e){manOk.textContent='Erro ao enviar.';}
  manBtn.disabled=false;
};
async function boot(){
  try{const j=await (await fetch('/eu')).json();
    if(j.logado){EU=j.usuario;entrarApp();}
    else document.getElementById('overlay').classList.remove('hidden');}
  catch(e){document.getElementById('overlay').classList.remove('hidden');}
}
document.getElementById('loginf').onsubmit=async(e)=>{e.preventDefault();
  const erro=document.getElementById('l-erro');erro.style.display='none';
  const r=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({usuario:document.getElementById('l-user').value.trim(),senha:document.getElementById('l-senha').value})});
  const j=await r.json();
  if(j.ok){EU=j.usuario;entrarApp();}else{erro.textContent=j.erro||'Falhou';erro.style.display='block';}};
document.getElementById('sair').onclick=async()=>{await fetch('/logout',{method:'POST'});location.reload();};
document.getElementById('l-olho').onclick=()=>{const s=document.getElementById('l-senha');s.type=s.type==='password'?'text':'password';};
boot();

async function carregarCasos(){
  const alvo=document.getElementById('casos');
  alvo.innerHTML='<p style="color:var(--mut);padding:22px">Carregando...</p>';
  let casos;
  try{casos=(await (await fetch('/casos')).json()).casos;}catch(e){alvo.innerHTML='<p style="padding:22px">Erro ao carregar.</p>';return;}
  if(!casos.length){alvo.innerHTML='<p style="color:var(--mut);padding:22px">Nenhum caso registrado ainda.</p>';return;}
  // agrupa por maquina (ignorando maiusculas/minusculas e espacos)
  const grupos={},rotulo={};
  casos.forEach(c=>{const chave=(c.maquina||'?').trim().toLowerCase();
    if(!grupos[chave]){grupos[chave]=[];rotulo[chave]=(c.maquina||'?').trim();}
    grupos[chave].push(c);});
  const nomes=Object.keys(grupos).sort((a,b)=>rotulo[a].localeCompare(rotulo[b]));
  alvo.innerHTML=nomes.map(chave=>{
    const maq=rotulo[chave];
    const lista=grupos[chave].slice().reverse();  // mais recente primeiro
    const itens=lista.map(c=>{
      const rev=/^revisado/i.test(c.status);
      const podeRevisar=EU&&EU.papel==='supervisor';
      const btn=(rev||!podeRevisar)?'':`<button class="revbtn" data-id="${c.id}">✓ marcar revisado</button>`;
      return `<div class="citem"><div class="marca">#${String(c.id).padStart(3,'0')}</div>
        <div class="corpo"><div class="top"><span class="badge ${rev?'rev':'nrev'}">${rev?'revisado':'não revisado'}</span>
        <span class="dt">${esc(c.data||'')}${c.tecnico?(' · '+esc(c.tecnico)):''}</span>${btn}</div>
        <div class="def">${esc(c.defeito)}</div>
        <div class="sol"><b>Solução:</b> ${esc(c.solucao)}</div></div></div>`;
    }).join('');
    return `<div class="maqbloco"><div class="maqh">
      <div class="ico"><svg viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/></svg></div>
      <b>${esc(maq)}</b><span class="q">${lista.length} caso${lista.length>1?'s':''}</span>
      <span class="seta">&#9656;</span></div>
      <div class="maqlista">${itens}</div></div>`;
  }).join('');
  alvo.querySelectorAll('.maqh').forEach(h=>h.onclick=()=>h.parentElement.classList.toggle('aberto'));
  alvo.querySelectorAll('.revbtn').forEach(btn=>btn.onclick=async(e)=>{
    e.stopPropagation();btn.disabled=true;btn.textContent='...';
    try{await fetch('/revisar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:Number(btn.dataset.id)})});
      await carregarCasos();}  // recarrega para mostrar o selo verde
    catch(err){btn.textContent='erro';}});
  // abre o primeiro para ja mostrar algo
  const primeiro=alvo.querySelector('.maqbloco');if(primeiro)primeiro.classList.add('aberto');
}

function linha(quem){const row=document.createElement('div');row.className='row '+quem;
  const av=document.createElement('div');av.className='av '+quem;av.textContent=quem==='eu'?'VC':'IA';
  const col=document.createElement('div');col.className='col';
  row.appendChild(av);row.appendChild(col);chat.appendChild(row);chat.scrollTop=chat.scrollHeight;return col;}
function bolha(txt,quem,cls){const col=linha(quem);const bub=document.createElement('div');
  bub.className='bubble'+(cls?' '+cls:'');bub.textContent=txt;col.appendChild(bub);chat.scrollTop=chat.scrollHeight;return col;}
function cartaoCaso(col,fonte){
  const rev=/^revisado/i.test(fonte.status);
  const linhas=[['Defeito',fonte.defeito],['Causa',fonte.causa],['Peças',fonte.pecas],['Solução',fonte.solucao]]
    .filter(x=>x[1]&&x[1].trim()).map(x=>`<div class="k">${x[0]}</div><div class="v">${esc(x[1])}</div>`).join('');
  const rodape=[fonte.tecnico?('Técnico: '+esc(fonte.tecnico)):'',fonte.setor?('Setor: '+esc(fonte.setor)):'',fonte.data?('Data: '+esc(fonte.data)):'']
    .filter(Boolean).map(x=>`<span>${x}</span>`).join('');
  const card=document.createElement('div');card.className='caso';
  card.innerHTML=`<div class="ch"><b>CASO ${String(fonte.numero).padStart(3,'0')}</b><b class="maq">${esc(fonte.maquina)}</b>
      <span class="badge ${rev?'rev':'nrev'}">${rev?'revisado':'não revisado'}</span>
      <span class="ci">semelhança ${Math.round(fonte.nota*100)}%</span></div>
    <div class="cb">${linhas}</div>${rodape?`<div class="cf">${rodape}</div>`:''}`;
  col.appendChild(card);chat.scrollTop=chat.scrollHeight;}
function cartaoManual(col,m){
  const card=document.createElement('div');card.className='caso manual';
  card.innerHTML=`<div class="ch"><b>MANUAL</b><b class="maq">${esc(m.titulo)}</b>
      <span class="ci">página ${m.pagina} · ${Math.round(m.nota*100)}%</span></div>
    <div class="cb"><div class="k">Trecho</div><div class="v">${esc(m.trecho)}</div></div>`;
  col.appendChild(card);chat.scrollTop=chat.scrollHeight;}
function pensando(){const col=linha('ia');const bub=document.createElement('div');bub.className='pensando';
  bub.innerHTML='<i></i><i></i><i></i>';col.appendChild(bub);chat.scrollTop=chat.scrollHeight;return col.parentElement;}

async function enviar(q){bolha(q,'eu');p.value='';b.disabled=true;sugs.style.display='none';
  const carregando=pensando();
  try{const r=await fetch('/perguntar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pergunta:q})});
    const j=await r.json();carregando.remove();
    let col;
    if(j.fonte){col=bolha(j.resposta,'ia');cartaoCaso(col,j.fonte);}
    else if(j.fonte_manual){col=bolha(j.resposta,'ia');cartaoManual(col,j.fonte_manual);}
    else{col=bolha(j.resposta,'ia','naosei');}
    if(j.segmento&&col){const chip=document.createElement('div');chip.className='segchip';chip.textContent='Segmento: '+j.segmento;col.insertBefore(chip,col.firstChild);}}
  catch(err){carregando.remove();bolha('Não consegui falar com a IA. O Ollama está rodando?','ia','naosei');}
  b.disabled=false;p.focus();}
f.onsubmit=(e)=>{e.preventDefault();const q=p.value.trim();if(q)enviar(q);};
sugs.querySelectorAll('.sug').forEach(s=>s.onclick=()=>enviar(s.textContent));
// abre uma secao direto pela URL, ex: .../#casos
if(location.hash){const alvo=document.querySelector('.navb[data-p="pane-'+location.hash.slice(1)+'"]');if(alvo)alvo.click();}

async function carregarConversas(){
  const alvo=document.getElementById('perguntas');
  alvo.innerHTML='<p style="color:#8aa0bd;padding:22px">Carregando...</p>';
  let cs;
  try{cs=(await (await fetch('/conversas')).json()).conversas;}catch(e){alvo.innerHTML='<p style="color:#8aa0bd;padding:22px">Erro ao carregar.</p>';return;}
  if(!cs.length){alvo.innerHTML='<p style="color:#8aa0bd;padding:22px">Nenhuma pergunta ainda. As consultas aparecem aqui.</p>';return;}
  const semResp=cs.filter(c=>!c.achou).length;
  function render(soSem){
    const lista=soSem?cs.filter(c=>!c.achou):cs;
    if(!lista.length)return '<p style="color:#8aa0bd;padding:8px">Nenhuma pergunta sem resposta. </p>';
    return lista.map(c=>{const ok=!!c.achou;const q=(c.criado_em||'').replace('T',' ').slice(0,16);
      return `<div class="qrow"><div class="qp">${esc(c.pergunta)}</div>
        <div class="qm"><span class="badge2 ${ok?'ok':'no'}">${ok?'respondida':'sem resposta'}</span>
        <span>${esc(c.usuario||'')}</span><span>${esc(q)}</span></div></div>`;}).join('');
  }
  alvo.innerHTML=`<div class="qfilter"><span class="ttl">${cs.length} pergunta${cs.length>1?'s':''}</span>
    <span class="sr">· ${semResp} sem resposta</span>
    <label><input type="checkbox" id="soSem"> só sem resposta</label></div>
    <div id="qlist">${render(false)}</div>`;
  document.getElementById('soSem').onchange=(e)=>{document.getElementById('qlist').innerHTML=render(e.target.checked);};
}

const reg=document.getElementById('reg'),rb=document.getElementById('r-b'),rok=document.getElementById('r-ok');
reg.onsubmit=async(e)=>{e.preventDefault();
  const dados={maquina_id:document.getElementById('r-maq').value,
    segmento:document.getElementById('r-seg').value,
    defeito:document.getElementById('r-def').value.trim(),causa:document.getElementById('r-cau').value.trim(),
    pecas:document.getElementById('r-pec').value.trim(),solucao:document.getElementById('r-sol').value.trim()};
  if(!dados.maquina_id||!dados.defeito||!dados.solucao)return;
  rb.disabled=true;
  try{const r=await fetch('/registrar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(dados)});
    const j=await r.json();rok.textContent='Registrado como CASO '+String(j.numero).padStart(3,'0')+'! Já dá para consultar.';
    rok.style.display='inline';reg.reset();stats();}
  catch(err){rok.textContent='Erro ao registrar.';rok.style.display='inline';}
  rb.disabled=false;};
</script>
</body></html>"""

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

if __name__ == "__main__":
    banco.iniciar()
    if banco.quantidade() == 0:
        n = banco.migrar_do_txt()
        if n:
            print(f"Primeira vez: migrei {n} casos do casos.txt para o banco.")
    print(f"Banco com {banco.quantidade()} casos.")
    print("Chat no ar em  http://localhost:8000   (Ctrl+C para parar)")
    ThreadingHTTPServer(("127.0.0.1", 8000), Handler).serve_forever()
