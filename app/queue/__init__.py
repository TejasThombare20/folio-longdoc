"""Queue package — triggers pipeline steps (Postgres remains the source of truth).

The queue only TRIGGERS work; ``pipeline_steps`` tracks state. ``QueueBackend`` is the
Strategy interface; concrete backends (Cloud Tasks, Celery/Redis, inline) live
alongside and are selected by ``get_queue()`` from config.
"""

from app.queue.base import QueueBackend
from app.queue.factory import get_queue

__all__ = ["QueueBackend", "get_queue"]
