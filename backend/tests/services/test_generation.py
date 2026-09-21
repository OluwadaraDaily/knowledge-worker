from uuid import UUID

from app.services.generation.contracts import (
    AnswerCitation,
    GroundedAnswer,
    GroundedAnswerGenerator,
    GroundedContext,
    LLMMessage,
    LLMProvider,
)


class FakeLLMProvider:
    model = "test-model"

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        return " ".join(message.content for message in messages)


class FakeGroundedAnswerGenerator:
    def answer(
        self,
        question: str,
        contexts: tuple[GroundedContext, ...],
    ) -> GroundedAnswer:
        if not contexts:
            return GroundedAnswer(
                status="insufficient_evidence",
                answer="I could not find enough information in your documents.",
                citations=(),
            )
        return GroundedAnswer(
            status="answered",
            answer=f"Answer to: {question}",
            citations=(AnswerCitation("A supported claim.", (contexts[0].source_id,)),),
        )


def test_llm_provider_contract_accepts_ordered_messages() -> None:
    provider: LLMProvider = FakeLLMProvider()

    assert provider.model == "test-model"
    assert (
        provider.complete((LLMMessage("system", "Be grounded."), LLMMessage("user", "Question?")))
        == "Be grounded. Question?"
    )


def test_grounded_answer_contract_cites_supplied_context() -> None:
    source_id = UUID(int=1)
    context = GroundedContext(
        source_id=source_id,
        document_id=UUID(int=2),
        document_title="Research",
        section="Findings",
        content="Evidence text.",
        web_url="https://docs.google.com/document/d/example",
    )
    generator: GroundedAnswerGenerator = FakeGroundedAnswerGenerator()

    result = generator.answer("What did the research find?", (context,))

    assert result.status == "answered"
    assert result.citations[0].source_ids == (source_id,)


def test_grounded_answer_contract_represents_insufficient_evidence() -> None:
    generator: GroundedAnswerGenerator = FakeGroundedAnswerGenerator()

    result = generator.answer("Unanswerable question", ())

    assert result.status == "insufficient_evidence"
    assert result.citations == ()
