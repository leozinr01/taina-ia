# Caminhos e constantes do projeto, num lugar so.
# Mantem o codigo sem caminhos "chumbados" e facil de mudar (ex.: na migracao pro Postgres).

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent      # .../src/tai
PROJECT_ROOT = PACKAGE_DIR.parent.parent           # raiz do repositorio

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "tai.db"

LEGACY_DIR = PROJECT_ROOT / "legacy"
CASOS_TXT = LEGACY_DIR / "casos.txt"                # seed antigo (migra uma vez, se o banco estiver vazio)

# Garante que a pasta de dados exista antes de abrir o banco.
DATA_DIR.mkdir(parents=True, exist_ok=True)
