from logging.config import fileConfig

from alembic import context

from app import create_app
from app.extensions import db

# Alembic Config object — provides access to values in alembic.ini
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Import all models so that db.metadata is fully populated
import app.models  # noqa: F401, E402

target_metadata = db.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Configures the context with just a URL (no Engine required).
    Calls to context.execute() emit the given string to the script output.
    """
    app = create_app()
    with app.app_context():
        url = app.config["SQLALCHEMY_DATABASE_URI"]

    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    When ``config.attributes["connection"]`` is set (e.g. by a test fixture),
    that connection is used directly — no Flask app is created.  Otherwise an
    Engine is obtained from the Flask application factory.
    """
    connectable = config.attributes.get("connection", None)

    if connectable is not None:
        context.configure(connection=connectable, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return

    app = create_app()
    with app.app_context():
        connectable = db.engine

        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
            )

            with context.begin_transaction():
                context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
