from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask_smorest import Api


def register_blueprints(api: Api) -> None:
    """Register all API blueprints under /api/v1."""
