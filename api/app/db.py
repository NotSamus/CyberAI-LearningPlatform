"""Database engine, sessions and the base class for models.

Tables are created and changed only by Alembic migrations (sql/ at the project root), never by
Base.metadata.create_all(). Define models as subclasses of Base, import them in sql/env.py,
then run `alembic revision --autogenerate -m "..."` from sql/.
"""
from collections.abc import Iterator

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import DATABASE_URL

# Stable constraint names, so later migrations can alter or drop them by name.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# One uvicorn worker, whose threadpool runs up to 40 sync handlers at once: room for most of them.
engine = create_engine(DATABASE_URL, pool_pre_ping=True, pool_size=10, max_overflow=20)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, closed afterwards."""
    with SessionLocal() as session:
        yield session


async def release(db: Session) -> None:
    """Ends the session's transaction, which gives its connection back to the pool, before a long
    wait on the hub or the grader: otherwise a class opening notebooks at once holds every connection
    while it waits, and every other request then waits for one. The session's objects stay usable
    (expire_on_commit=False) and it takes a connection again when next used."""
    await run_in_threadpool(db.commit)
