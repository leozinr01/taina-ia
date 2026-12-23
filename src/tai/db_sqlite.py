# Backend SQLite (arquivo unico data/tai.db). Padrao do prototipo.
# Mantem a API publica usada por search.py, web/server.py e cli/users.py.

import sqlite3, json, datetime
from . import ai as ia
from .config import DB_PATH, CASOS_TXT
from .db_common import (SEGMENTOS_PADRAO, _hash_senha, _confere_senha, _HASH_FALSO,
                        visivel, _quebrar, _texto_do_caso,
                        _semear_usuarios_demo, _migrar_do_txt)

BD = str(DB_PATH)

def conectar():
    c = sqlite3.connect(BD)
    c.row_factory = sqlite3.Row
    return c

def _add_col(c, tabela, coluna, tipo):
    cols = [r[1] for r in c.execute(f"PRAGMA table_info({tabela})")]
    if coluna not in cols:
        c.execute(f"ALTER TABLE {tabela} ADD COLUMN {coluna} {tipo}")

def iniciar():
    with conectar() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS casos(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            maquina   TEXT NOT NULL,
            data      TEXT,
            defeito   TEXT NOT NULL,
            causa     TEXT,
            pecas     TEXT,
            solucao   TEXT NOT NULL,
            tecnico   TEXT,
            setor     TEXT,
            status    TEXT DEFAULT 'nao revisado',
            embedding TEXT,
            criado_em TEXT
        )""")
        c.execute("""
        CREATE TABLE IF NOT EXISTS conversas(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            usuario   TEXT,
            pergunta  TEXT NOT NULL,
            resposta  TEXT,
            achou     INTEGER DEFAULT 0,
            caso_id   INTEGER,
            criado_em TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS empresas(
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS setores(
            id INTEGER PRIMARY KEY AUTOINCREMENT, empresa_id INTEGER, nome TEXT NOT NULL)""")
        c.execute("""CREATE TABLE IF NOT EXISTS maquinas(
            id INTEGER PRIMARY KEY AUTOINCREMENT, setor_id INTEGER, nome TEXT NOT NULL,
            codigo TEXT, marca TEXT, modelo TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS segmentos(
            id INTEGER PRIMARY KEY AUTOINCREMENT, nome TEXT NOT NULL UNIQUE)""")
        c.execute("""CREATE TABLE IF NOT EXISTS manuais(
            id INTEGER PRIMARY KEY AUTOINCREMENT, maquina_id INTEGER, titulo TEXT, criado_em TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS manual_trechos(
            id INTEGER PRIMARY KEY AUTOINCREMENT, manual_id INTEGER, pagina INTEGER,
            texto TEXT, embedding TEXT)""")
        _add_col(c, "casos", "maquina_id", "INTEGER")
        _add_col(c, "casos", "segmento", "TEXT")
        _add_col(c, "conversas", "empresa_id", "INTEGER")
    iniciar_usuarios()
    semear_usuarios()
    semear_segmentos()
    semear_estrutura()

def iniciar_usuarios():
    with conectar() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS usuarios(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome    TEXT NOT NULL,
            usuario TEXT NOT NULL UNIQUE,
            senha   TEXT NOT NULL,
            papel   TEXT NOT NULL DEFAULT 'tecnico'
        )""")
        _add_col(c, "usuarios", "empresa_id", "INTEGER")

def criar_usuario(nome, usuario, senha, papel="tecnico", empresa_id=None):
    with conectar() as c:
        c.execute("INSERT INTO usuarios(nome,usuario,senha,papel,empresa_id) VALUES (?,?,?,?,?)",
                  (nome, usuario, _hash_senha(senha), papel, empresa_id))

def definir_empresa_usuario(usuario, empresa_id):
    with conectar() as c:
        cur = c.execute("UPDATE usuarios SET empresa_id=? WHERE usuario=?", (empresa_id, usuario))
        return cur.rowcount

def autenticar(usuario, senha):
    with conectar() as c:
        r = c.execute("SELECT * FROM usuarios WHERE usuario=?", (usuario,)).fetchone()
    if r is None:
        _confere_senha(senha, _HASH_FALSO)   # tempo constante mesmo sem usuario
        return None
    if _confere_senha(senha, r["senha"]):
        return {"id": r["id"], "nome": r["nome"], "usuario": r["usuario"],
                "papel": r["papel"], "empresa_id": r["empresa_id"]}
    return None

def listar_usuarios():
    with conectar() as c:
        return [dict(r) for r in c.execute(
            "SELECT usuario, nome, papel, empresa_id FROM usuarios ORDER BY id")]

def atualizar_senha(usuario, nova):
    with conectar() as c:
        if not c.execute("SELECT 1 FROM usuarios WHERE usuario=?", (usuario,)).fetchone():
            return False
        c.execute("UPDATE usuarios SET senha=? WHERE usuario=?", (_hash_senha(nova), usuario))
        return True

def deletar_usuario(usuario):
    with conectar() as c:
        return c.execute("DELETE FROM usuarios WHERE usuario=?", (usuario,)).rowcount > 0

def semear_usuarios():
    # Cria dois usuarios de demonstracao com SENHA ALEATORIA, se ainda nao existir nenhum.
    with conectar() as c:
        n = c.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]
    if n != 0:
        return None
    return _semear_usuarios_demo(criar_usuario)

def semear_segmentos():
    with conectar() as c:
        n = c.execute("SELECT COUNT(*) FROM segmentos").fetchone()[0]
        if n == 0:
            c.executemany("INSERT INTO segmentos(nome) VALUES (?)", [(s,) for s in SEGMENTOS_PADRAO])

def listar_segmentos():
    with conectar() as c:
        return [r["nome"] for r in c.execute("SELECT nome FROM segmentos ORDER BY id")]

def criar_empresa(nome):
    with conectar() as c:
        return c.execute("INSERT INTO empresas(nome) VALUES (?)", (nome,)).lastrowid

def criar_setor(empresa_id, nome):
    with conectar() as c:
        return c.execute("INSERT INTO setores(empresa_id,nome) VALUES (?,?)", (empresa_id, nome)).lastrowid

def criar_maquina(setor_id, nome, codigo="", marca="", modelo=""):
    with conectar() as c:
        return c.execute("""INSERT INTO maquinas(setor_id,nome,codigo,marca,modelo)
                            VALUES (?,?,?,?,?)""", (setor_id, nome, codigo, marca, modelo)).lastrowid

def atualizar_maquina(id, nome=None, codigo=None, marca=None, modelo=None):
    sets, vals = [], []
    for col, val in [("nome", nome), ("codigo", codigo), ("marca", marca), ("modelo", modelo)]:
        if val is not None:
            sets.append(f"{col}=?"); vals.append(val)
    if not sets:
        return
    vals.append(id)
    with conectar() as c:
        c.execute(f"UPDATE maquinas SET {', '.join(sets)} WHERE id=?", vals)

def obter_maquina(id):
    with conectar() as c:
        r = c.execute("""SELECT m.*, s.nome AS setor_nome, e.nome AS empresa_nome
                         FROM maquinas m
                         LEFT JOIN setores s ON s.id=m.setor_id
                         LEFT JOIN empresas e ON e.id=s.empresa_id
                         WHERE m.id=?""", (id,)).fetchone()
        return dict(r) if r else None

def listar_estrutura(empresa_id=None):
    with conectar() as c:
        empresas = [dict(r) for r in c.execute("SELECT * FROM empresas ORDER BY nome")]
        setores = [dict(r) for r in c.execute("SELECT * FROM setores ORDER BY nome")]
        maquinas = [dict(r) for r in c.execute("SELECT * FROM maquinas ORDER BY nome")]
    if empresa_id is not None:
        empresas = [e for e in empresas if e["id"] == empresa_id]
    for s in setores:
        s["maquinas"] = [m for m in maquinas if m["setor_id"] == s["id"]]
    for e in empresas:
        e["setores"] = [s for s in setores if s["empresa_id"] == e["id"]]
    return empresas

def semear_estrutura():
    with conectar() as c:
        if c.execute("SELECT COUNT(*) FROM empresas").fetchone()[0] > 0:
            return
        casos = c.execute("SELECT id, maquina, setor FROM casos").fetchall()
    emp = criar_empresa("TAI Project")
    setor_cache, maq_cache = {}, {}
    for r in casos:
        maq_nome = (r["maquina"] or "?").strip() or "?"
        setor_nome = ((r["setor"] or "").strip() or "Geral")
        sk = setor_nome.lower()
        if sk not in setor_cache:
            setor_cache[sk] = criar_setor(emp, setor_nome)
        mk = maq_nome.lower()
        if mk not in maq_cache:
            maq_cache[mk] = criar_maquina(setor_cache[sk], maq_nome)
        with conectar() as c:
            c.execute("UPDATE casos SET maquina_id=? WHERE id=?", (maq_cache[mk], r["id"]))

def indexar_manual(maquina_id, titulo, caminho_pdf):
    from pypdf import PdfReader
    reader = PdfReader(caminho_pdf)
    with conectar() as c:
        mid = c.execute("INSERT INTO manuais(maquina_id,titulo,criado_em) VALUES (?,?,?)",
                        (maquina_id, titulo,
                         datetime.datetime.now().isoformat(timespec="seconds"))).lastrowid
    n = 0
    for i, page in enumerate(reader.pages, start=1):
        for chunk in _quebrar(page.extract_text() or ""):
            if len(chunk.strip()) < 25:
                continue
            emb = json.dumps(ia.embedding(chunk))
            with conectar() as c:
                c.execute("INSERT INTO manual_trechos(manual_id,pagina,texto,embedding) VALUES (?,?,?,?)",
                          (mid, i, chunk, emb))
            n += 1
    return {"manual_id": mid, "trechos": n}

def listar_manuais(empresa_id=None):
    with conectar() as c:
        rows = [dict(r) for r in c.execute("""
            SELECT m.*, mq.nome AS maquina_nome, s.empresa_id AS empresa_id,
                   (SELECT COUNT(*) FROM manual_trechos t WHERE t.manual_id=m.id) AS trechos
            FROM manuais m
            LEFT JOIN maquinas mq ON mq.id=m.maquina_id
            LEFT JOIN setores s ON s.id=mq.setor_id
            ORDER BY m.id DESC""")]
    if empresa_id is not None:
        rows = [r for r in rows if visivel(r.get("empresa_id"), empresa_id)]
    return rows

def buscar_manual(pergunta, k=2, empresa_id=None):
    import math
    with conectar() as c:
        rows = c.execute("""SELECT t.pagina, t.texto, t.embedding, m.titulo, s.empresa_id AS emp
                            FROM manual_trechos t JOIN manuais m ON m.id=t.manual_id
                            LEFT JOIN maquinas mq ON mq.id=m.maquina_id
                            LEFT JOIN setores s ON s.id=mq.setor_id
                            WHERE t.embedding IS NOT NULL""").fetchall()
    if empresa_id is not None:
        rows = [r for r in rows if visivel(r["emp"], empresa_id)]
    if not rows:
        return []
    vp = ia.embedding(pergunta)
    def cos(a, b):
        s = sum(x*y for x, y in zip(a, b))
        na = math.sqrt(sum(x*x for x in a)); nb = math.sqrt(sum(y*y for y in b))
        return s/(na*nb) if na and nb else 0.0
    notas = [(round(cos(vp, json.loads(r["embedding"])), 3), r["titulo"], r["pagina"], r["texto"])
             for r in rows]
    notas.sort(reverse=True, key=lambda x: x[0])
    return notas[:k]

def inserir(maquina, defeito, solucao, causa="", pecas="", tecnico="", setor="",
            data=None, maquina_id=None, segmento=""):
    data = data or datetime.date.today().strftime("%d/%m/%Y")
    d = {"maquina":maquina,"data":data,"defeito":defeito,"causa":causa,"pecas":pecas,
         "solucao":solucao,"tecnico":tecnico,"setor":setor,"segmento":segmento}
    emb = json.dumps(ia.embedding(_texto_do_caso(d)))
    with conectar() as c:
        cur = c.execute("""INSERT INTO casos
            (maquina,data,defeito,causa,pecas,solucao,tecnico,setor,segmento,maquina_id,embedding,criado_em)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (maquina,data,defeito,causa,pecas,solucao,tecnico,setor,segmento,maquina_id,emb,
             datetime.datetime.now().isoformat(timespec="seconds")))
        return cur.lastrowid

def listar():
    with conectar() as c:
        return [dict(r) for r in c.execute("""
            SELECT c.*, s.empresa_id AS empresa_id
            FROM casos c
            LEFT JOIN maquinas m ON m.id=c.maquina_id
            LEFT JOIN setores s ON s.id=m.setor_id
            ORDER BY c.id""")]

def obter(id):
    with conectar() as c:
        r = c.execute("SELECT * FROM casos WHERE id=?", (id,)).fetchone()
        return dict(r) if r else None

def empresa_do_setor(setor_id):
    with conectar() as c:
        r = c.execute("SELECT empresa_id FROM setores WHERE id=?", (setor_id,)).fetchone()
    return r["empresa_id"] if r else None

def empresa_da_maquina(maquina_id):
    with conectar() as c:
        r = c.execute("""SELECT s.empresa_id AS e FROM maquinas m
                         LEFT JOIN setores s ON s.id=m.setor_id WHERE m.id=?""", (maquina_id,)).fetchone()
    return r["e"] if r else None

def empresa_do_caso(caso_id):
    with conectar() as c:
        r = c.execute("""SELECT s.empresa_id AS e FROM casos c
                         LEFT JOIN maquinas m ON m.id=c.maquina_id
                         LEFT JOIN setores s ON s.id=m.setor_id WHERE c.id=?""", (caso_id,)).fetchone()
    return r["e"] if r else None

def maquina_existe(maquina_id):
    with conectar() as c:
        return c.execute("SELECT 1 FROM maquinas WHERE id=?", (maquina_id,)).fetchone() is not None

def definir_status(id, status):
    with conectar() as c:
        c.execute("UPDATE casos SET status=? WHERE id=?", (status, id))

def listar_com_vetores():
    saida = []
    for r in listar():
        if not r["embedding"]:
            continue
        texto = f"CASO {r['id']:03d} | " + _texto_do_caso(r)
        saida.append((texto, r["id"], r["maquina"], r.get("segmento"),
                      r.get("empresa_id"), json.loads(r["embedding"])))
    return saida

def quantidade():
    with conectar() as c:
        return c.execute("SELECT COUNT(*) FROM casos").fetchone()[0]

def resumo():
    with conectar() as c:
        total = c.execute("SELECT COUNT(*) FROM casos").fetchone()[0]
        maquinas = c.execute("SELECT COUNT(DISTINCT lower(trim(maquina))) FROM casos").fetchone()[0]
        revisados = c.execute("SELECT COUNT(*) FROM casos WHERE status='revisado'").fetchone()[0]
        sem_resp = c.execute("SELECT COUNT(*) FROM conversas WHERE achou=0").fetchone()[0]
    return {"casos": total, "maquinas": maquinas, "revisados": revisados, "sem_resposta": sem_resp}

def registrar_conversa(usuario, pergunta, resposta, achou, caso_id=None, empresa_id=None):
    with conectar() as c:
        c.execute("""INSERT INTO conversas(usuario,pergunta,resposta,achou,caso_id,empresa_id,criado_em)
                     VALUES (?,?,?,?,?,?,?)""",
                  (usuario, pergunta, resposta, 1 if achou else 0, caso_id, empresa_id,
                   datetime.datetime.now().isoformat(timespec="seconds")))

def listar_conversas(limite=100, empresa_id=None):
    with conectar() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM conversas ORDER BY id DESC LIMIT ?", (limite,))]
    if empresa_id is not None:
        rows = [r for r in rows if visivel(r.get("empresa_id"), empresa_id)]
    return rows

def migrar_do_txt():
    return _migrar_do_txt(inserir, CASOS_TXT)
