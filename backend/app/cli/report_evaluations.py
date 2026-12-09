"""Export the saved evaluation runs of one question set as a shareable CSV or Markdown file."""

import argparse
import sys
from pathlib import Path
from typing import TextIO

from app.core.config import get_settings
from app.services.evaluation.report import build_report
from app.services.evaluation.run_store import list_runs


def main(
    argv: list[str] | None = None,
    evals_dir: Path | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli.report_evaluations")
    parser.add_argument("dataset", help="question set name, e.g. my-docs")
    parser.add_argument(
        "--output",
        type=Path,
        help="write here instead of printing; a .md file gets a Markdown table",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exit_:
        return int(exit_.code or 0)

    runs = list_runs(evals_dir or get_settings().evals_dir)
    markdown = args.output is not None and args.output.suffix == ".md"
    report = build_report(args.dataset, runs, markdown)
    if report is None:
        stderr.write(f"No saved runs for {args.dataset}. Run an evaluation first.\n")
        return 1
    if args.output is None:
        stdout.write(report)
        return 0
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report)
    except OSError as error:
        stderr.write(f"Could not write the report: {error.strerror}\n")
        return 1
    stdout.write(f"Saved {args.output}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
