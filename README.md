# Private Knowledge Worker

Ask questions about your own Google Docs and get answers with links to the Docs they came from. It runs on your machine, reads Drive with read-only access, and keeps its index in your own PostgreSQL database.

## What it does

- **Connect Google** with read-only Drive and Docs access.
- **Choose folders and Docs** in My Drive. Every Google Doc you own inside a chosen folder, including nested folders, gets indexed, plus any Doc you pick on its own. Choose **My Drive (top level)** to also include Docs that aren't in any folder.
- **Or pick single Docs** in the picker's **Docs** tab: search your Docs by title or folder and tick just the ones you want.
- **Sync.** The first sync reads everything. Later syncs only process what changed in Drive since the last one: edits, renames, moves and deletions.
- **Ask.** Questions are answered only from your Docs, with citations. If your Docs don't contain the answer, it says so instead of guessing.
- **Evaluate retrieval.** Measure how well different chunking and search setups find the right Doc for a set of your own questions (Hit@K, MRR).
- **Delete everything.** One action revokes Google access and deletes all local data.

### Not supported (yet)

- Files that aren't native Google Docs: Word files, PDFs and Sheets are skipped. Sources shows how many were skipped. To include a Word file, open it in Google Docs and choose **File → Save as Google Docs**.
- Docs owned by someone else, and Shared Drives.
- Automatic background syncing. You sync from the app.
- More than one user per installation.

## How it works

```text
Google Drive/Docs ──(read-only OAuth)──▶ FastAPI backend ──▶ PostgreSQL + pgvector
                                            │   sync: list → fetch → chunk → embed
                                            │   ask:  hybrid search → grounded answer
                                            ▼
                                OpenAI (embeddings, chat)
                                            ▲
                         React frontend ────┘ (http://127.0.0.1:5173)
```

See [docs/architecture.md](docs/architecture.md) for the data model, the sync flow and how answers are produced.

How-to guides: [syncing](docs/sync.md), [database migrations](docs/migrations.md) and [retrieval evaluations](docs/evaluations.md). To try it without your own documents, use the [made-up sample Docs](docs/examples/README.md).

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Alembic.
- **Frontend:** React, Vite, Tailwind CSS.
- **Search:** pgvector similarity search combined with PostgreSQL full-text search (Reciprocal Rank Fusion), optionally re-ordered by a local cross-encoder.
- **Security:** Google refresh tokens are encrypted at rest with Fernet. Logs never record tokens or Doc titles.

## Quick start

You need Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node.js 20.19+ with npm, Docker, a Google Cloud project (see [Google Cloud setup](#google-cloud-setup)) and an OpenAI API key.

1. Install dependencies:

   ```bash
   make install
   ```

2. Create your settings file:

   ```bash
   cp .env.example .env
   ```

3. Fill in `.env`:

   - `OAUTH_CLIENT_ID` and `OAUTH_CLIENT_SECRET`: from Google Cloud.
   - `OPENAI_API_KEY`.
   - `TOKEN_ENCRYPTION_KEY`: generate one with this command.

     ```bash
     uv run --project backend python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
     ```

   - `POSTGRES_PASSWORD` and `POSTGRES_TEST_PASSWORD`: choose passwords. Use the same ones inside `DATABASE_URL` and `TEST_DATABASE_URL`.

4. Start PostgreSQL. This runs a dev database on port 5432 and a test database on 5433:

   ```bash
   make db-up
   ```

5. Create the tables in the dev and test databases:

   ```bash
   make migrate
   make migrate-test
   ```

6. Create the default chunking and embedding plan:

   ```bash
   make seed-processing-plan
   ```

7. Run the backend, the sync worker and the frontend, each in its own terminal:

   ```bash
   make dev-backend
   make dev-worker
   make dev-frontend
   ```

   The API only queues syncs; the worker runs them. Without it, a sync stays pending.

8. Open <http://127.0.0.1:5173>, connect Google, choose folders and sync.

Use `127.0.0.1` rather than `localhost` throughout. The login cookie is tied to the host name, so mixing the two loses your session.

## Google Cloud setup

In [Google Cloud Console](https://console.cloud.google.com/):

1. Create or select a project.
2. Enable the **Google Drive API** and the **Google Docs API**.
3. Configure the OAuth consent screen as an **External** app in testing mode.
4. Add these scopes:
   - `openid`
   - `email`
   - `profile`
   - `https://www.googleapis.com/auth/drive.readonly`
   - `https://www.googleapis.com/auth/documents.readonly`
5. Add your Google account under **Test users**.
6. Create an OAuth client ID of type **Web application**, with:
   - authorized JavaScript origins:
     - `http://127.0.0.1:5173`
     - `http://localhost:5173`
   - authorized redirect URIs:
     - `http://127.0.0.1:8000/api/v1/auth/google/callback`
     - `http://localhost:8000/api/v1/auth/google/callback`
7. Copy the client ID and secret into `.env`. Never commit `.env`.

For a deployed instance, add its frontend origin and backend callback URI to the same client, and set `BACKEND_URL`, `FRONTEND_URL` and `CORS_ORIGINS` to match.

## Configuration

Every setting lives in `.env`, and [`.env.example`](.env.example) lists them all. The ones you're most likely to change:

| Setting                                    | Default                           | Notes                                                                                            |
| ------------------------------------------ | --------------------------------- | ------------------------------------------------------------------------------------------------ |
| `CHAT_MODEL`                               | `gpt-4.1`                         | Smaller models answered from unrelated Docs in testing.                                          |
| `EMBEDDING_MODEL` / `EMBEDDING_DIMENSIONS` | `text-embedding-3-small` / `1536` | Changing them requires re-indexing with a new processing plan.                                   |
| `TOKEN_ENCRYPTION_KEY`                     | none                              | Accepts a comma-separated list, for key rotation.                                                |
| `SYNC_CONCURRENCY`                         | `4`                               | Docs downloaded and embedded at once during a sync (1–16). Lower it if syncs hit rate limits.    |
| `RERANKER`                                 | `none`                            | `cross-encoder` re-orders hybrid results with a local model (`RERANKER_MODEL`, downloaded once). |

To rotate the token key:

1. Put the new key first, as `new,old`.
2. Restart the backend.
3. Run `make rotate-token-key`.
4. Remove the old key.

## Development

```bash
make help          # every command
make lint          # ruff + eslint
make format-check  # ruff format + prettier
make typecheck     # mypy
make test          # backend (pytest, uses the test database) + frontend (vitest)
make build         # production frontend build
```

Husky runs the same checks as CI before every push, plus a secret scan and a check for leftover debug prints. Commits follow [Conventional Commits](https://www.conventionalcommits.org/). See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

The API is served at <http://127.0.0.1:8000/api/v1/>, with interactive documentation at <http://127.0.0.1:8000/docs>.

## Troubleshooting

| Symptom                                             | Cause and fix                                                                                                                                                                                                          |
| --------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `make db-up` fails with "port is already allocated" | Another PostgreSQL is using 5432 or 5433. Stop it, for example with `brew services stop postgresql`, or change the ports in `docker-compose.yml` and `.env`.                                                           |
| `password authentication failed`                    | The passwords in `DATABASE_URL` and `POSTGRES_PASSWORD` differ. If the Docker volume was created with an old password, run `docker compose down -v`. This deletes local data.                                          |
| Google shows `redirect_uri_mismatch`                | The callback URI in Google Cloud doesn't exactly match `BACKEND_URL` + `/api/v1/auth/google/callback`.                                                                                                                 |
| Google shows "Access blocked" or "app not verified" | Add your account under **Test users** on the consent screen.                                                                                                                                                           |
| A Doc never shows up after syncing                  | It must be a native Google Doc that you own, inside a selected folder. Word files and PDFs are counted as skipped. Docs not in any folder need **My Drive (top level)** selected, or pick the Doc in the **Docs** tab. |
| The app asks you to reconnect Google                | Google access was revoked or expired, or `TOKEN_ENCRYPTION_KEY` changed without a rotation. Reconnect from Settings.                                                                                                   |
| "Sync paused because too many requests were sent"   | Google or OpenAI rate limit. Sync again in a few minutes; it continues where it stopped.                                                                                                                               |
| "The OpenAI account has no remaining credit"        | Add credit or raise the spending limit in your OpenAI account.                                                                                                                                                         |
| Ask says "Embedding provider is not configured"     | `OPENAI_API_KEY` is missing or still `change-me`. Set it and restart the backend.                                                                                                                                      |

## License

[MIT](LICENSE)
