# Retrieval evaluations

The evaluations measure how often search finds the right Doc for questions about your own documents. Use them to compare chunking setups and search strategies before changing the defaults. They score retrieval only, not the wording of answers.

Question sets, runs and reports are gitignored, because questions are written from private Docs. Only [`backend/evals/sample.jsonl`](../backend/evals/sample.jsonl) is committed, as a format example. It goes with the made-up Docs in [`docs/examples`](examples/README.md).

## 1. Create a question set

A question set is a JSONL file in `backend/evals/`, with one question per line:

```text
{"id": "founding", "question": "When was Larkspur Coffee Roasters founded, and by whom?", "reference_answer": "It was founded in 2015 by Amara Osei and Tom Reyes.", "category": "direct_fact", "sources": [{"google_file_id": "<Drive file id>", "keywords": ["founded in 2015", "Amara Osei"]}]}
```

A result counts as relevant when it comes from a listed Doc and one chunk contains all of that Doc's keywords. Keep `id` stable: runs refer to it.

Draft questions from your synced Docs, then review them by hand:

```bash
make generate-eval-questions OUTPUT=backend/evals/my-docs.jsonl COUNT=30
```

- This sends the longest Docs to `CHAT_MODEL`. It drops questions that only make sense with the Doc open ("the author…"), and questions whose keywords aren't copied exactly from the text.
- 20–50 questions is a useful size. Delete weak ones, fix wording, and add questions that span several Docs by hand.

Then check the file against your synced Docs:

```bash
make check-eval-dataset DATASET=backend/evals/my-docs.jsonl
```

This reports malformed lines, duplicate ids, sources that aren't synced Docs, and keywords that don't appear in their Doc.

## 2. Index the setups to compare

A processing plan is a chunking method plus an embedding model. Sync indexes the active plan only. To compare others, index your stored Docs under them:

- **Evals page → "Try another chunking setup or embedding model":** choose the chunking method, size and embedding model. **Check cost** shows how many Docs would be embedded and the estimated cost, without calling OpenAI. **Index N documents** does the work.
- Or, for the two fixed-size baselines (500/50 and 1000/100):

  ```bash
  make index-baseline-plans
  ```

## 3. Run

On the Evals page, under **New run**, choose a question set, a plan and a strategy, then start it. Only one evaluation or indexing job runs at a time.

From the command line:

```bash
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=hybrid            # active plan, top 10
make run-evaluation DATASET=backend/evals/my-docs.jsonl STRATEGY=vector PLAN=fixed-500-50--text-embedding-3-small-1536 TOP_K=5
```

Plan names are `<chunking>--<embedding model>-<dimensions>`, as listed on the Evals page.

`STRATEGY` is one of:

- `vector`: embeddings only
- `keyword`: full-text search only
- `hybrid`: both, fused with Reciprocal Rank Fusion
- `hybrid_rerank`: hybrid over each method's top 30, re-ordered by the `RERANKER_MODEL` cross-encoder whatever `RERANKER` says. A question where the reranker fails is recorded as failed (`RerankerFallbackError`), not scored as plain hybrid.

Each run saves a folder `backend/evals/runs/<time>-<dataset>-<strategy>/` with a copy of the question set (`dataset.jsonl`) and the results (`run.json`).

## 4. Compare

- **Hit@K:** the share of questions with a relevant result in the top K. K is 1, 3, 5 and 10, up to the run's top K.
- **MRR:** the average of 1 / (rank of the first relevant result).
- **Time (median) and Time (p95):** how long each search took, from embedding the question to the last result, reranking included. Failed questions are left out. p95 is the time 95% of searches finished within. Runs saved before this was recorded show "–".

Questions not found, and questions that failed, score 0. Their ids are listed so you can inspect them.

On the Evals page, select runs under **Runs to compare** to see them side by side, per question. For a shareable summary:

```bash
make eval-report DATASET=my-docs
```

This writes `backend/evals/reports/my-docs.csv` and `.md`. Each has one row per plan and strategy, using the newest run for the newest version of the question set, best MRR first. They contain scores and counts only: no questions and no ids.

A question set's version is the SHA-256 of its file. Editing the file starts a new version, so older runs aren't mixed into the report.
