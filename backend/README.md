# Backend

FastAPI backend for Private Knowledge Worker.

## Requirements

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)

## Run locally

```bash
uv sync
uv run fastapi dev
```

The API information endpoint is available at <http://127.0.0.1:8000/api/v1/> and the interactive API documentation at <http://127.0.0.1:8000/docs>.

## Quality checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

To apply formatting changes, run `uv run ruff format .`.

## Isolated test database

Set `TEST_DATABASE_URL` to a separate PostgreSQL database before running database
integration tests. The application database and test database URLs must differ.
Apply the schema to that database with:

```bash
export TEST_DATABASE_URL=postgresql+psycopg://pkw:change-me@127.0.0.1:5432/private_knowledge_worker_test
DATABASE_URL="$TEST_DATABASE_URL" uv run alembic upgrade head
```

## Evaluation questions

Retrieval evaluations use private question files in `evals/`. Git ignores every file
there except [`evals/sample.jsonl`](evals/sample.jsonl), which shows the format.

1. Copy the sample to a new file, for example `evals/my-docs.jsonl`. Write one
   question on each line, and aim for 20–50 questions across the categories.

   To start from drafts, run this from the repository root. It sends the synced Docs to
   the configured OpenAI chat model and keeps only drafts whose keywords occur exactly in
   their Doc. It never overwrites a file. Read each draft before you keep it: the model
   can write wrong answers or questions that a person would not ask.

   ```bash
   make generate-eval-questions OUTPUT=backend/evals/generated.jsonl COUNT=30
   ```

   Drafts use one Doc each, so write spanning and comparative questions yourself.
2. Give each question a stable `id` that has no private details, such as `q-temporal-3`.
   Keep the `id` when you edit the question.
3. For each expected source, copy the Google file ID from the Doc's URL
   (`docs.google.com/document/d/<file-id>/edit`). Add one or more `keywords` that the
   relevant passage contains.
4. Sync the Docs, then check the file from the repository root:

   ```bash
   make check-eval-dataset DATASET=backend/evals/my-docs.jsonl
   ```

   The command shows the number of questions in each category. It also reports sources that
   are not synced and keywords that are not in their document. It shows question ids and
   positions only, never the text of questions or documents. If it finds a problem, the
   exit code is 1.
