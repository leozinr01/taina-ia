"""Migra os dados do SQLite (data/tai.db) para o PostgreSQL (DATABASE_URL).

Uso:
    python -m tai.migrate            # cria o schema no Postgres e copia os dados
    python -m tai.migrate --force    # copia mesmo se o destino ja tiver dados

Pre-requisitos: DATABASE_URL definido no .env e o SQLite existente em data/tai.db.
Os embeddings (texto JSON) sao copiados como estao — nao e preciso reindexar no Ollama.
"""

import sys, sqlite3
from . import config, db_postgres as pg

# Ordem de copia (nao ha FK declarada, mas mantem uma ordem logica).
TABELAS = ["empresas", "setores", "maquinas", "segmentos", "usuarios",
           "casos", "manuais", "manual_trechos", "conversas"]

def _colunas_sqlite(sc, tabela):
    return [r[1] for r in sc.execute(f"PRAGMA table_info({tabela})")]

def _destino_vazio(pc):
    for t in ("casos", "usuarios", "empresas"):
        if pc.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"] > 0:
            return False
    return True

def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    forcar = "--force" in argv

    if not config.USE_POSTGRES:
        print("DATABASE_URL nao definido. Configure o .env para apontar ao Postgres."); return 1
    if not config.DB_PATH.exists():
        print(f"SQLite nao encontrado em {config.DB_PATH}. Nada a migrar."); return 1

    print("Criando schema no Postgres (se necessario)...")
    pg.criar_schema()

    with pg.conectar() as pc:
        if not forcar and not _destino_vazio(pc):
            print("O banco de destino JA tem dados. Use --force para copiar mesmo assim "
                  "(pode duplicar). Abortando."); return 1

    sconn = sqlite3.connect(str(config.DB_PATH))
    sconn.row_factory = sqlite3.Row
    sc = sconn.cursor()

    total = {}
    with pg.conectar() as pc:
        for t in TABELAS:
            cols = _colunas_sqlite(sc, t)
            if not cols:
                continue
            linhas = sc.execute(f"SELECT * FROM {t}").fetchall()
            if not linhas:
                total[t] = 0
                continue
            lista_cols = ", ".join(cols)
            marcadores = ", ".join(["%s"] * len(cols))
            dados = [tuple(r[c] for c in cols) for r in linhas]
            pc.cursor().executemany(
                f"INSERT INTO {t} ({lista_cols}) VALUES ({marcadores})", dados)
            total[t] = len(dados)
        # Ajusta as sequencias de IDENTITY para max(id) de cada tabela.
        for t in TABELAS:
            pc.execute(f"""
                SELECT setval(pg_get_serial_sequence('{t}','id'),
                              (SELECT COALESCE(MAX(id),1) FROM {t}),
                              (SELECT COUNT(*)>0 FROM {t}))""")
    sconn.close()

    print("Copiado:")
    for t in TABELAS:
        print(f"   {t:<16} {total.get(t,0)} linha(s)")
    print("Migracao concluida.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
