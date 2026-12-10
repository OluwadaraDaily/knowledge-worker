# Example evaluation report

A real report from the author's own Docs, produced by `make eval-report`. It holds scores, plan names and run dates only: no questions, Doc ids or Doc text. That is why reports are safe to share.

What it shows: on 28 questions, plain vector search with `heading-aware-800` or `fixed-1000-100` chunks ranked best by MRR (about 0.88). Hybrid search did not beat vector search on this set. Keyword search alone was clearly weaker (0.72).

Question set version `02b6b182b773`, newest run of each setup, best MRR first.

| setup                                                             | chunking          | embedding                   | strategy | top_k | questions | hit_1  | hit_3  | hit_5  | hit_10 | mrr    | not_found | failed | run_date   |
| ----------------------------------------------------------------- | ----------------- | --------------------------- | -------- | ----- | --------- | ------ | ------ | ------ | ------ | ------ | --------- | ------ | ---------- |
| fixed-1000-100 · text-embedding-3-small 1536 · vector · top 10    | fixed-1000-100    | text-embedding-3-small 1536 | vector   | 10    | 28        | 0.8571 | 0.8929 | 0.8929 | 0.9643 | 0.8841 | 1         | 0      | 2026-12-03 |
| heading-aware-800 · text-embedding-3-small 1536 · vector · top 10 | heading-aware-800 | text-embedding-3-small 1536 | vector   | 10    | 28        | 0.8571 | 0.8929 | 0.8929 | 0.9286 | 0.8795 | 2         | 0      | 2026-12-03 |
| fixed-1000-100 · text-embedding-3-small 1536 · hybrid · top 10    | fixed-1000-100    | text-embedding-3-small 1536 | hybrid   | 10    | 28        | 0.8214 | 0.8571 | 0.8929 | 0.9286 | 0.8515 | 2         | 0      | 2026-12-04 |
| fixed-500-50 · text-embedding-3-small 1536 · vector · top 10      | fixed-500-50      | text-embedding-3-small 1536 | vector   | 10    | 28        | 0.8214 | 0.8929 | 0.8929 | 0.8929 | 0.8512 | 3         | 0      | 2026-12-03 |
| heading-aware-800 · text-embedding-3-small 1536 · hybrid · top 10 | heading-aware-800 | text-embedding-3-small 1536 | hybrid   | 10    | 28        | 0.8214 | 0.8571 | 0.8929 | 0.8929 | 0.8482 | 3         | 0      | 2026-12-04 |
| fixed-1000-250 · text-embedding-3-large 3072 · hybrid · top 10    | fixed-1000-250    | text-embedding-3-large 3072 | hybrid   | 10    | 28        | 0.7857 | 0.8929 | 0.9286 | 0.9643 | 0.8464 | 1         | 0      | 2026-12-04 |
| heading-aware-800 · none · keyword · top 10                       | heading-aware-800 | none                        | keyword  | 10    | 28        | 0.6071 | 0.8571 | 0.8571 | 0.8929 | 0.7247 | 3         | 0      | 2026-12-04 |
