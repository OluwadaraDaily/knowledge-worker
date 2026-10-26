from collections.abc import Callable, Sequence

from sqlalchemy import cast
from sqlalchemy.engine import Dialect
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.types import UserDefinedType


class Vector(UserDefinedType[list[float]]):
    """Unbounded pgvector type; dimensions are validated per embedding method."""

    cache_ok = True

    def get_col_spec(self, **_: object) -> str:
        return "vector"

    def bind_expression(self, bindvalue: ColumnElement[list[float]]) -> ColumnElement[list[float]]:
        # Without the cast, psycopg sends lists as double precision[], which has no
        # pgvector operators such as <=>.
        return cast(bindvalue, self)

    def bind_processor(self, dialect: Dialect) -> Callable[[Sequence[float] | None], str | None]:
        def process(value: Sequence[float] | None) -> str | None:
            if value is None:
                return None
            return "[" + ",".join(repr(float(number)) for number in value) + "]"

        return process

    def result_processor(
        self, dialect: Dialect, coltype: object
    ) -> Callable[[str | None], list[float] | None]:
        def process(value: str | None) -> list[float] | None:
            if value is None:
                return None
            body = value.strip()[1:-1]
            return [float(number) for number in body.split(",")] if body else []

        return process
