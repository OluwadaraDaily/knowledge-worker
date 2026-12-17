"""Export a shareable CSV or Markdown table of the newest saved run of each setup."""

import csv
import io
from collections.abc import Sequence

from app.services.evaluation.run_store import RunRecord

COLUMNS = (
    "setup",
    "chunking",
    "embedding",
    "strategy",
    "top_k",
    "questions",
    "hit_1",
    "hit_3",
    "hit_5",
    "hit_10",
    "mrr",
    "not_found",
    "failed",
    "p50_ms",
    "p95_ms",
    "run_date",
)


def build_report(
    dataset_name: str, runs: Sequence[tuple[str, RunRecord]], markdown: bool = False
) -> str | None:
    """Rows for the newest version of the question set, best MRR first; None without runs.

    Only plan names, settings, scores and counts are written; question text, keywords,
    question ids and Doc ids stay out so the file can be shared.
    """
    records = [record for _, record in runs if record.dataset.name == dataset_name]
    if not records:
        return None
    # Scores from different versions of the questions are not comparable; use the newest.
    version = max(records, key=lambda record: record.started_at).dataset.sha256
    latest: dict[tuple[str, str, int], RunRecord] = {}
    for record in sorted(records, key=lambda record: record.started_at, reverse=True):
        if record.dataset.sha256 == version:
            latest.setdefault((record.processing_plan.id, record.strategy, record.top_k), record)

    rows: list[list[object]] = []
    for record in sorted(latest.values(), key=lambda record: record.metrics.mrr, reverse=True):
        plan, metrics = record.processing_plan, record.metrics
        chunking = plan.chunking_name or plan.name.split("--")[0]
        # Keyword search ranks by words alone, so the plan's embeddings play no part.
        embedding = (
            "none"
            if record.strategy == "keyword"
            else f"{plan.embedding_model} {plan.embedding_dimensions}"
        )
        hits = [metrics.hit_at.get(k) for k in ("1", "3", "5", "10")]
        rows.append(
            [
                f"{chunking} · {embedding} · {record.strategy} · top {record.top_k}",
                chunking,
                embedding,
                record.strategy,
                record.top_k,
                metrics.questions,
                *("" if hit is None else round(hit, 4) for hit in hits),
                round(metrics.mrr, 4),
                len(metrics.not_found),
                len(metrics.failed),
                "" if metrics.latency_p50_ms is None else metrics.latency_p50_ms,
                "" if metrics.latency_p95_ms is None else metrics.latency_p95_ms,
                record.started_at.date().isoformat(),
            ]
        )
    if markdown:
        return _markdown(dataset_name, version, rows)
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(COLUMNS)
    writer.writerows(rows)
    return output.getvalue()


def _markdown(dataset_name: str, version: str, rows: list[list[object]]) -> str:
    def line(cells: Sequence[object]) -> str:
        return "| " + " | ".join(str(cell).replace("|", "\\|") for cell in cells) + " |"

    return "\n".join(
        [
            f"# Evaluation report: {dataset_name}",
            "",
            f"Question set version `{version[:12]}`, newest run of each setup, best MRR first.",
            "",
            line(COLUMNS),
            line(["---"] * len(COLUMNS)),
            *(line(row) for row in rows),
            "",
        ]
    )
