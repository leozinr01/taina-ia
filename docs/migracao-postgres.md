# Escopo — Migração SQLite → PostgreSQL (TAI Project)

> Documento para retomar em outro chat. Resume o estado atual e os passos da migração.

> **STATUS (2026-12-23): migração implementada.** Backend duplo pronto
> (`db_sqlite`/`db_postgres`, selecionado por `DATABASE_URL`); dados migrados para o
> Postgres local (banco `tai`) com `python -m tai.migrate`. Paridade testada: login,
> estrutura, casos, manuais, conversas e consulta RAG ponta a ponta.
> **Pendência:** `pgvector` não está instalado no servidor (PostgreSQL 18 no Windows),
> então a similaridade segue em Python (passos 3/6 abaixo ficam para quando a extensão
> for instalada — ver nota no README).

## Objetivo
Trocar o banco local (SQLite, arquivo `tai.db`) por **PostgreSQL** (servidor de verdade), para:
- aguentar **vários usuários ao mesmo tempo** (SQLite trava em escrita concorrente);
- rodar num **servidor** com backup/HTTPS (hoje é um arquivo na máquina);
- fazer a **busca vetorial no banco** com **pgvector** (hoje é cosseno "na mão" em Python, O(n));
- **casar com o SmartTAI** (que já é Postgres/Supabase), facilitando a integração.

Não é urgente para o protótipo (SQLite dá conta da demo). É fundação para **produção**.

## Estado atual (o que vai mudar)
- Todo o acesso a banco está **concentrado em `banco.py`** (bom: mudança contida; o resto do código quase não muda).
- `banco.py` usa `sqlite3`. A busca vetorial está em `busca.py` (`_cosseno`) e em `banco.buscar_manual` (loop Python sobre embeddings guardados como JSON em texto).
- Embeddings: gerados por `ia.embedding` (Ollama, modelo `nomic-embed-text`) e salvos como JSON na coluna `embedding` (casos) e `manual_trechos.embedding`.

### Tabelas atuais (SQLite)
- `casos` (maquina, data, defeito, causa, pecas, solucao, tecnico, setor, status, embedding, criado_em, **maquina_id**, **segmento**)
- `conversas` (usuario, pergunta, resposta, achou, caso_id, criado_em)
- `usuarios` (nome, usuario, senha[pbkdf2-sha512], papel, **empresa_id**)
- `empresas` (nome) → `setores` (empresa_id, nome) → `maquinas` (setor_id, nome, codigo, marca, modelo)
- `segmentos` (nome) — lista fixa (pneumática, elétrica, etc.)
- `manuais` (maquina_id, titulo, criado_em) → `manual_trechos` (manual_id, pagina, texto, embedding)

## Passos da migração
1. **Subir o Postgres** — decidir: Docker local (`postgres` + extensão `pgvector`) **ou** um projeto Supabase. (Para produção on-premise: Postgres local/servidor da empresa, não nuvem.)
2. **Habilitar pgvector** (`CREATE EXTENSION vector`).
3. **Recriar o schema** em Postgres (mesmo desenho; ajustes de dialeto: `AUTOINCREMENT`→`SERIAL/IDENTITY`, `embedding` vira coluna tipo `vector(768)` em vez de TEXT JSON). Dimensão do nomic-embed-text = **768**.
4. **Migrar os dados** do `tai.db`: copiar linhas; reconverter os embeddings JSON → tipo `vector`.
5. **Trocar a camada de banco no `banco.py`**: de `sqlite3` para **psycopg (v3)** — ou um ORM se preferir. Manter as MESMAS funções públicas (iniciar, inserir, listar, buscar_manual, criar_*, etc.) para o `chat.py` não mudar.
6. **Trocar a busca** `_cosseno`/loop por **consulta pgvector** (`ORDER BY embedding <=> :q LIMIT k`), tanto para casos quanto para `manual_trechos`. Manter o bônus de segmento e o filtro por empresa como `WHERE`.
7. **Variáveis de ambiente** para a string de conexão (não deixar credencial no código).
8. **Testar** paridade: login, registrar, consultar (histórico→manual), segmento, permissão por empresa, manuais.

## Decisões em aberto (confirmar antes de começar)
- **Onde roda o Postgres:** Docker local (dev) → servidor on-premise (prod). Supabase só se o owner topar nuvem para a base de conhecimento (hoje a regra é "tudo local").
- **psycopg puro vs ORM** (ex.: SQLAlchemy). psycopg mantém o estilo atual (SQL direto) e é o caminho mais curto.
- **Reaproveitar os embeddings** já gerados (copiar) vs reindexar do zero.

## Fora deste escopo (produção, depois)
- Servidor sempre-ligado + HTTPS + sessões persistentes (hoje em memória).
- Importar máquinas reais do SmartTAI (Supabase, só leitura) — ver item #1 no Orca.
- Casos e manuais reais (depende do chefe: planta-piloto + quem coleta).
- Fase 2: fotos/áudio/vídeo, relatórios de defeitos recorrentes.

## Como está o protótipo hoje (contexto)
Pasta: `C:\Users\lucas\OneDrive\Desktop\tainaia`. Rodar: `python chat.py` → http://localhost:8000.
Arquivos: `chat.py` (web + rotas), `banco.py` (DB), `busca.py` (RAG), `ia.py` (Ollama), `usuario.py` (CLI de usuários), `tai.db` (banco).
Todas as funcionalidades do desenho estão prontas (captura, busca, manuais, segmento, estrutura empresa→setor→máquina, cadastro pela tela, permissão por empresa).
