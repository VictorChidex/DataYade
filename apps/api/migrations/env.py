from alembic import context
from sqlalchemy import create_engine, pool

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.config import settings
from app.db import Base

config = context.config
target = Base.metadata


def _configure(**kw):
    context.configure(target_metadata=target, render_as_batch=True, compare_type=True, **kw)


if context.is_offline_mode():
    _configure(url=settings.database_url, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    conn = config.attributes.get("connection")  # supplied by app startup / tests
    if conn is not None:
        _configure(connection=conn)
        with context.begin_transaction():
            context.run_migrations()
    else:
        engine = create_engine(settings.database_url, poolclass=pool.NullPool)
        with engine.connect() as conn:
            _configure(connection=conn)
            with context.begin_transaction():
                context.run_migrations()
