# Busca por significado (RAG), lendo os casos do banco de dados.
# Acha so os casos mais parecidos com a pergunta, em vez de mandar todos para a IA.

import math
from . import ai as ia, db as banco

def _cosseno(a, b):
    soma = sum(x*y for x, y in zip(a, b))
    na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
    return soma / (na*nb) if na and nb else 0.0

def buscar(pergunta, k=3, segmento=None, empresa_id=None):
    """Retorna os k casos mais parecidos: lista de (id, nota, texto).
    'segmento' da um bonus aos casos da disciplina; 'empresa_id' filtra por empresa."""
    casos = banco.listar_com_vetores()   # (texto, id, maquina, segmento, empresa_id, vetor)
    if not casos:
        return []
    vp = ia.embedding(pergunta)
    seg = (segmento or "").strip().lower()
    notas = []
    for texto, _id, _maq, cseg, cemp, vetor in casos:
        if not banco.visivel(cemp, empresa_id):
            continue
        nota = _cosseno(vp, vetor)
        if seg and cseg and cseg.strip().lower() == seg:
            nota += 0.04   # bonus de segmento (prioriza a disciplina certa)
        notas.append((round(nota, 3), _id, texto))
    notas.sort(reverse=True, key=lambda x: x[0])
    return [(_id, nota, texto) for nota, _id, texto in notas[:k]]

# Teste:  python -m tai.search "a injetora esta esquentando"
if __name__ == "__main__":
    import sys
    banco.iniciar()
    pergunta = " ".join(sys.argv[1:]) or "a injetora esta esquentando e com barulho"
    print(f"\nPergunta: {pergunta}\n\nCasos mais parecidos (nota de 0 a 1):\n")
    for _id, nota, texto in buscar(pergunta, k=3):
        print(f"  [{nota}]  {texto.splitlines()[0]}")
