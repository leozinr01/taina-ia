# Caminhos, constantes e selecao do backend de banco, num lugar so.
# Mantem o codigo sem caminhos/credenciais "chumbados".

import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent      # .../src/tai
PROJECT_ROOT = PACKAGE_DIR.parent.parent           # raiz do repositorio

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "tai.db"

LEGACY_DIR = PROJECT_ROOT / "legacy"
CASOS_TXT = LEGACY_DIR / "casos.txt"                # seed antigo (migra uma vez, se o banco estiver vazio)

# Garante que a pasta de dados exista antes de abrir o banco.
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _carregar_dotenv():
    # Le um arquivo .env simples (CHAVE=valor) na raiz, sem dependencia externa.
    # Nao sobrescreve variaveis que ja existam no ambiente.
    env = PROJECT_ROOT / ".env"
    if not env.exists():
        return
    for linha in env.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        chave, _, valor = linha.partition("=")
        chave, valor = chave.strip(), valor.strip().strip('"').strip("'")
        os.environ.setdefault(chave, valor)


_carregar_dotenv()

# Backend de banco: Postgres se houver DATABASE_URL; senao, SQLite (padrao do prototipo).
# Ex.: DATABASE_URL=postgresql://postgres:senha@127.0.0.1:5432/tai
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
USE_POSTGRES = bool(DATABASE_URL)

# Dimensao do embedding do nomic-embed-text (coluna vector(N) no Postgres).
EMBED_DIM = 768
