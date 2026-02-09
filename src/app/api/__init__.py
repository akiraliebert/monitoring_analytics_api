from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask_smorest import Api


def register_blueprints(api: Api) -> None:
    """Register all API blueprints under /api/v1."""
    from app.api.admin.routes import blp as admin_blp
    from app.api.alerts.routes import blp as alerts_blp
    from app.api.analytics.routes import blp as analytics_blp
    from app.api.auth.routes import blp as auth_blp
    from app.api.dashboards.routes import blp as dashboards_blp
    from app.api.export.routes import blp as export_blp
    from app.api.metrics.routes import blp as metrics_blp

    api.register_blueprint(auth_blp)
    api.register_blueprint(metrics_blp)
    api.register_blueprint(analytics_blp)
    api.register_blueprint(alerts_blp)
    api.register_blueprint(dashboards_blp)
    api.register_blueprint(export_blp)
    api.register_blueprint(admin_blp)
