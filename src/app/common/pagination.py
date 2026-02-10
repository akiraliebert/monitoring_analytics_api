from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, TypeVar

from app.common.exceptions import ValidationError

if TYPE_CHECKING:
    from sqlalchemy.orm import Query

T = TypeVar("T")

DEFAULT_PER_PAGE = 50
MAX_PER_PAGE = 200


@dataclass(frozen=True, slots=True)
class PaginationMeta:
    """Pagination metadata matching the API spec format."""

    page: int
    per_page: int
    total: int
    pages: int

    def to_dict(self) -> dict[str, int]:
        return {
            "page": self.page,
            "per_page": self.per_page,
            "total": self.total,
            "pages": self.pages,
        }


@dataclass(frozen=True, slots=True)
class PaginatedResult:
    """Container for paginated query results."""

    items: list[Any]
    pagination: PaginationMeta


def validate_pagination(page: int, per_page: int) -> None:
    """Validate pagination parameters.

    Raises:
        ValidationError: If page or per_page are out of valid range.
    """
    errors: list[dict[str, str]] = []
    if page < 1:
        errors.append({"field": "page", "message": "Must be >= 1"})
    if per_page < 1:
        errors.append({"field": "per_page", "message": "Must be >= 1"})
    elif per_page > MAX_PER_PAGE:
        errors.append({"field": "per_page", "message": f"Must be <= {MAX_PER_PAGE}"})
    if errors:
        raise ValidationError("Invalid pagination parameters", details=errors)


def paginate(
    query: Query[Any],
    page: int = 1,
    per_page: int = DEFAULT_PER_PAGE,
) -> PaginatedResult:
    """Apply pagination to a SQLAlchemy query.

    Args:
        query: SQLAlchemy query to paginate.
        page: Page number (1-based).
        per_page: Items per page (1-200, default 50).

    Returns:
        PaginatedResult with items and pagination metadata.

    Raises:
        ValidationError: If page or per_page are out of valid range.
    """
    errors: list[dict[str, str]] = []

    if page < 1:
        errors.append({"field": "page", "message": "Must be >= 1"})
    if per_page < 1:
        errors.append({"field": "per_page", "message": "Must be >= 1"})
    elif per_page > MAX_PER_PAGE:
        errors.append({"field": "per_page", "message": f"Must be <= {MAX_PER_PAGE}"})

    if errors:
        raise ValidationError("Invalid pagination parameters", details=errors)

    total: int = query.count()
    pages = max(1, math.ceil(total / per_page))
    offset = (page - 1) * per_page
    items = list(query.offset(offset).limit(per_page).all())

    return PaginatedResult(
        items=items,
        pagination=PaginationMeta(
            page=page,
            per_page=per_page,
            total=total,
            pages=pages,
        ),
    )
