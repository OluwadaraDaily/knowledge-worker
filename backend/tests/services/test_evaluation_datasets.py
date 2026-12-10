import hashlib
import json
import traceback
from pathlib import Path

import pytest

from app.services.evaluation.datasets import (
    EvaluationDatasetError,
    load_evaluation_dataset,
)

SAMPLE = Path(__file__).parents[2] / "evals" / "sample.jsonl"


def _question(**overrides: object) -> dict[str, object]:
    return {
        "id": "founding-year",
        "question": "When was the company founded?",
        "reference_answer": "It was founded in 2015.",
        "category": "direct_fact",
        "sources": [{"google_file_id": "doc-1", "keywords": ["2015", "founded"]}],
        **overrides,
    }


def _write(tmp_path: Path, *lines: str) -> Path:
    path = tmp_path / "my-docs.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_loads_questions_with_trimmed_text_and_a_content_hash(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        json.dumps(_question(question="  When was the company founded?  ")),
        "",
        json.dumps(
            _question(
                id="founder-and-year",
                category="spanning",
                sources=[
                    {"google_file_id": "doc-1", "keywords": ["2015"]},
                    {"google_file_id": "doc-2", "keywords": ["Avery"]},
                ],
            )
        ),
    )

    dataset = load_evaluation_dataset(path)

    assert dataset.name == "my-docs"
    assert dataset.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert [question.id for question in dataset.questions] == ["founding-year", "founder-and-year"]
    assert dataset.questions[0].question == "When was the company founded?"
    assert [source.google_file_id for source in dataset.questions[1].sources] == [
        "doc-1",
        "doc-2",
    ]


def test_committed_sample_dataset_is_valid() -> None:
    assert load_evaluation_dataset(SAMPLE).questions


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("{not json", "line 2: invalid JSON"),
        (
            json.dumps({k: v for k, v in _question().items() if k != "id"}),
            "line 2: id: Field required",
        ),
        (json.dumps(_question(id="Founding Year")), "line 2: id: String should match"),
        (json.dumps(_question()), "line 2: id is already used on line 1"),
        (json.dumps(_question(category="direct-fact")), "line 2: category:"),
        (json.dumps(_question(reference_answer="  ")), "line 2: reference_answer:"),
        (json.dumps(_question(sources=[])), "line 2: sources:"),
        (
            json.dumps(_question(sources=[{"google_file_id": "doc-1", "keywords": [" "]}])),
            "line 2: sources.0.keywords.0:",
        ),
        (
            json.dumps(
                _question(
                    sources=[
                        {"google_file_id": "doc-1", "keywords": ["a"]},
                        {"google_file_id": "doc-1", "keywords": ["b"]},
                    ]
                )
            ),
            "each google_file_id may appear only once",
        ),
        (json.dumps(_question(keywords=["a"])), "line 2: keywords: Extra inputs"),
        ("[]", "line 2: line:"),
    ],
)
def test_rejects_an_invalid_line_with_its_number(tmp_path: Path, line: str, expected: str) -> None:
    path = _write(tmp_path, json.dumps(_question()), line)

    with pytest.raises(EvaluationDatasetError, match=expected):
        load_evaluation_dataset(path)


@pytest.mark.parametrize(
    "overrides",
    [
        {"question": "secret salary question", "category": "x"},
        {"question": "secret salary question " * 200},
    ],
)
def test_errors_and_tracebacks_do_not_echo_private_content(
    tmp_path: Path, overrides: dict[str, object]
) -> None:
    path = _write(tmp_path, json.dumps(_question(**overrides)))

    with pytest.raises(EvaluationDatasetError) as error:
        load_evaluation_dataset(path)

    assert "secret salary" not in "".join(traceback.format_exception(error.value))


def test_rejects_an_empty_missing_or_non_utf8_file(tmp_path: Path) -> None:
    with pytest.raises(EvaluationDatasetError, match="has no questions"):
        load_evaluation_dataset(_write(tmp_path, ""))
    with pytest.raises(EvaluationDatasetError, match="Cannot read"):
        load_evaluation_dataset(tmp_path / "missing.jsonl")
    binary = tmp_path / "binary.jsonl"
    binary.write_bytes(b"\xff\xfe")
    with pytest.raises(EvaluationDatasetError, match="not UTF-8"):
        load_evaluation_dataset(binary)


def test_sample_questions_match_the_sample_docs() -> None:
    # Each placeholder id names a file in docs/examples/sample-docs; keep the two in sync.
    sample_docs = Path(__file__).parents[3] / "docs" / "examples" / "sample-docs"
    files = {
        "COMPANY_HISTORY": "01-company-history.md",
        "REFUND_POLICY": "02-refund-policy.md",
        "Q3_PLANNING": "03-q3-2026-planning.md",
        "BARISTA_ONBOARDING": "04-barista-onboarding.md",
    }
    for question in load_evaluation_dataset(SAMPLE).questions:
        for source in question.sources:
            key = source.google_file_id.removeprefix("REPLACE_WITH_").removesuffix("_DOC_ID")
            text = (sample_docs / files[key]).read_text(encoding="utf-8")
            missing = [keyword for keyword in source.keywords if keyword not in text]
            assert not missing, f"{question.id}: {missing} not in {files[key]}"
