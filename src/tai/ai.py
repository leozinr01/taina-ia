# Fala com a IA local (Ollama). Dois trabalhos:
#   embedding(texto) -> "coordenadas de significado" (para a busca)
#   responder(prompt) -> texto da resposta (para a consulta)
# Tudo local, nada sai da maquina.

import json, urllib.request

MODELO_RESPOSTA = "qwen2.5:3b"
MODELO_BUSCA = "nomic-embed-text"
BASE = "http://localhost:11434"

def embedding(texto):
    dados = json.dumps({"model": MODELO_BUSCA, "prompt": texto}).encode("utf-8")
    req = urllib.request.Request(BASE + "/api/embeddings", data=dados,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())["embedding"]

def responder(prompt):
    dados = json.dumps({"model": MODELO_RESPOSTA, "prompt": prompt, "stream": False}).encode("utf-8")
    req = urllib.request.Request(BASE + "/api/generate", data=dados,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.loads(r.read()).get("response", "").strip()

def responder_stream(prompt):
    # Igual a responder(), mas devolve os pedacos do texto conforme o modelo gera
    # (stream do Ollama) — usado para mostrar a resposta aparecendo aos poucos na tela.
    dados = json.dumps({"model": MODELO_RESPOSTA, "prompt": prompt, "stream": True}).encode("utf-8")
    req = urllib.request.Request(BASE + "/api/generate", data=dados,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        for linha in r:                      # cada linha e um JSON (NDJSON)
            linha = linha.strip()
            if not linha:
                continue
            try:
                obj = json.loads(linha)
            except ValueError:
                continue
            parte = obj.get("response", "")
            if parte:
                yield parte
            if obj.get("done"):
                break
