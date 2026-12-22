# Demonstracao pequena da ideia do TAI Project.
# Le os casos de manutencao, junta com a pergunta e manda para a IA local.
# A IA responde SO com base nos casos, cita o caso usado, ou diz que nao sabe.

import sys, json, urllib.request, os

MODELO = "qwen2.5:3b"  # modelo pequeno-medio, melhor em portugues

pasta = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(pasta, "casos.txt"), encoding="utf-8") as f:
    casos = f.read()

pergunta = " ".join(sys.argv[1:]).strip()
if not pergunta:
    pergunta = input("Descreva o problema: ").strip()

instrucoes = (
    "Voce e um assistente de manutencao. Responda SOMENTE com base nos casos abaixo. "
    "Se um caso parecido existir, diga qual CASO e o que foi feito, citando o numero do caso. "
    "Se nenhum caso ajudar, responda exatamente: 'Nao encontrei caso parecido registrado.' "
    "Nunca invente solucao que nao esteja nos casos. Responda em portugues, curto.\n\n"
    f"CASOS REGISTRADOS:\n{casos}\n\n"
    f"PERGUNTA DO TECNICO: {pergunta}\n\nRESPOSTA:"
)

dados = json.dumps({"model": MODELO, "prompt": instrucoes, "stream": False}).encode("utf-8")
req = urllib.request.Request("http://localhost:11434/api/generate", data=dados,
                             headers={"Content-Type": "application/json"})

print("\nPensando (pode demorar um pouco neste notebook)...\n")
with urllib.request.urlopen(req, timeout=600) as r:
    resp = json.loads(r.read())

print("=" * 60)
print("PERGUNTA:", pergunta)
print("-" * 60)
print("RESPOSTA DA IA:")
print(resp.get("response", "").strip())
print("=" * 60)
