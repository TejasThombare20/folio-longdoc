"""Phase 5 — HTTP layer (routes → controllers → services), offline with fake steps."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.api.app import create_app
from app.pipeline.base import StepResult


class _Fake:
    def __init__(self, name: str):
        self._name = name

    def execute(self, ctx) -> StepResult:
        return StepResult(output={"step": ctx.step_name}, metrics={"ok": 1})


_MISSING = "00000000-0000-0000-0000-000000000000"


def test_http_flow(env, monkeypatch):
    # Fake steps so the inline cascade completes without any LLM/Marker.
    monkeypatch.setattr("app.pipeline.runner.get_step", lambda name: _Fake(name))
    client = TestClient(create_app())

    assert client.get("/health").json() == {"status": "ok"}

    # upload → 201, pipeline cascades to ingested
    r = client.post("/documents", files={"file": ("report.pdf", b"%PDF-1.7 data", "application/pdf")})
    assert r.status_code == 201
    did = r.json()["id"]

    status = client.get(f"/documents/{did}/status").json()
    assert status["status"] == "ingested"
    assert len(status["steps"]) == 9
    assert all(s["status"] == "done" for s in status["steps"])

    # internal worker callback is idempotent (already done → skipped)
    cb = client.post("/internal/steps/ocr", json={"document_id": did})
    assert cb.status_code == 200 and cb.json()["result"] == "skipped"

    # 404s
    assert client.get(f"/documents/{_MISSING}/status").status_code == 404
    assert client.post(f"/documents/{_MISSING}/query", json={"query": "hi"}).status_code == 404
    # fake contradiction step output has no report → 404
    assert client.get(f"/documents/{did}/contradictions").status_code == 404

    # bad step name → 400
    assert client.post("/internal/steps/nope", json={"document_id": did}).status_code == 400


def test_upload_rejects_empty(env, monkeypatch):
    monkeypatch.setattr("app.pipeline.runner.get_step", lambda name: _Fake(name))
    client = TestClient(create_app())
    r = client.post("/documents", files={"file": ("empty.pdf", b"", "application/pdf")})
    assert r.status_code == 400
