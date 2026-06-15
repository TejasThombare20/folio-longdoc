"""Google Cloud Tasks backend (prod, GCP) — LOCKED choice (§10/§15).

Enqueues an HTTP task that POSTs to the worker's internal endpoint
(``{WORKER_BASE_URL}/internal/steps/{step}`` with ``{"document_id": ...}``). Cloud
Tasks then delivers it at-least-once; the runner is idempotent, so redelivery is safe.

``google-cloud-tasks`` is imported lazily so non-GCP environments don't need it.
"""

from __future__ import annotations

import json

from app.config import get_settings
from app.queue.base import QueueBackend


class CloudTasksQueue(QueueBackend):
    def __init__(self):
        s = get_settings()
        self._project = s.gcp_project
        self._location = s.gcp_location
        self._queue = s.cloud_tasks_queue
        self._worker_base_url = s.worker_base_url.rstrip("/")
        self._step_worker_urls = s.step_worker_urls or {}
        self._sa_email = s.cloud_tasks_service_account_email
        if not self._project:
            raise RuntimeError("QUEUE_BACKEND=cloud_tasks requires GCP_PROJECT to be set.")

    def _url_for(self, step_name: str) -> str:
        # Route each step to its worker service when STEP_WORKER_URLS maps it; else
        # fall back to the single default worker base URL.
        base = self._step_worker_urls.get(step_name, self._worker_base_url).rstrip("/")
        return f"{base}/internal/steps/{step_name}"

    def _client(self):
        try:
            from google.cloud import tasks_v2  # type: ignore
        except ImportError as exc:  # pragma: no cover - optional dep
            raise RuntimeError(
                "QUEUE_BACKEND=cloud_tasks requires google-cloud-tasks. "
                "Install it or use QUEUE_BACKEND=inline / celery."
            ) from exc
        return tasks_v2

    def enqueue_step(self, document_id: str, step_name: str) -> None:
        tasks_v2 = self._client()
        client = tasks_v2.CloudTasksClient()
        parent = client.queue_path(self._project, self._location, self._queue)
        url = self._url_for(step_name)
        http_request: dict = {
            "http_method": tasks_v2.HttpMethod.POST,
            "url": url,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps({"document_id": document_id}).encode(),
        }
        if self._sa_email:
            # Authenticate the task call to the (private) worker via an OIDC token.
            http_request["oidc_token"] = {"service_account_email": self._sa_email}
        client.create_task(request={"parent": parent, "task": {"http_request": http_request}})
