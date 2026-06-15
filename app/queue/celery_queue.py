"""Celery + Redis backend — the local/self-hosted alternative to Cloud Tasks.

Enqueues the step as a Celery task; a ``celery worker`` process consumes it and calls
the same idempotent ``run_step``. ``celery`` is imported lazily so it's only required
when ``QUEUE_BACKEND=celery|redis``.

Run the worker with:
    .venv/bin/celery -A app.queue.celery_queue:celery_app worker --loglevel=info
"""

from __future__ import annotations

import os
from functools import lru_cache

from app.queue.base import QueueBackend

_BROKER = os.getenv("CELERY_BROKER_URL", "redis://localhost:6379/0")
_BACKEND = os.getenv("CELERY_RESULT_BACKEND", _BROKER)


@lru_cache(maxsize=1)
def _get_celery_app():
    from celery import Celery  # lazy: optional dependency

    app = Celery("mae", broker=_BROKER, backend=_BACKEND)
    app.conf.task_acks_late = True  # ack only after success; redelivery is idempotent

    @app.task(name="run_pipeline_step")
    def run_pipeline_step(document_id: str, step_name: str) -> str:
        from app.pipeline.runner import run_step

        return run_step(document_id, step_name)

    return app


# Module-level handle so `celery -A app.queue.celery_queue:celery_app` works.
try:  # pragma: no cover - depends on optional dep
    celery_app = _get_celery_app()
except Exception:  # celery not installed in this environment
    celery_app = None


class CeleryQueue(QueueBackend):
    def enqueue_step(self, document_id: str, step_name: str) -> None:
        app = _get_celery_app()
        app.send_task("run_pipeline_step", args=[document_id, step_name])
