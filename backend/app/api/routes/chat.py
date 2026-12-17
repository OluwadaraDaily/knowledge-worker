import logging
import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.dependencies.embeddings import get_optional_embedding_provider
from app.api.dependencies.generation import get_llm_provider
from app.api.dependencies.reranking import get_optional_reranker
from app.api.dependencies.viewer import Viewer, require_chat_viewer
from app.api.schemas.chat import (
    ChatCitation,
    ChatRequest,
    ChatResponse,
    ChatSource,
    SavedAnswer,
)
from app.api.schemas.search import search_response
from app.db.models.processing_plan import ProcessingPlan
from app.db.session import get_session
from app.integrations.openai.client import OpenAIError
from app.services.conversations.rewriting import standalone_question
from app.services.conversations.store import (
    add_turn,
    find_conversation,
    list_turns,
    start_conversation,
)
from app.services.document_processing.embeddings import EmbeddingProvider
from app.services.generation import AnswerSource, GroundedAnswerService, LLMProvider
from app.services.retrieval.hybrid_retrieval import Reranker
from app.services.retrieval.question_retrieval import (
    EmbeddingProviderUnavailableError,
    MetadataFilters,
    grounded_context,
    retrieve_for_question,
)

logger = logging.getLogger(__name__)
OUT_OF_CREDIT_DETAIL = (
    "The OpenAI account has no remaining credit. Add credit or raise the spending limit, "
    "then try again."
)


chat_router = APIRouter(prefix="/chat")


def _chat_source(source: AnswerSource) -> ChatSource:
    return ChatSource.model_validate(source, from_attributes=True)


@chat_router.post(
    "", response_model=ChatResponse, summary="Answer a question from indexed documents"
)
def chat(
    request: ChatRequest,
    session: Annotated[Session, Depends(get_session)],
    viewer: Annotated[Viewer, Depends(require_chat_viewer)],
    llm_provider: Annotated[LLMProvider, Depends(get_llm_provider)],
    embedding_provider: Annotated[
        EmbeddingProvider | None, Depends(get_optional_embedding_provider)
    ],
    reranker: Annotated[Reranker | None, Depends(get_optional_reranker)],
) -> ChatResponse:
    try:
        processing_plan = session.scalar(
            select(ProcessingPlan).where(ProcessingPlan.id == request.processing_plan_id)
        )
        if processing_plan is None:
            raise HTTPException(status_code=404, detail="Processing plan was not found")
        # Checked before retrieval, so a wrong chat id costs no search or answer.
        conversation = None
        if request.conversation_id is not None:
            conversation = find_conversation(session, viewer.owner, request.conversation_id)
            if conversation is None:
                raise HTTPException(status_code=404, detail="That chat was not found")
        turns = list_turns(session, conversation) if conversation is not None else []
        history = [(turn.question, str(turn.answer["answer"])) for turn in turns]
        # Search and answer the follow-up as a standalone question; the chat keeps it as typed.
        question = standalone_question(llm_provider, request.question, history)
        started = time.perf_counter()
        strategy, retrieval = retrieve_for_question(
            session,
            viewer.user_id,
            question,
            processing_plan,
            embedding_provider,
            top_k=request.top_k,
            filters=MetadataFilters(**request.filters.model_dump()) if request.filters else None,
            reranker=reranker,
        )
        logger.info(
            "Retrieved %d results with %s search in %.0fms",
            len(retrieval),
            strategy,
            (time.perf_counter() - started) * 1000,
        )
        contexts = tuple(grounded_context(result) for result in retrieval)
        started = time.perf_counter()
        answer = GroundedAnswerService(llm_provider).answer(question, contexts)
        logger.info(
            "Answer status=%s with %d citations from %d sources in %.0fms",
            answer.status,
            len(answer.citations),
            len(answer.sources),
            (time.perf_counter() - started) * 1000,
        )
    except HTTPException:
        raise
    except EmbeddingProviderUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except ValueError as error:
        logger.warning("Chat request rejected: %s", error)
        raise HTTPException(status_code=422, detail=str(error)) from error
    except SQLAlchemyError as error:
        logger.exception("Chat retrieval failed in the database")
        raise HTTPException(
            status_code=503, detail="Chat retrieval is temporarily unavailable"
        ) from error
    except OpenAIError as error:
        if error.kind == "quota":
            logger.error("Chat request failed: the OpenAI account has no remaining credit")
            raise HTTPException(status_code=503, detail=OUT_OF_CREDIT_DETAIL) from error
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=503, detail="Chat service is temporarily unavailable"
        ) from error
    except Exception as error:
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=503, detail="Chat service is temporarily unavailable"
        ) from error

    saved = SavedAnswer(
        status=answer.status,
        answer=answer.answer,
        strategy=strategy,
        citations=[
            ChatCitation(
                claim=citation.claim,
                source_ids=list(citation.source_ids),
                sources=[_chat_source(source) for source in citation.sources],
            )
            for citation in answer.citations
        ],
        sources=[_chat_source(source) for source in answer.sources],
    )
    try:
        if conversation is None:
            conversation = start_conversation(session, viewer.owner, request.question)
        add_turn(session, conversation, request.question, saved.model_dump(mode="json"))
    except SQLAlchemyError as error:
        session.rollback()
        logger.exception("Saving the chat failed")
        raise HTTPException(
            status_code=503, detail="The answer could not be saved. Try again."
        ) from error
    return ChatResponse(
        **saved.model_dump(),
        conversation_id=conversation.id,
        standalone_question=question if question != request.question else None,
        retrieval=[search_response(result) for result in retrieval],
    )
