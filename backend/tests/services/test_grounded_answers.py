import json
from uuid import UUID

import pytest

from app.services.generation import GroundedAnswerService, GroundedContext, LLMMessage


class Provider:
    model = "test-model"

    def __init__(self, response: str | None = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.messages: tuple[LLMMessage, ...] | None = None

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        self.messages = messages
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def context(source_number: int = 1) -> GroundedContext:
    return GroundedContext(
        source_id=UUID(int=source_number),
        document_id=UUID(int=source_number + 10),
        document_title="Research",
        section="Findings",
        content="The study found a measurable improvement.",
        web_url="https://docs.google.com/document/d/research",
    )


def test_grounded_answer_maps_citations_to_structured_sources() -> None:
    source = context()
    provider = Provider(
        json.dumps(
            {
                "answer": "The study found an improvement.",
                "citations": [
                    {
                        "claim": "The study found an improvement.",
                        "source_ids": [str(source.source_id)],
                    }
                ],
            }
        )
    )

    result = GroundedAnswerService(provider).answer("What did the study find?", (source,))

    assert result.status == "answered"
    assert result.answer == "The study found an improvement."
    assert result.citations[0].source_ids == (source.source_id,)
    assert result.sources[0].document_id == source.document_id
    assert result.sources[0].document_title == source.document_title
    assert result.sources[0].section == source.section
    assert result.citations[0].sources[0].web_url == source.web_url
    assert provider.messages is not None
    assert "Research" in provider.messages[1].content
    assert source.content in provider.messages[1].content


@pytest.mark.parametrize(
    "response",
    [
        "not json",
        json.dumps({"answer": "An uncited answer", "citations": []}),
        json.dumps(
            {
                "answer": "Unsupported answer",
                "citations": [{"claim": "Unsupported", "source_ids": [str(UUID(int=99))]}],
            }
        ),
    ],
)
def test_invalid_or_uncited_provider_output_becomes_insufficient_evidence(response: str) -> None:
    result = GroundedAnswerService(Provider(response)).answer("Question", (context(),))

    assert result.status == "insufficient_evidence"
    assert result.citations == ()
    assert result.sources == ()


def test_provider_failure_becomes_insufficient_evidence() -> None:
    result = GroundedAnswerService(Provider(error=TimeoutError())).answer("Question", (context(),))

    assert result.status == "insufficient_evidence"
    assert result.citations == ()


def test_missing_or_blank_evidence_does_not_call_provider() -> None:
    provider = Provider(json.dumps({"answer": "no", "citations": []}))
    blank = context()
    blank = GroundedContext(
        source_id=blank.source_id,
        document_id=blank.document_id,
        document_title=blank.document_title,
        section=blank.section,
        content="   ",
        web_url=blank.web_url,
    )

    result = GroundedAnswerService(provider).answer("Question", (blank,))

    assert result.status == "insufficient_evidence"
    assert provider.messages is None


def test_empty_question_is_rejected() -> None:
    with pytest.raises(ValueError, match="question must not be empty"):
        GroundedAnswerService(Provider("{}")).answer("  ", (context(),))
