"""Queue factory — returns the configured backend (Factory + Singleton-ish).

``QUEUE_BACKEND``: cloud_tasks (prod, GCP) | celery | redis | inline (dev/tests).
Concrete backends are imported lazily so optional SDKs (google-cloud-tasks, celery)
aren't required unless selected.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Optional

from app.config import get_settings
from app.queue.base import QueueBackend


@lru_cache(maxsize=None)
def get_queue(name: Optional[str] = None) -> QueueBackend:
    backend = (name or get_settings().queue_backend).lower()
    if backend == "inline":
        from app.queue.inline import InlineQueue

        return InlineQueue()
    if backend == "http":
        from app.queue.http_queue import HttpQueue

        return HttpQueue()
    if backend == "cloud_tasks":
        from app.queue.cloud_tasks import CloudTasksQueue

        return CloudTasksQueue()
    if backend in ("celery", "redis"):
        from app.queue.celery_queue import CeleryQueue

        return CeleryQueue()
    raise ValueError(
        f"Unknown QUEUE_BACKEND: {backend!r} "
        "(use 'cloud_tasks', 'celery', 'redis', 'http', or 'inline')"
    )
