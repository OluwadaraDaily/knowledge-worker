from app.services.generation.contracts import (
    LLMMessage,
    LLMProvider,
)


class FakeLLMProvider:
    model = "test-model"

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        return " ".join(message.content for message in messages)


def test_llm_provider_contract_accepts_ordered_messages() -> None:
    provider: LLMProvider = FakeLLMProvider()

    assert provider.model == "test-model"
    assert (
        provider.complete((LLMMessage("system", "Be grounded."), LLMMessage("user", "Question?")))
        == "Be grounded. Question?"
    )
