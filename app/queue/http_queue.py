"""HTTP queue — POST the step task straight to its worker (no broker).

The local/self-hosted analogue of Cloud Tasks: it routes each step to a worker URL
(``STEP_WORKER_URLS`` per step, else ``WORKER_BASE_URL``) and fires the POST in a
background thread so enqueue returns immediately. At-least-once is approximated; the
runner is idempotent so that's safe. Use ``inline`` for single-process dev/tests and
``cloud_tasks``/``celery`` for production.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request

from app.config import get_settings
from app.queue.base import QueueBackend

log = logging.getLogger(__name__)


class HttpQueue(QueueBackend):
    def __init__(self):
        s = get_settings()
        self._worker_base_url = s.worker_base_url.rstrip("/")
        self._step_worker_urls = s.step_worker_urls or {}

    def _url_for(self, step_name: str) -> str:
        base = self._step_worker_urls.get(step_name, self._worker_base_url).rstrip("/")
        return f"{base}/internal/steps/{step_name}"

    def enqueue_step(self, document_id: str, step_name: str) -> None:
        url = self._url_for(step_name)
        payload = json.dumps({"document_id": document_id}).encode()

        def _post() -> None:
            req = urllib.request.Request(
                url, data=payload, headers={"Content-Type": "application/json"}, method="POST"
            )
            try:
                with urllib.request.urlopen(req, timeout=3600):
                    pass
            except Exception:  # noqa: BLE001 - best-effort; worker logs its own errors
                log.exception("HttpQueue: failed to dispatch %s for %s", step_name, document_id)

        threading.Thread(target=_post, daemon=True).start()
