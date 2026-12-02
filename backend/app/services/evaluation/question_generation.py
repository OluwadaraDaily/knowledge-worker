"""Draft evaluation questions from synced documents with a language model."""

import json
import logging
import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.services.evaluation.datasets import (
    EvaluationDataset,
    EvaluationQuestion,
    find_dataset_problems,
)
from app.services.generation import LLMMessage, LLMProvider

logger = logging.getLogger(__name__)

MIN_DOCUMENT_CHARACTERS = 200  # shorter Docs rarely hold a checkable fact
# shortcut: one Doc per prompt, so no spanning or comparative questions; add multi-Doc prompts
# when the dataset needs them.
SINGLE_DOCUMENT_CATEGORIES = ("direct_fact", "temporal", "numerical", "relationship", "holistic")
MAX_KEYWORDS = 3  # more keywords rarely all fall in one chunk
# A question that points at "the document" is ambiguous across many similar Docs.
NOT_STANDALONE = re.compile(
    r"\b(the|this) (document|text|passage|author|writer|article|essay|devotional|entry|journal"
    r"|review|post|note)\b",
    re.IGNORECASE,
)

SYSTEM_PROMPT = f"""You write questions that test a search system over a person's documents.
Read the document and write the requested number of questions that it answers.
Rules:
- Each question must make sense on its own, as a person searching many similar documents
  would ask it. Never write "the document", "the passage", "the author", "the devotional" or
  similar. Name the subject, the people, the date or the Bible passage instead.
- Use only facts in the document.
- category is one of: {", ".join(SINGLE_DOCUMENT_CATEGORIES)}. Use different categories.
- keywords are 1 to 3 distinctive phrases (never a single common word) copied exactly,
  character for character, from the passage that answers the question.
Reply with JSON only:
{{"questions": [{{"question": "...", "reference_answer": "...", "category": "...",
"keywords": ["..."]}}]}}"""


@dataclass(frozen=True, slots=True)
class SourceDocument:
    google_file_id: str
    title: str
    content: str


@dataclass(frozen=True, slots=True)
class GenerationResult:
    questions: tuple[EvaluationQuestion, ...]
    rejected: int  # drafts that failed the schema or the keyword check
    failed_documents: int  # provider errors or replies that were not JSON


def generate_questions(
    provider: LLMProvider, documents: list[SourceDocument], count: int
) -> GenerationResult:
    eligible = sorted(
        (doc for doc in documents if len(doc.content.strip()) >= MIN_DOCUMENT_CHARACTERS),
        key=lambda doc: (-len(doc.content), doc.google_file_id),
    )
    used = eligible[:count]
    questions: list[EvaluationQuestion] = []
    rejected = failed = 0
    for index, document in enumerate(used):
        # Spread the count evenly; the longest Docs take any remainder.
        wanted = count // len(used) + (index < count % len(used))
        drafts = _draft(provider, document, wanted)
        if drafts is None:
            failed += 1
            continue
        for draft in drafts[:wanted]:
            question = _accept(draft, document, f"gen-{len(questions) + 1:02d}")
            if question is None:
                rejected += 1
            else:
                questions.append(question)
    return GenerationResult(tuple(questions), rejected, failed)


def _draft(provider: LLMProvider, document: SourceDocument, wanted: int) -> list[object] | None:
    messages = (
        LLMMessage("system", SYSTEM_PROMPT),
        LLMMessage(
            "user",
            f"Write {wanted} questions.\nTitle: {document.title}\n\n{document.content}",
        ),
    )
    try:
        payload = json.loads(provider.complete(messages))
    except json.JSONDecodeError:
        logger.warning("Question draft for one document was not JSON")
        return None
    except Exception:
        # Provider errors are classified and safe to log; document text is never logged.
        logger.exception("Question draft request failed for one document")
        return None
    drafts = payload.get("questions") if isinstance(payload, dict) else None
    return drafts if isinstance(drafts, list) else None


def _accept(draft: object, document: SourceDocument, question_id: str) -> EvaluationQuestion | None:
    if not isinstance(draft, dict):
        return None
    keywords, text = draft.get("keywords"), draft.get("question")
    if isinstance(keywords, list) and len(keywords) > MAX_KEYWORDS:
        return None
    if isinstance(text, str) and NOT_STANDALONE.search(text):
        return None
    try:
        question = EvaluationQuestion.model_validate(
            {
                "id": question_id,
                "question": draft.get("question"),
                "reference_answer": draft.get("reference_answer"),
                "category": draft.get("category"),
                "sources": [
                    {"google_file_id": document.google_file_id, "keywords": draft.get("keywords")}
                ],
            }
        )
    except ValidationError:
        return None
    single = EvaluationDataset(name="draft", sha256="", questions=(question,))
    contents = {document.google_file_id: document.content}
    return None if find_dataset_problems(single, contents) else question
