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

### Run an evaluation

```bash
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=hybrid
```

`STRATEGY` is `vector`, `keyword` or `hybrid`. `PLAN` selects a processing plan by name
(default: the active plan), and `TOP_K` sets how many chunks to retrieve (default 10).
A retrieved chunk is relevant when it is from an expected Doc and contains all of that
source's keywords. Vector and hybrid runs send each question to the embedding model.

Each run saves `backend/evals/runs/<UTC time>-<dataset>-<chunking>-<strategy>/`:

- `dataset.jsonl`: an exact copy of the questions. To repeat the run, pass this file as
  `DATASET` with the same `PLAN`, `STRATEGY` and `TOP_K`.
- `run.json`: the configuration, the start and finish times, the metrics, and for each question its id,
  the rank of the first relevant chunk, the retrieved Doc IDs and chunk numbers, and the error
  type if the question failed. It has no question or document text.

The command prints and saves these metrics. Every question counts, so a question that is not
found or that fails lowers each score:

- **Hit@K** (K = 1, 3, 5, 10, up to `TOP_K`): the share of questions with a relevant chunk at
  rank K or better.
- **MRR**: the mean of 1/rank, with 0 for a question that is not found or that fails.
- **Not found** and **Failed** list the question ids to look at, with the error type for each
  failure.

### Compare chunking baselines

Sync indexes only the active plan. To compare chunking, index the stored Docs under the fixed
`500/50` and `1000/100` plans, then run the same dataset against each plan. The fixed plans use
the active plan's embedding model, so only the chunking differs. Run the indexing again after
each sync: it reuses unchanged chunks and re-chunks changed Docs.

```bash
make index-baseline-plans
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=vector PLAN=heading-aware-800--text-embedding-3-small-1536
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=vector PLAN=fixed-500-50--text-embedding-3-small-1536
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=vector PLAN=fixed-1000-100--text-embedding-3-small-1536
```

Fixed sizes count whitespace-separated words, not model tokens.
