"""Queue backend interface (Strategy).

The orchestrator enqueues "run this step for this document"; a backend delivers it to
a worker (HTTP endpoint for Cloud Tasks, a Celery task, or — for dev/tests — inline
synchronous execution). Pipeline code never imports a concrete backend.
"""

from __future__ import annotations

import abc


class QueueBackend(abc.ABC):
    @abc.abstractmethod
    def enqueue_step(self, document_id: str, step_name: str) -> None:
        """Schedule ``step_name`` to run for ``document_id`` (at-least-once delivery)."""
        raise NotImplementedError
