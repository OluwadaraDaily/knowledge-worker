import pytest

from app.services.document_processing.processing_plans import (
    ProcessingPlanError,
    validate_chunking_method,
    validate_embedding_method,
    validate_processing_plan,
)


def test_validate_processing_plan_accepts_reproducible_settings() -> None:
    validate_processing_plan(name="baseline", retrieval_settings={"top_k": 10})


@pytest.mark.parametrize(
    ("name", "method", "chunk_size", "chunk_overlap"),
    (("", "fixed_tokens", 500, 50), ("fixed", "", 500, 50), ("fixed", "fixed_tokens", 0, 0)),
)
def test_validate_chunking_method_rejects_invalid_definitions(
    name: str, method: str, chunk_size: int, chunk_overlap: int
) -> None:
    with pytest.raises(ProcessingPlanError):
        validate_chunking_method(
            name=name,
            method=method,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )


def test_validate_chunking_method_rejects_overlap_at_or_above_size() -> None:
    with pytest.raises(ProcessingPlanError, match="smaller"):
        validate_chunking_method(
            name="fixed-100-100",
            method="fixed_tokens",
            chunk_size=100,
            chunk_overlap=100,
        )


def test_validate_embedding_method_requires_positive_dimensions() -> None:
    with pytest.raises(ProcessingPlanError, match="positive"):
        validate_embedding_method(name="model", model="test-model", dimensions=0)


def test_validate_processing_plan_requires_a_name() -> None:
    with pytest.raises(ProcessingPlanError):
        validate_processing_plan(name=" ")
