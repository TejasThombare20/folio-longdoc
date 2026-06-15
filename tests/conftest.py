"""Shared test fixtures: a throwaway sqlite DB + local storage, caches reset.

Everything is wired for offline determinism — mock LLM, local filesystem storage,
sqlite database in a tmp dir — so the whole stack runs with zero external services.
"""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.db.engine import get_engine, get_session_factory, init_db
from app.llm.factory import get_provider
from app.queue.factory import get_queue
from app.storage.factory import get_storage

_CACHED = (get_settings, get_engine, get_session_factory, get_storage, get_queue, get_provider)


def _clear_caches() -> None:
    for fn in _CACHED:
        fn.cache_clear()


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Point config at a throwaway sqlite DB + local storage; reset singletons."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("LLM_BACKEND", "mock")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    monkeypatch.setenv("QUEUE_BACKEND", "inline")
    _clear_caches()
    init_db()
    yield
    _clear_caches()


@pytest.fixture
def session(env):
    """A single SQLAlchemy session bound to the throwaway DB."""
    factory = get_session_factory()
    s = factory()
    try:
        yield s
    finally:
        s.close()
