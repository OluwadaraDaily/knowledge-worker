from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class LLMMessage:
    """One provider-neutral message passed to a language model."""

    role: Literal["system", "user", "assistant"]
    content: str


class LLMProvider(Protocol):
    """Minimal provider boundary; implementations own vendor SDK and credentials."""

    @property
    def model(self) -> str:
        """Return the provider's model identifier."""

    def complete(self, messages: tuple[LLMMessage, ...]) -> str:
        """Generate text for the ordered conversation messages."""


@dataclass(frozen=True, slots=True)
class GroundedContext:
    """A retrieved chunk made available as evidence for a grounded answer."""

    source_id: UUID
    document_id: UUID
    document_title: str
    section: str | None
    content: str
    web_url: str | None


@dataclass(frozen=True, slots=True)
class AnswerCitation:
    """A claim and the retrieved source chunks that support it."""

    claim: str
    source_ids: tuple[UUID, ...]
    sources: tuple["AnswerSource", ...] = ()


@dataclass(frozen=True, slots=True)
class AnswerSource:
    """Structured source metadata exposed alongside a grounded answer."""

    source_id: UUID
    document_id: UUID
    document_title: str
    section: str | None
    web_url: str | None


@dataclass(frozen=True, slots=True)
class GroundedAnswer:
    """A generated answer with explicit evidence sufficiency and citations."""

    status: Literal["answered", "insufficient_evidence"]
    answer: str
    citations: tuple[AnswerCitation, ...]
    sources: tuple[AnswerSource, ...] = ()


class GroundedAnswerGenerator(Protocol):
    """Application-facing contract for answering only from supplied evidence."""

    def answer(
        self,
        question: str,
        contexts: tuple[GroundedContext, ...],
    ) -> GroundedAnswer:
        """Return an answer whose citations refer to supplied context source IDs."""
