from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.common.exceptions import ValidationError
from app.common.pagination import (
    DEFAULT_PER_PAGE,
    MAX_PER_PAGE,
    PaginatedResult,
    PaginationMeta,
    paginate,
)


def _make_query(total: int, items: list[object] | None = None) -> MagicMock:
    """Build a mock SQLAlchemy query with count/offset/limit chain."""
    query = MagicMock()
    query.count.return_value = total

    if items is None:
        items = list(range(total))

    offset_q = MagicMock()
    limit_q = MagicMock()

    query.offset.return_value = offset_q
    offset_q.limit.return_value = limit_q
    limit_q.all.return_value = items

    return query


class TestPaginationMeta:
    def test_to_dict(self) -> None:
        meta = PaginationMeta(page=2, per_page=25, total=100, pages=4)
        assert meta.to_dict() == {
            "page": 2,
            "per_page": 25,
            "total": 100,
            "pages": 4,
        }

    def test_frozen(self) -> None:
        meta = PaginationMeta(page=1, per_page=50, total=0, pages=1)
        with pytest.raises(AttributeError):
            meta.page = 2  # type: ignore[misc]


class TestPaginate:
    def test_first_page(self) -> None:
        items = ["a", "b", "c"]
        query = _make_query(total=3, items=items)

        result = paginate(query, page=1, per_page=10)

        assert isinstance(result, PaginatedResult)
        assert result.items == items
        assert result.pagination.page == 1
        assert result.pagination.per_page == 10
        assert result.pagination.total == 3
        assert result.pagination.pages == 1

        query.offset.assert_called_once_with(0)

    def test_second_page(self) -> None:
        query = _make_query(total=75, items=["x"])
        result = paginate(query, page=2, per_page=50)

        assert result.pagination.page == 2
        assert result.pagination.pages == 2
        query.offset.assert_called_once_with(50)

    def test_defaults(self) -> None:
        query = _make_query(total=10)
        result = paginate(query)

        assert result.pagination.page == 1
        assert result.pagination.per_page == DEFAULT_PER_PAGE

    def test_empty_result(self) -> None:
        query = _make_query(total=0, items=[])
        result = paginate(query, page=1, per_page=50)

        assert result.items == []
        assert result.pagination.total == 0
        assert result.pagination.pages == 1

    def test_exact_page_boundary(self) -> None:
        query = _make_query(total=100, items=[])
        result = paginate(query, page=2, per_page=50)

        assert result.pagination.pages == 2
        query.offset.assert_called_once_with(50)

    def test_max_per_page(self) -> None:
        query = _make_query(total=500, items=[])
        result = paginate(query, page=1, per_page=MAX_PER_PAGE)

        assert result.pagination.per_page == MAX_PER_PAGE

    def test_page_zero_raises(self) -> None:
        query = _make_query(total=10)
        with pytest.raises(ValidationError) as exc_info:
            paginate(query, page=0)
        assert exc_info.value.details[0]["field"] == "page"

    def test_negative_page_raises(self) -> None:
        query = _make_query(total=10)
        with pytest.raises(ValidationError) as exc_info:
            paginate(query, page=-1)
        assert exc_info.value.details[0]["field"] == "page"

    def test_per_page_zero_raises(self) -> None:
        query = _make_query(total=10)
        with pytest.raises(ValidationError) as exc_info:
            paginate(query, per_page=0)
        assert exc_info.value.details[0]["field"] == "per_page"

    def test_per_page_exceeds_max_raises(self) -> None:
        query = _make_query(total=10)
        with pytest.raises(ValidationError) as exc_info:
            paginate(query, per_page=MAX_PER_PAGE + 1)
        assert exc_info.value.details[0]["field"] == "per_page"

    def test_multiple_validation_errors(self) -> None:
        query = _make_query(total=10)
        with pytest.raises(ValidationError) as exc_info:
            paginate(query, page=0, per_page=0)
        assert len(exc_info.value.details) == 2

    def test_single_item_per_page(self) -> None:
        query = _make_query(total=5, items=["item"])
        result = paginate(query, page=3, per_page=1)

        assert result.pagination.pages == 5
        query.offset.assert_called_once_with(2)
