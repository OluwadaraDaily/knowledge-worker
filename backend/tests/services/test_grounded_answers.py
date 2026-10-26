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


def test_grounded_answer_maps_multiple_citations_and_deduplicates_sources() -> None:
    first = context(1)
    second = context(2)
    provider = Provider(
        json.dumps(
            {
                "answer": "The study found improvements in both measures.",
                "citations": [
                    {
                        "claim": "The first measure improved.",
                        "source_ids": [str(first.source_id)],
                    },
                    {
                        "claim": "The second measure improved.",
                        "source_ids": [str(second.source_id), str(first.source_id)],
                    },
                ],
            }
        )
    )

    result = GroundedAnswerService(provider).answer("What improved?", (first, second))

    assert result.status == "answered"
    assert [citation.source_ids for citation in result.citations] == [
        (first.source_id,),
        (second.source_id, first.source_id),
    ]
    assert [source.source_id for source in result.sources] == [
        first.source_id,
        second.source_id,
    ]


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
        json.dumps(
            {
                "answer": "Duplicated citation",
                "citations": [
                    {"claim": "Unsupported", "source_ids": [str(UUID(int=1)), str(UUID(int=1))]}
                ],
            }
        ),
        json.dumps(
            {
                "answer": "Empty citation",
                "citations": [{"claim": "Unsupported", "source_ids": []}],
            }
        ),
    ],
)
def test_invalid_or_uncited_provider_output_becomes_insufficient_evidence(response: str) -> None:
    result = GroundedAnswerService(Provider(response)).answer("Question", (context(),))

    assert result.status == "insufficient_evidence"
    assert result.citations == ()
    assert result.sources == ()


def test_provider_failure_becomes_insufficient_evidence_and_is_logged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    result = GroundedAnswerService(Provider(error=TimeoutError())).answer("Question", (context(),))

    assert result.status == "insufficient_evidence"
    assert result.answer == "I could not find enough information in your documents."
    assert result.citations == ()
    assert "Grounded answer generation failed" in caplog.text


def test_provider_failure_does_not_expose_provider_error() -> None:
    result = GroundedAnswerService(Provider(error=RuntimeError("provider secret"))).answer(
        "Question", (context(),)
    )

    assert result.status == "insufficient_evidence"
    assert "provider secret" not in result.answer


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
