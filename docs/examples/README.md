# Examples

Made-up content for trying the app and the evaluations without using real documents. Everything here is fictional.

| File                                                                   | What it is                                                                                                                  |
| ---------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| [`sample-docs/`](sample-docs)                                          | Four short Docs for a fictional coffee roaster: a company history, a refund policy, planning notes and an onboarding guide. |
| [`../../backend/evals/sample.jsonl`](../../backend/evals/sample.jsonl) | Nine evaluation questions about those Docs, one per line, covering every question category.                                 |
| [`eval-report.md`](eval-report.md)                                     | A real evaluation report, to show what `make eval-report` produces.                                                         |

## Try the app with the sample Docs

`make seed-demo` stores and indexes these files for a separate demo user, with no Google account needed. It needs `OPENAI_API_KEY`, and re-running it embeds only files whose text changed. To see them as your own Drive Docs instead:

1. In Google Drive, create a folder, for example "Larkspur sample".
2. For each file in `sample-docs/`, create a Google Doc in that folder and paste the text in. Lines starting with `#` and `##` are headings. Apply **Heading 1** and **Heading 2** in Docs, so heading-aware chunking sees the structure.
3. In the app, select the folder and sync.
4. Ask, for example:
   - "What is the house espresso recipe?"
   - "Who owns the decision to pause the decaf range?"
   - "What is the capital of France?" This last one should get "not enough information".

## Run the sample evaluation

1. Copy the questions: `cp backend/evals/sample.jsonl backend/evals/larkspur.jsonl`. The copy is gitignored.
2. Replace each `REPLACE_WITH_…_DOC_ID` with the Doc's id, the part of its URL after `/document/d/`.
3. Check the file, then run it:

   ```bash
   make check-eval-dataset DATASET=backend/evals/larkspur.jsonl
   make run-evaluation DATASET=backend/evals/larkspur.jsonl STRATEGY=hybrid
   ```

A test keeps `sample.jsonl` and `sample-docs/` in sync: every keyword must appear in its Doc.
