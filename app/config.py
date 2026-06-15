"""Central configuration, loaded from environment / .env.

Keeps secrets (the Groq key) out of source. Everything reads settings from here
rather than touching os.environ directly, so the backend is swappable in one place.

`Settings` is an immutable value object; `get_settings()` is the singleton accessor
(memoized via lru_cache) — one instance for the whole process, per the design's
Singleton choice. Call `get_settings.cache_clear()` in tests that mutate the env.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the project root regardless of where a script is invoked.
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

PROJECT_ROOT = _PROJECT_ROOT


@dataclass(frozen=True)
class Settings:
    # --- LLM ---
    llm_backend: str               # "groq" | "mock"
    groq_api_keys: tuple[str, ...]  # one or more keys; failover in order on exhaustion
    groq_model: str                # default model (mechanical/classification tasks)
    groq_model_fast: str           # cheap/fast model for trivial high-volume tasks
    groq_model_reasoning: str      # strong reasoner for reasoning-heavy agents
    groq_reasoning_effort: str     # "low"|"medium"|"high" for gpt-oss chain-of-thought

    # --- Persistence ---
    database_url: str              # SQLAlchemy URL; Postgres in prod, sqlite for dev/tests
    llm_call_max_body_bytes: int   # cap on stored request/response jsonb (§15.3)

    # --- Storage (raw PDF binary only) ---
    storage_backend: str           # "gcs" | "local" | "s3"
    gcs_bucket: str
    local_storage_dir: str         # used when storage_backend == "local"

    # --- Queue (triggers pipeline steps) ---
    queue_backend: str             # "cloud_tasks" | "celery" | "redis" | "inline"
    worker_base_url: str           # default base URL the queue calls back into
    step_worker_urls: dict         # optional per-step base URL overrides (5-service split)
    gcp_project: str
    gcp_location: str
    cloud_tasks_queue: str
    cloud_tasks_service_account_email: str

    # --- Ingestion tuning ---
    target_tokens: int             # extraction chunk target size (§15.8)


def _parse_keys() -> tuple[str, ...]:
    """Read keys from GROQ_API_KEYS (comma-separated) or GROQ_API_KEY (single)."""
    multi = os.getenv("GROQ_API_KEYS", "")
    keys = [k.strip() for k in multi.split(",") if k.strip()]
    if not keys:
        single = os.getenv("GROQ_API_KEY")
        if single:
            keys = [single.strip()]
    return tuple(keys)


def _default_database_url() -> str:
    """Postgres in prod; a local sqlite file as a zero-setup dev/test default."""
    return os.getenv("DATABASE_URL") or f"sqlite:///{_PROJECT_ROOT / 'dev.db'}"


def _parse_json_dict(env_name: str) -> dict:
    """Parse a JSON object from an env var; {} if unset/invalid."""
    import json

    raw = os.getenv(env_name, "")
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except json.JSONDecodeError:
        return {}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        # LLM
        llm_backend=os.getenv("LLM_BACKEND", "groq").lower(),
        groq_api_keys=_parse_keys(),
        groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        groq_model_fast=os.getenv("GROQ_MODEL_FAST", "llama-3.1-8b-instant"),
        groq_model_reasoning=os.getenv("GROQ_MODEL_REASONING", "openai/gpt-oss-120b"),
        groq_reasoning_effort=os.getenv("GROQ_REASONING_EFFORT", "low"),
        # Persistence
        database_url=_default_database_url(),
        llm_call_max_body_bytes=int(os.getenv("LLM_CALL_MAX_BODY_BYTES", "50000")),
        # Storage
        storage_backend=os.getenv("STORAGE_BACKEND", "local").lower(),
        gcs_bucket=os.getenv("GCS_BUCKET", "mae"),
        local_storage_dir=os.getenv("LOCAL_STORAGE_DIR", str(_PROJECT_ROOT / "storage")),
        # Queue
        queue_backend=os.getenv("QUEUE_BACKEND", "inline").lower(),
        worker_base_url=os.getenv("WORKER_BASE_URL", "http://localhost:8000"),
        step_worker_urls=_parse_json_dict("STEP_WORKER_URLS"),
        gcp_project=os.getenv("GCP_PROJECT", ""),
        gcp_location=os.getenv("GCP_LOCATION", "us-central1"),
        cloud_tasks_queue=os.getenv("CLOUD_TASKS_QUEUE", "pipeline"),
        cloud_tasks_service_account_email=os.getenv("CLOUD_TASKS_SA_EMAIL", ""),
        # Ingestion
        target_tokens=int(os.getenv("TARGET_TOKENS", "8000")),
    )
