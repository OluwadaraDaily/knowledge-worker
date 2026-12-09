import csv
import io
import json
from pathlib import Path

from app.cli import report_evaluations
from app.services.evaluation.report import build_report
from app.services.evaluation.run_store import RunRecord

PRIVATE_QUESTION_ID = "q-salary-review"
PRIVATE_FILE_ID = "1aPrivateDriveFileId"


def _run(
    *,
    dataset: str = "my-docs",
    sha: str = "a" * 64,
    plan: str = "heading-aware-800",
    model: str = "text-embedding-3-small",
    strategy: str = "vector",
    started: str = "2026-12-04T10:00:00Z",
    mrr: float = 0.8,
    failed: dict[str, str] | None = None,
) -> RunRecord:
    return RunRecord.model_validate(
        {
            "dataset": {"name": dataset, "sha256": sha},
            "processing_plan": {
                "id": f"{plan}-{model}",
                "name": f"{plan}--{model}-1536",
                "chunking_name": plan,
                "chunking_method": "heading_aware",
                "chunk_size": 800,
                "chunk_overlap": None,
                "embedding_model": model,
                "embedding_dimensions": 1536,
            },
            "strategy": strategy,
            "top_k": 10,
            "started_at": started,
            "finished_at": started,
            "metrics": {
                "questions": 28,
                "hit_at": {"1": mrr, "3": mrr, "5": mrr, "10": mrr},
                "mrr": mrr,
                "not_found": [PRIVATE_QUESTION_ID],
                "failed": failed or {},
            },
            "results": [
                {"id": PRIVATE_QUESTION_ID, "rank": None, "retrieved": [[PRIVATE_FILE_ID, 3]]}
            ],
        }
    )


def test_report_lists_the_newest_run_of_each_setup_without_private_details() -> None:
    runs = [
        ("r1", _run(mrr=0.5, started="2026-12-01T10:00:00Z")),  # replaced by r2
        ("r2", _run(mrr=0.88)),
        ("r3", _run(plan="fixed-1000-100", strategy="hybrid", mrr=0.85)),
        ("r4", _run(strategy="keyword", mrr=0.72, failed={PRIVATE_QUESTION_ID: "ValueError"})),
        ("r5", _run(sha="b" * 64, started="2026-11-01T10:00:00Z", mrr=0.99)),  # older questions
        ("r6", _run(dataset="other", mrr=0.99)),
    ]

    report = build_report("my-docs", runs)

    assert report is not None
    rows = list(csv.DictReader(io.StringIO(report)))
    assert [(row["chunking"], row["strategy"], row["mrr"]) for row in rows] == [
        ("heading-aware-800", "vector", "0.88"),
        ("fixed-1000-100", "hybrid", "0.85"),
        ("heading-aware-800", "keyword", "0.72"),
    ]
    assert rows[2]["embedding"] == "none"
    assert (rows[2]["not_found"], rows[2]["failed"]) == ("1", "1")
    assert len({row["setup"] for row in rows}) == len(rows)
    # Only names, settings and scores: never question ids or Drive file ids.
    assert PRIVATE_QUESTION_ID not in report
    assert PRIVATE_FILE_ID not in report


def test_report_needs_runs_of_that_question_set() -> None:
    assert build_report("my-docs", [("r1", _run(dataset="other"))]) is None


def _save(evals_dir: Path, run_id: str, record: RunRecord) -> None:
    run_dir = evals_dir / "runs" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "run.json").write_text(record.model_dump_json())


def test_command_writes_the_report_to_a_file(tmp_path: Path) -> None:
    _save(tmp_path, "20261204T100000Z-my-docs-heading-aware-800-vector", _run())
    output = tmp_path / "reports" / "my-docs.csv"
    stdout, stderr = io.StringIO(), io.StringIO()

    exit_code = report_evaluations.main(
        ["my-docs", "--output", str(output)], tmp_path, stdout, stderr
    )

    assert (exit_code, stderr.getvalue()) == (0, "")
    assert output.read_text().startswith("setup,chunking,embedding,strategy")


def test_command_reports_missing_runs_and_unwritable_output(tmp_path: Path) -> None:
    stderr = io.StringIO()
    assert report_evaluations.main(["my-docs"], tmp_path, io.StringIO(), stderr) == 1
    assert "No saved runs for my-docs" in stderr.getvalue()

    _save(tmp_path, "20261204T100000Z-my-docs-heading-aware-800-vector", _run())
    (tmp_path / "taken").write_text(json.dumps({}))  # a file where a folder is needed
    stderr = io.StringIO()
    exit_code = report_evaluations.main(
        ["my-docs", "--output", str(tmp_path / "taken" / "report.csv")],
        tmp_path,
        io.StringIO(),
        stderr,
    )
    assert exit_code == 1
    assert stderr.getvalue().startswith("Could not write the report:")


def test_markdown_report_has_the_same_rows_as_a_table(tmp_path: Path) -> None:
    _save(tmp_path, "20261204T100000Z-my-docs-heading-aware-800-vector", _run(mrr=0.88))
    _save(tmp_path, "20261204T110000Z-my-docs-fixed-1000-100-hybrid", _run(plan="a|b", mrr=0.5))
    output = tmp_path / "my-docs.md"

    assert report_evaluations.main(["my-docs", "--output", str(output)], tmp_path) == 0

    lines = output.read_text().splitlines()
    assert lines[0] == "# Evaluation report: my-docs"
    table = [line for line in lines if line.startswith("|")]
    assert table[0].startswith("| setup | chunking |")
    assert len(table) == 4  # header, separator, two setups
    assert "| heading-aware-800 |" in table[2]
    assert "a\\|b" in table[3]  # a pipe in a name cannot break the columns
    assert PRIVATE_QUESTION_ID not in output.read_text()
