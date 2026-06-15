"""Inline queue — runs the step synchronously, in-process (dev/tests, no broker).

This makes the whole pipeline runnable end-to-end without GCP/Redis: enqueue == run.
It delegates to the pipeline step runner (imported lazily to avoid an import cycle and
to keep the queue layer independent of the pipeline layer).
"""

from __future__ import annotations

from app.queue.base import QueueBackend


class InlineQueue(QueueBackend):
    def enqueue_step(self, document_id: str, step_name: str) -> None:
        from app.pipeline.runner import run_step  # lazy: defined in the pipeline layer

        run_step(document_id, step_name)
