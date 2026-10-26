from sqlalchemy import Float, select
from sqlalchemy.dialects import postgresql

from app.db.models.chunk import Chunk
from app.db.models.types import Vector

DIALECT = postgresql.dialect()  # type: ignore[no-untyped-call]


def test_vector_values_are_sent_in_pgvector_text_format() -> None:
    process = Vector().bind_processor(DIALECT)

    assert process([0.25, -1, 3.5]) == "[0.25,-1.0,3.5]"
    assert process(None) is None


def test_vector_values_are_read_back_as_float_lists() -> None:
    process = Vector().result_processor(DIALECT, None)

    assert process("[0.25,-1,3.5]") == [0.25, -1.0, 3.5]
    assert process("[]") == []
    assert process(None) is None


def test_vector_query_parameters_are_cast_to_vector() -> None:
    distance = Chunk.embedding.op("<=>", return_type=Float)([0.1, 0.2])
    sql = str(select(distance).compile(dialect=DIALECT))

    # An uncast list binds as double precision[], which has no pgvector operators.
    assert "<=> CAST(" in sql
    assert "AS vector)" in sql


def test_generated_search_vector_is_never_written_by_the_orm() -> None:
    column = Chunk.__table__.c.search_vector

    assert column.computed is not None
    assert column.computed.persisted is True
