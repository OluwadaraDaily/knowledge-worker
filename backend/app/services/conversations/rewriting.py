"""Turn a follow-up like "and when?" into a question that stands on its own for search."""

import json
import logging
from collections.abc import Sequence

from app.services.generation import LLMMessage, LLMProvider

logger = logging.getLogger(__name__)

# The last few turns are enough to resolve "it", "they" or "and when?", and keep the call small.
HISTORY_TURNS = 3
ANSWER_CHARS = 600
MAX_QUESTION_CHARS = 4000

INSTRUCTIONS = (
    "You rewrite the latest question in a conversation so it can be understood on its own, "
    "for searching documents. Use the earlier questions and answers only to fill in what the "
    "latest question refers to, such as names, topics and dates. Keep its meaning and wording "
    "otherwise, and add nothing else. If it already stands on its own, return it unchanged. "
    'Reply with JSON only: {"question": "<the question>"}.'
)


def standalone_question(
    provider: LLMProvider, question: str, history: Sequence[tuple[str, str]]
) -> str:
    """The question rewritten with the chat's recent turns; as typed if there are none.

    Best effort: if the model fails or replies with something unusable, the question is
    searched as typed, which is what happened before chats had context.
    """
    if not history:
        return question
    transcript = "\n\n".join(
        f"Question: {earlier}\nAnswer: {answer[:ANSWER_CHARS]}"
        for earlier, answer in history[-HISTORY_TURNS:]
    )
    messages = (
        LLMMessage("system", INSTRUCTIONS),
        LLMMessage("user", f"Earlier conversation:\n{transcript}\n\nLatest question: {question}"),
    )
    try:
        reply = provider.complete(messages)
    except Exception as error:
        logger.warning("Follow-up rewrite failed (%s); searching as typed", type(error).__name__)
        return question
    rewritten = _question_from(reply)
    if not rewritten or len(rewritten) > MAX_QUESTION_CHARS:
        logger.warning("Follow-up rewrite was unusable; searching as typed")
        return question
    if rewritten != question:
        logger.info("Rewrote a follow-up question for search")
    return rewritten


def _question_from(reply: str) -> str:
    """The question in the model's JSON reply, or "" when there isn't one."""
    try:
        question = json.loads(reply).get("question")
    except (ValueError, AttributeError):
        return ""
    return question.strip() if isinstance(question, str) else ""
