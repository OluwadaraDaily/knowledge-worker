import json
import logging

import pytest

from app.services.conversations.rewriting import ANSWER_CHARS, standalone_question
from app.services.generation import LLMMessage


class Model:
    model = "test-llm"

    def __init__(self, reply: str | Exception) -> None:
        self.reply = reply
        self.calls: list[tuple[LLMMessage, ...]] = []

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        self.calls.append(messages)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_a_first_question_is_searched_as_typed_without_a_model_call() -> None:
    model = Model("unused")

    assert standalone_question(model, "Who founded Larkspur?", []) == "Who founded Larkspur?"
    assert model.calls == []


def test_a_follow_up_is_rewritten_from_the_last_few_turns() -> None:
    model = Model('{"question": "  When was Larkspur founded? "}')
    history = [
        ("What sizes do bags come in?", "250 g and 1 kg."),
        ("Where is the roastery?", "Leeds."),
        ("Is there a second one?", "Yes, in York."),
        ("Who founded Larkspur?", "Amara Osei and Tom Reyes. " + "x" * 2000),
    ]

    rewritten = standalone_question(model, "And when?", history)

    assert rewritten == "When was Larkspur founded?"
    prompt = model.calls[0][1].content
    assert "Who founded Larkspur?" in prompt
    assert "Latest question: And when?" in prompt
    # Only the last three turns, with long answers cut short, go to the model.
    assert "What sizes do bags come in?" not in prompt
    assert "x" * (ANSWER_CHARS + 1) not in prompt


@pytest.mark.parametrize(
    "reply",
    [
        RuntimeError("model down"),
        "not json",
        '{"question": "   "}',
        '{"answer": "When?"}',
        '["When?"]',
        json.dumps({"question": "q" * 5000}),
    ],
)
def test_a_failed_or_unusable_rewrite_searches_as_typed(
    reply: str | Exception, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        result = standalone_question(Model(reply), "And when?", [("Who?", "Amara.")])

    assert result == "And when?"
    # The warning says what happened without repeating the question.
    assert "And when?" not in caplog.text
