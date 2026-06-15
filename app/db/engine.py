"""SQLAlchemy engine + session factory (Singleton).

One engine and one session factory per process (memoized via lru_cache). The engine
is built from ``Settings.database_url`` — Postgres in prod, a local sqlite file as the
zero-setup dev/test default. Services never build sessions ad hoc; they go through
``session_scope()`` (a transactional unit of work) or the FastAPI ``get_session``
dependency.
"""

from __future__ import annotations

from contextlib import contextmanager
from functools import lru_cache
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    settings = get_settings()
    url = settings.database_url
    connect_args: dict = {}
    if url.startswith("sqlite"):
        # Allow the connection to be shared across threads (dev server / tests),
        # and wait (don't fail) when another process holds the write lock.
        connect_args["check_same_thread"] = False
        connect_args["timeout"] = 30
    engine = create_engine(url, future=True, pool_pre_ping=True, connect_args=connect_args)

    if url.startswith("sqlite"):
        # WAL lets the api + worker processes read/write the same file concurrently.
        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - dev path
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()

    return engine


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
        future=True,
    )


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional unit of work: commit on success, rollback on error, always close."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Iterator[Session]:
    """FastAPI dependency: yield a session, commit on success, rollback on error."""
    with session_scope() as session:
        yield session


def init_db() -> None:
    """Create all tables. For dev/sqlite/tests; production uses Alembic migrations."""
    from app.db.models import Base

    Base.metadata.create_all(bind=get_engine())
