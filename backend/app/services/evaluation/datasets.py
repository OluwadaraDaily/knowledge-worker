"""Load evaluation questions from a local JSONL file, one question per line."""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MAX_QUESTION_LENGTH = 4000  # matches the chat API's limit

Text = Annotated[str, Field(min_length=1)]
Category = Literal[
    "direct_fact",
    "temporal",
    "spanning",
    "comparative",
    "numerical",
    "relationship",
    "holistic",
]


class EvaluationDatasetError(ValueError):
    pass


class ExpectedSource(BaseModel):
    """A Google Doc that should be retrieved, and words its relevant chunk should contain."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    google_file_id: Text
    keywords: tuple[Text, ...] = Field(min_length=1)


class EvaluationQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    # Stays the same when a question is edited, so results can be compared across runs.
    id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=100)
    question: str = Field(min_length=1, max_length=MAX_QUESTION_LENGTH)
    reference_answer: Text
    category: Category
    sources: tuple[ExpectedSource, ...] = Field(min_length=1)

    @field_validator("sources")
    @classmethod
    def _unique_sources(cls, sources: tuple[ExpectedSource, ...]) -> tuple[ExpectedSource, ...]:
        if len({source.google_file_id for source in sources}) != len(sources):
            raise ValueError("each google_file_id may appear only once")
        return sources


@dataclass(frozen=True, slots=True)
class EvaluationDataset:
    name: str
    # Identifies the exact question set a run used; any edit to the file changes it.
    sha256: str
    questions: tuple[EvaluationQuestion, ...]


def load_evaluation_dataset(path: Path) -> EvaluationDataset:
    try:
        content = path.read_bytes()
        lines = content.decode("utf-8").splitlines()
    except OSError as error:
        raise EvaluationDatasetError(f"Cannot read {path}: {error.strerror}") from error
    except UnicodeDecodeError as error:
        raise EvaluationDatasetError(f"{path.name} is not UTF-8 text") from error

    questions = []
    lines_by_id: dict[str, int] = {}
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            question = EvaluationQuestion.model_validate(json.loads(line))
        except json.JSONDecodeError as error:
            raise EvaluationDatasetError(f"{path.name} line {number}: invalid JSON") from error
        except ValidationError as error:
            # Field locations and messages only: the inputs are private document content.
            problems = "; ".join(
                f"{'.'.join(str(part) for part in issue['loc']) or 'line'}: {issue['msg']}"
                for issue in error.errors()
            )
            # from None: a chained ValidationError would print the private input in tracebacks.
            raise EvaluationDatasetError(f"{path.name} line {number}: {problems}") from None
        if question.id in lines_by_id:
            raise EvaluationDatasetError(
                f"{path.name} line {number}: id is already used on line {lines_by_id[question.id]}"
            )
        lines_by_id[question.id] = number
        questions.append(question)
    if not questions:
        raise EvaluationDatasetError(f"{path.name} has no questions")
    return EvaluationDataset(
        name=path.stem, sha256=hashlib.sha256(content).hexdigest(), questions=tuple(questions)
    )


def find_dataset_problems(
    dataset: EvaluationDataset, contents_by_file_id: Mapping[str, str]
) -> list[str]:
    """Report expected sources that are not synced, and keywords missing from their text.

    Messages name question ids and positions only, never question or document text.
    """
    problems = []
    for question in dataset.questions:
        for source_number, source in enumerate(question.sources, start=1):
            content = contents_by_file_id.get(source.google_file_id)
            if content is None:
                problems.append(f"{question.id}: source {source_number} is not a synced document")
                continue
            # shortcut: checks the whole document, not one chunk; the runner checks chunks.
            text = content.casefold()
            for keyword_number, keyword in enumerate(source.keywords, start=1):
                if keyword.casefold() not in text:
                    problems.append(
                        f"{question.id}: source {source_number}: "
                        f"keyword {keyword_number} is not in the document"
                    )
    return problems
