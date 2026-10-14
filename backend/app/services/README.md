# Service groups

Services are grouped by the application domain they own:

| Package | Responsibility |
| --- | --- |
| `auth/` | OAuth state/exchange and Google credential storage/refresh. |
| `google_drive/` | Authenticated Drive/Docs access, discovery, and folder selection/hierarchy. |
| `ingestion/` | Normalize fetched Google Docs, classify them, and persist canonical content. |
| `document_processing/` | Define processing plans, chunk canonical text, create embeddings, and persist document chunk sets. |
| `retrieval/` | Vector/keyword/hybrid/metadata search, shared result normalization, and query routing. |
| `generation/` | Provider-neutral grounded prompts, citation validation, structured sources, and insufficient-evidence handling. |

The main data flow is:

```text
auth + google_drive -> ingestion -> document_processing -> retrieval -> generation
```

Keep cross-package imports pointed toward the owning domain rather than adding
new modules to this package root.
