# Tainá — Assistente de Manutenção (IA privada)

A **Tainá** é uma IA de manutenção industrial que **roda 100% dentro da empresa** (sem nuvem). O técnico
descreve um defeito e o sistema busca, **por significado (RAG)**, os casos que já foram
resolvidos e trechos de manuais — respondendo **só com base no que está registrado**,
sempre citando a fonte, ou dizendo que não sabe (nunca inventa).

> Protótipo. SQLite + Ollama local. A fundação para produção (PostgreSQL/pgvector) está
> documentada em [`docs/migracao-postgres.md`](docs/migracao-postgres.md).

## Estrutura do projeto

```
taina/
├── pyproject.toml          # metadados, dependências e entry points
├── requirements.txt        # dependências de runtime
├── README.md
├── src/tai/                # o pacote da aplicação
│   ├── __main__.py         # `python -m tai` → sobe o servidor web
│   ├── config.py           # caminhos, constantes e seleção de backend
│   ├── db.py               # fachada: escolhe o backend (SQLite ou Postgres)
│   ├── db_common.py        # lógica de banco independente de backend
│   ├── db_sqlite.py        # backend SQLite (padrão do protótipo)
│   ├── db_postgres.py      # backend PostgreSQL (psycopg) — quando houver DATABASE_URL
│   ├── migrate.py          # `python -m tai.migrate` → copia SQLite → Postgres
│   ├── search.py           # busca vetorial (RAG) sobre os casos
│   ├── ai.py               # ponte com a IA local (Ollama)
│   ├── web/
│   │   ├── server.py       # servidor HTTP + rotas
│   │   └── templates/
│   │       └── index.html  # a interface (HTML/CSS/JS)
│   └── cli/
│       └── users.py        # gestão de usuários pelo terminal
├── data/
│   └── tai.db              # banco local (não versionado)
├── docs/
│   └── migracao-postgres.md
├── legacy/                 # versão inicial da demo (descontinuada)
│   ├── perguntar.py
│   └── casos.txt
└── tests/
    └── test_smoke.py
```

## Pré-requisitos

- **Python 3.10+**
- **[Ollama](https://ollama.com)** rodando localmente com os modelos:
  ```bash
  ollama pull qwen2.5:3b         # respostas
  ollama pull nomic-embed-text   # embeddings (busca)
  ```

## Instalação

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate    |    Linux/Mac:  source .venv/bin/activate
pip install -e .            # instala o pacote 'tai' + dependências
```

## Como rodar

### Banco de dados: SQLite (padrão) ou PostgreSQL

Por padrão usa **SQLite** (`data/tai.db`) — zero configuração, ideal para a demo.

Para usar **PostgreSQL** (produção: multiusuário, servidor, concorrência), crie um
`.env` na raiz (não é versionado):

```
DATABASE_URL=postgresql://usuario:senha@127.0.0.1:5432/tai
```

Com `DATABASE_URL` definido, a aplicação passa a usar o Postgres automaticamente.
Para levar os dados existentes do SQLite para o Postgres (uma vez):

```bash
pip install -e ".[postgres]"     # instala o driver psycopg
python -m tai.migrate            # cria o schema e copia os dados (embeddings inclusos)
```

> **pgvector:** os embeddings ficam em coluna `text` (JSON) e a similaridade é
> calculada em Python — igual ao SQLite, e suficiente para a escala atual. Quando o
> `pgvector` estiver instalado no servidor, basta trocar a coluna para `vector(768)` e
> ordenar por `embedding <=> consulta` no SQL; a API pública não muda.

### Rodar

```bash
python -m tai              # sobe o chat em http://localhost:8000
```

### Voz (opcional)

- **Saída (ler respostas):** botão 🔊 no topo — usa a voz do sistema no navegador, sem instalar nada.
- **Entrada (falar a pergunta):** botão de microfone no campo — grava, transcreve com
  **Whisper local** e já dispara a pergunta. Nada de áudio sai da máquina. Para habilitar:

  ```bash
  pip install -e ".[voz]"    # faster-whisper + av (o modelo baixa na 1a vez, ~480 MB)
  ```

  Modelo configurável por `TAI_WHISPER_MODEL` (padrão `small`; use `base`/`tiny` para algo
  mais leve, ou `TAI_WHISPER_DEVICE=cuda` com GPU).

Na **primeira execução** (banco vazio), são criados dois usuários de demonstração
(`tecnico` e `supervisor`) com **senha aleatória**, impressa **uma única vez no console**
— anote. Para trocar depois:

```bash
python -m tai.cli.users senha tecnico <nova_senha>
```

> Não há senha fixa no código (o repositório é público). Um usuário pode ser tornado
> "global" (enxerga todas as empresas) com `python -m tai.cli.users empresa <usuario> 0`.

## Linha de comando (usuários)

```bash
python -m tai.cli.users list
python -m tai.cli.users add joao 1234 "João Silva" tecnico
python -m tai.cli.users senha joao nova_senha
python -m tai.cli.users empresa joao 1       # limita à empresa 1 (0 = vê tudo)
```

## Testes

```bash
pip install -e ".[dev]"
pytest
```

Os testes de fumaça cobrem funções puras (hash de senha, visibilidade por empresa,
cosseno, quebra de texto) e não dependem de rede nem do Ollama.
