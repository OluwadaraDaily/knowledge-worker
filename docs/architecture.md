# Architecture

How the pieces fit together, what is stored, and what happens during a sync and a question. For setup, see the [README](../README.md).

## Components

```mermaid
flowchart LR
    UI["React frontend<br/>(Vite, :5173)"] -->|"/api/v1, cookie"| API["FastAPI backend<br/>(:8000)"]
    API -->|"read-only OAuth"| G["Google Drive + Docs APIs"]
    API -->|"embeddings, chat"| O["OpenAI API"]
    API --> DB[("PostgreSQL 16<br/>+ pgvector")]
```

- **Frontend** ([`frontend/src`](../frontend/src)): a set of pages.
  - Setup: connect, choose folders, first sync.
  - Ask.
  - Sources: sync status and failures.
  - Evals.
  - Settings: reconnect, disconnect, delete all data.

  It talks to the backend through `fetch` with credentials and holds no secrets.

- **Backend** ([`backend/app`](../backend/app)): it's split into layers that only call downward.

  | Layer           | Contains                                                                                                     |
  | --------------- | ------------------------------------------------------------------------------------------------------------ |
  | `api/`          | Routes, request and response models, dependencies, error translation                                         |
  | `services/`     | Domain logic, one package per domain (see [services/README.md](../backend/app/services/README.md))           |
  | `integrations/` | HTTP clients for Google and OpenAI: timeouts, bounded retries, `Retry-After`                                 |
  | `db/`           | SQLAlchemy models and sessions. Schema changes go through Alembic in [`backend/alembic`](../backend/alembic) |
  | `cli/`          | Operator commands behind the `make` targets                                                                  |

- **Database:** one PostgreSQL database holds everything: accounts, Doc text, chunks and their embeddings. Vector search uses pgvector cosine distance (`<=>`). Keyword search uses a generated English `tsvector` column on each chunk.

## Data model

```mermaid
erDiagram
    users ||--o{ google_connections : has
    users ||--o{ indexed_folders : selects
    users ||--o{ picked_documents : picks
    users ||--o{ documents : owns
    users ||--o{ sync_runs : runs
    google_connections ||--o| sync_states : "change bookmark"
    sync_runs ||--o{ sync_run_failures : records
    documents ||--o| document_contents : "canonical text"
    documents ||--o{ document_chunk_sets : "one per plan + content version"
    processing_plans ||--o{ document_chunk_sets : produces
    chunking_methods ||--o{ processing_plans : ""
    embedding_methods ||--o{ processing_plans : ""
    document_chunk_sets ||--o{ chunks : contains
```

| Table                            | Holds                                                                                                                                     |
| -------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| `users`, `google_connections`    | The account, and its Google refresh token encrypted with Fernet (`TOKEN_ENCRYPTION_KEY`).                                                 |
| `oauth_states`                   | Hashed, short-lived OAuth `state` values. Each can be used once.                                                                          |
| `indexed_folders`                | The Drive folders the user selected.                                                                                                      |
| `picked_documents`               | Single Docs the user picked, indexed whether or not their folder is selected.                                                             |
| `documents`                      | Drive metadata per Doc: id, title, parents, modified time, link, content hash.                                                            |
| `document_contents`              | The Doc's text, normalized from the Docs API structure into Markdown-like canonical text.                                                 |
| `processing_plans`               | A chunking method plus an embedding method. Exactly one plan is active. The default is `heading-aware-800` with `text-embedding-3-small`. |
| `document_chunk_sets`, `chunks`  | A Doc's chunks under one plan and one content version, with each chunk's embedding and `tsvector`.                                        |
| `sync_states`                    | The Drive change-feed bookmark (`change_page_token`) used by incremental syncs.                                                           |
| `sync_runs`, `sync_run_failures` | Progress and outcome of each sync. Failures store a safe reason code and no error text.                                                   |

Everything a user owns cascades from `users`. "Delete all data" revokes the Google token and deletes the user row, and that removes the rest.

Several processing plans can index the same Docs side by side. Each plan has its own chunk sets, which is how evaluations compare chunking setups without disturbing the active one.

## Sync

The API queues a sync as a pending `sync_runs` row, and the sync worker (`make dev-worker`, `app/cli/sync_worker.py`) claims it with `FOR UPDATE SKIP LOCKED` and runs it. Only one sync can run per user at a time. While it runs, the worker renews a 2-minute lease every 30 seconds. If the worker dies, the lease lapses and the run is claimed again; if the sync hits an error the worker can't record, it retries after 30s, then 60s. A run fails after 3 attempts. When idle, the worker also queues an incremental sync every `SYNC_INTERVAL_MINUTES` (default 10, 0 = off) for each account that has been fully synced once. After a failed run it waits for a manual sync, so an account whose Google access expired doesn't fail every interval. Re-running is safe: unchanged Docs are skipped by hash, and the change bookmark only moves when a sync completes. `tests/db/test_worker_crash.py` proves it: it SIGKILLs a real worker process mid-sync, starts another, and checks the run completes on the second attempt with every Doc indexed once and none the first worker finished embedded again.

```mermaid
flowchart TD
    S["Sync now"] --> B{"Change bookmark saved?"}
    B -- no --> F["Full sync: list owned files in the<br/>selected folders and their subfolders"]
    B -- yes --> I["Incremental sync: read the Drive change feed<br/>since the bookmark"]
    I -- "feed error or expired bookmark" --> F
    F --> R["Remove Docs no longer in scope<br/>(only after a complete listing)"]
    I --> R2["Remove Docs binned, deleted, unowned<br/>or moved out of the folders"]
    R --> P
    R2 --> P["For each Doc: fetch → normalize → hash"]
    P -- "same hash, already indexed" --> U["Unchanged: metadata only"]
    P -- "new or changed" --> C["Chunk with the active plan → embed → store"]
    C --> E{"All succeeded?"}
    U --> E
    E -- yes --> K["Save the new bookmark"]
    E -- "no / rate limited" --> N["Keep the old bookmark so<br/>the next sync retries"]
```

- **Scope:** native Google Docs you own, anywhere under a selected folder, shared or not. Selecting My Drive itself adds only the Docs directly in it, never everything below it. Other file types are counted and reported as skipped; the count comes from the same listing on a full sync and is carried over by incremental syncs.
- **Changing folders or picked Docs** clears the bookmark, so the next sync is a full one. A full sync adds picked Docs the folder listing missed (fetched by id), and removes unpicked ones; if a pick can't be read, nothing is removed.
- **Speed:** the folder list is kept in memory for 10 minutes for the folder tree, saving folders and incremental syncs; full syncs, the Refresh button, folder changes in the feed and Docs in unknown folders always list Drive again. An empty change feed finishes without listing Drive. Otherwise up to `SYNC_CONCURRENCY` Docs (default 4) are downloaded, chunked and embedded at once in worker threads, while saving stays on one thread in Drive order.
- **Failures** are recorded per Doc, with stage `ingestion` or `indexing` and a reason code, and shown in Sources. A rate limit or an out-of-credit error stops the run early with a plain message.
- **Credentials:** an expired or revoked token asks the user to reconnect. A Google outage doesn't.

## Answering a question

```mermaid
sequenceDiagram
    participant UI as Frontend
    participant API as /api/v1/chat
    participant DB as PostgreSQL
    participant AI as OpenAI
    UI->>API: question + processing plan
    API->>API: route the query (recency question → metadata search, else hybrid)
    API->>AI: embed the question with the plan's embedding model
    API->>DB: vector top 10 + keyword top 10
    API->>API: fuse with Reciprocal Rank Fusion (k = 60)
    opt RERANKER=cross-encoder
        API->>API: fuse top 30 of each instead, score every pair with a local cross-encoder, keep the best
        Note over API: reranker error, wrong output or over 2 s → keep the RRF order
    end
    API->>AI: question + retrieved chunks as numbered sources (CHAT_MODEL)
    AI-->>API: JSON: check, answer, citations [source ids]
    API->>API: validate that every citation points at a supplied source
    API-->>UI: answer + citations + source links, or "not enough information"
```

- The model is told to answer only from what a source's content states. A Doc's title is never evidence.
- A reply that is malformed or uncited becomes "not enough information" rather than an unsupported answer.
- An empty retrieval result skips the model call entirely.
- Provider failures (bad key, no credit, outage) surface as errors, not as "not found".

## Evaluations

The evaluations compare retrieval quality across processing plans and search strategies.

- A question set is a JSONL file in `backend/evals/`. Each question lists its expected source Doc and keywords. A result counts as relevant when it comes from that Doc and one chunk contains all the keywords.
- A run saves a folder in `backend/evals/runs/` with a copy of the question set and a `run.json` of scores (Hit@1/3/5/10, MRR and per-question ranks). Everything under `backend/evals/` is gitignored except `sample.jsonl`, because questions come from private Docs.
- The Evals page and `make run-evaluation` share one runner.
- `make eval-report` writes a sanitized CSV and Markdown comparison.

## Security and privacy boundaries

- **Google access:** the only scopes are `drive.readonly` and `documents.readonly`. The backend never writes to Drive.
- **Login:** an `HttpOnly`, `SameSite=Lax` cookie holds the connection id. It's an accepted risk for a single-user app on localhost.
- **Binding:** the backend binds to `127.0.0.1` in development, and CORS allows only the configured frontend origins.
- **Logs:** they record ids, counts and timings, never tokens, Doc titles or Doc text. A pre-push hook scans for secrets and leftover debug prints.
- **OpenAI:** the app sends it only the question and the retrieved chunks.
