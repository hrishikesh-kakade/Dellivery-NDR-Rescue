import os

from alembic import context
from sqlalchemy import create_engine, pool

url = os.environ.get("DATABASE_URL", "")
if not url:
    raise SystemExit("DATABASE_URL is not set")
# Alembic goes through SQLAlchemy, which needs the driver named in the scheme.
url = "postgresql+psycopg://" + url.split("://", 1)[1]

engine = create_engine(url, poolclass=pool.NullPool, connect_args={"prepare_threshold": None})
with engine.connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
