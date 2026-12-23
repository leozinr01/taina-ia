# Logica de banco INDEPENDENTE de backend (serve para SQLite e Postgres):
# hashing de senha, regra de visibilidade por empresa, quebra de texto e o texto do caso.

import hashlib, secrets

SEGMENTOS_PADRAO = ["Pneumática", "Hidráulica", "Elétrica", "Mecânica",
                    "Refrigeração", "Instrumentação", "Automação",
                    "Criogenia", "Gases medicinais", "Outros"]

def _hash_senha(senha, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha512", senha.encode("utf-8"), salt.encode("utf-8"), 200000)
    return salt + "$" + h.hex()

def _confere_senha(senha, guardado):
    try:
        salt, _ = guardado.split("$", 1)
    except (ValueError, AttributeError):
        return False
    return secrets.compare_digest(_hash_senha(senha, salt), guardado)

# Hash "descartavel": usado quando o usuario nao existe, para o login gastar o mesmo
# tempo (PBKDF2) de quando existe — evita enumerar usuarios pelo tempo de resposta.
_HASH_FALSO = _hash_senha("x")

def visivel(emp_item, emp_user):
    # emp_user None = usuario global (ve tudo); senao ve so a sua empresa ou itens sem empresa
    return emp_user is None or emp_item is None or emp_item == emp_user

def _quebrar(texto, tam=800):
    texto = " ".join((texto or "").split())
    return [texto[i:i+tam] for i in range(0, len(texto), tam)]

def _texto_do_caso(d):
    # Texto que vira embedding e que a IA le. Junta os campos num bloco so.
    return (f"Maquina: {d['maquina']} | Segmento: {d.get('segmento','')} | Data: {d.get('data','')}\n"
            f"Defeito: {d['defeito']}\n"
            f"Causa: {d.get('causa','')}\n"
            f"Pecas trocadas: {d.get('pecas','')}\n"
            f"Solucao: {d['solucao']}")

def _cos(a, b):
    import math
    s = sum(x*y for x, y in zip(a, b))
    na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
    return s/(na*nb) if na and nb else 0.0

def _semear_usuarios_demo(criar_usuario_fn):
    # Senhas ALEATORIAS (nunca fixas no codigo); exibidas uma vez no console.
    criados = []
    for nome, login, papel in [("João (Técnico)", "tecnico", "tecnico"),
                               ("Marina (Supervisora)", "supervisor", "supervisor")]:
        senha = secrets.token_urlsafe(9)
        criar_usuario_fn(nome, login, senha, papel)
        criados.append((login, senha, papel))
    print("=" * 56)
    print(" Usuarios de demonstracao criados (anote — so aparece agora):")
    for login, senha, papel in criados:
        print(f"   {login:<12} senha: {senha:<16} ({papel})")
    print("=" * 56)
    return criados

def _migrar_do_txt(inserir_fn, caminho_txt):
    import os, re
    txt = str(caminho_txt)
    if not os.path.exists(txt):
        return 0
    blocos = re.split(r"\n(?=CASO\s*\d)", open(txt, encoding="utf-8").read().strip())
    n = 0
    for b in blocos:
        b = b.strip()
        if not b:
            continue
        def pega(rotulo):
            m = re.search(rotulo + r":\s*(.+)", b)
            return m.group(1).strip() if m else ""
        maq = re.search(r"M[aá]quina:\s*([^|]+)", b)
        data = re.search(r"Data:\s*([^|]+)", b)
        tec = re.search(r"T[eé]cnico:\s*([^|\n]+)", b)
        inserir_fn(
            maquina=(maq.group(1).strip() if maq else "?"),
            data=(data.group(1).strip() if data else None),
            defeito=pega("Defeito"),
            causa=pega("Causa"),
            pecas=pega("Pe[cç]as trocadas"),
            solucao=pega("Solu[cç][aã]o"),
            tecnico=(tec.group(1).strip() if tec else ""),
        )
        n += 1
    return n
