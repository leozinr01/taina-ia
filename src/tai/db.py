# Camada de banco: FACHADA que escolhe o backend conforme a configuracao.
#   - SQLite (data/tai.db)  -> padrao do prototipo
#   - PostgreSQL            -> quando DATABASE_URL estiver definido (.env)
# O resto do app importa sempre `from .. import db as banco` e nao sabe qual backend roda.

from . import config

if config.USE_POSTGRES:
    from . import db_postgres as _impl
else:
    from . import db_sqlite as _impl

BACKEND = "postgres" if config.USE_POSTGRES else "sqlite"

# Reexporta tudo do backend escolhido (inclui helpers com _ unico), menos dunders.
globals().update({k: v for k, v in vars(_impl).items() if not k.startswith("__")})

# Manutencao pela linha de comando:
#   python -m tai.db            -> cria o schema (e migra do legacy/casos.txt se vazio)
#   python -m tai.db listar     -> mostra os casos
if __name__ == "__main__":
    import sys
    iniciar()                                  # noqa: F821 (vem do backend via globals)
    if len(sys.argv) > 1 and sys.argv[1] == "listar":
        for r in listar():                     # noqa: F821
            print(f"CASO {r['id']:03d} | {r['maquina']} | {r['data']} | status: {r['status']}")
            print(f"   defeito: {r['defeito']}")
            print(f"   solucao: {r['solucao']}\n")
    else:
        if quantidade() == 0:                  # noqa: F821
            n = migrar_do_txt()                # noqa: F821
            print(f"Banco ({BACKEND}) criado. Migrei {n} casos do legacy/casos.txt.")
        else:
            print(f"Banco ({BACKEND}) ja tem {quantidade()} casos.")  # noqa: F821
