# Folio — Multi-Agent Long-Document Intelligence

Folio ingests a 500+ page scanned document and answers four query types over it —
**summarization**, **comparison** across distant sections, **extraction** of
entities/risks/decisions, and **contradiction detection**. It's aimed at high-stakes
document review (audit, financial filings, contracts); the reference document is a
341-page bank annual report.

**Principles:** open-source models only (Groq-hosted Llama / `gpt-oss`), ≤128K tokens
per call, and **no RAG** — no vectors, no embeddings, no similarity search. "Semantic"
grouping lives in the **Entity Resolver** + **Vocabulary Agent**, not an embedding
space. The flagship is a **contradiction engine** where *code* generates suspect
candidates and the *LLM only adjudicates* — it never open-scans 500 pages.

---

## Screenshots

<!-- TODO: drop PNGs into docs/screenshots/ and they'll render here -->

| Documents + step progress | A query answer |
|---|---|
| !<img width="1339" height="760" alt="image" src="https://github.com/user-attachments/assets/64cc0340-d038-41bd-aae9-c1b0bb2841e7" />
| ! <img width="1339" height="760" alt="image" src="https://github.com/user-attachments/assets/70d33b9f-1c7e-4e0e-92c5-831098a0ca95" />
| <img width="898" height="896" alt="image" src="https://github.com/user-attachments/assets/e6e748ab-25a7-4be1-9657-c4926eed7a5e" />
|  <img width="1205" height="768" alt="image" src="https://github.com/user-attachments/assets/f36658ab-5f84-4f2f-91a3-5c92b6d6e416" /> | 





_Captured runs to add:_


---

## Architecture

One-time **ingestion** turns the document into durable structures in Postgres; **query
time** answers cheaply from them.

```mermaid
flowchart LR
  subgraph INGEST["Ingestion (offline, once — a DAG of PipelineSteps)"]
    direction LR
    ocr[ocr] --> cleanup[cleanup] --> markdown["markdown<br/>(Marker)"] --> segment[segment] --> extract["extract<br/>(Local Agent)"] --> eg["entity_graph<br/>(Resolver + Vocabulary)"]
    eg --> contra["contradiction<br/>(code candidates → Judge)"]
    eg --> digest["digest<br/>(summary tree)"]
    eg --> dmap["document_map<br/>(symbolic index)"]
  end

  subgraph QUERY["Query (online)"]
    direction LR
    q([user query]) --> router{Router}
    router -->|DIGEST| synth[Synthesizer]
    router -->|MAP_SECTIONS| synth
    router -->|CONTRADICTION| synth
    synth --> ans([answer + citations])
  end

  contra & digest & dmap -.-> router
```

**Layered backend** (Route → Controller → Service → Repository):

```mermaid
flowchart TD
  HTTP[HTTP request] --> R[Route<br/>app/api/routes]
  R --> C[Controller<br/>validate · DTO map · HTTP]
  C --> S[Service<br/>use cases / orchestration]
  S --> Repo[Repository<br/>SQLAlchemy only]
  Repo --> PG[(Postgres)]
  S --> ST[Storage<br/>raw PDF]
  S --> Q[[Queue<br/>triggers steps]]
  Q --> WK[PipelineStep runner<br/>idempotent worker]
  WK --> Repo
```

**Deployable units** (one codebase, split by resource profile — the Command pattern
makes any step independently deployable):

| service | steps | profile |
|---|---|---|
| `api-gateway` | upload · status · query | online, low-latency |
| `orchestrator` | runs any step (combined coordinator) | coordination |
| `ingest-worker` | ocr · markdown (Marker) | CPU/GPU-heavy |
| `llm-worker` | cleanup · extract · entity_graph · contradiction · digest | rate-limited |
| `code-worker` | segment · document_map | fast, cheap |

For local dev a **single combined process** serves everything (api + step runner) with
the in-process HTTP queue.

---

## Agents & components

| Stage | Component | What it does |
|---|---|---|
| ocr | OCR Agent | hybrid text-layer + Tesseract fallback per page |
| cleanup | Cleanup Agent | conservative OCR repair (skips clean pages), audit log |
| markdown | Markdown Converter | Marker → headings + tables (cached) |
| segment | Segmenter | heading/table-safe split, overlap, page provenance |
| extract | Local Agent | per-section claim cards + relations + summary (tool-calling) |
| entity_graph | Entity Resolver + Vocabulary Agent | `entity_id` + `predicate_canonical` onto cards; TOTAL/PART tagging |
| contradiction | Bucket/Arithmetic/Ordering + Judge + Report | code candidates → 5-way LLM verdict → confirmed + benign |
| digest | Digest Tree Builder | bottom-up summary tree (root answers global queries) |
| document_map | Document Map Builder | symbolic per-section index for routing |
| query | Router → Synthesizer | route to evidence, synthesize cited answer |

**Models:** reasoning agents → `openai/gpt-oss-120b`; mechanical/classification →
`llama-3.3-70b-versatile`. Multi-key Groq failover on the daily cap; retry/backoff on
per-minute limits. Every LLM call is logged to the `llm_calls` table (audit + cost).

---

## Persistence (Postgres-first)

| table | role |
|---|---|
| `documents` | state-machine root (status, current_step, page_count) |
| `pipeline_steps` | progress **and** the step's actual output (jsonb) + metrics |
| `llm_calls` | every agent call's input/output, tokens, latency, key index |

Structured/text data lives in `pipeline_steps.output`; only the **raw PDF binary** goes
to object storage (GCS in prod, local FS in dev). No vector DB, no graph DB.

---

## Run it locally

**Requirements:** Python 3.12, Node 20, Postgres, Tesseract (`tesseract-ocr`,
`poppler-utils`). Use the project venv (PEP 668 → `.venv/bin/python`).

**1. Install**
```bash
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env            # set GROQ_API_KEYS=...  (a real Groq key)
cd frontend && npm install && cd ..
```

**2. Database (Postgres)**
```bash
psql -h localhost -U postgres -c "CREATE DATABASE folio;"
# in .env:  DATABASE_URL=postgresql+psycopg://postgres:<pw>@localhost:5432/folio
.venv/bin/python -m alembic upgrade head
```

**3. Backend** — one combined process serves the API *and* runs pipeline steps:
```bash
QUEUE_BACKEND=http WORKER_BASE_URL=http://localhost:8000 \
  .venv/bin/python -m uvicorn app.api.app:app --host 0.0.0.0 --port 8000
```
(or just `uvicorn app.api.app:app --port 8000` if `.env` already sets `QUEUE_BACKEND=http`
and `WORKER_BASE_URL`.) Swagger: http://localhost:8000/docs

**4. Frontend**
```bash
cd frontend && npm run dev          # http://localhost:5173  (talks to :8000)
```

Open the UI → upload a PDF → watch each step → inspect results → once **ingested**, ask
questions.

**Tip — test on a small slice first** (Marker is CPU-slow on the first run):
```bash
.venv/bin/python -c "import fitz; d=fitz.open('public/ICICI Bank Report.pdf'); o=fitz.open(); o.insert_pdf(d, from_page=0, to_page=5); o.save('public/sample.pdf'); print('wrote public/sample.pdf')"
```

**Tests** (offline, zero infra — sqlite + mock LLM + inline queue):
```bash
.venv/bin/python -m pytest -q
```

**Docker (full 5-service stack + Postgres):**
```bash
GROQ_API_KEYS=key1,key2 docker compose up --build
```

> ⚠️ Marker downloads models on first run and is CPU-slow; **`entity_graph`** is the
> slow LLM step on the **free Groq tier** (TPM rate-limits → backoff). Use a paid tier
> or a lighter `GROQ_MODEL_REASONING` for large documents.

---

## API

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/documents` | upload a PDF; starts ingestion |
| `GET` | `/documents` | list all documents |
| `GET` | `/documents/{id}` · `/{id}/status` | document + per-step progress |
| `GET` | `/documents/{id}/steps/{step}` | a single step's output (the result) |
| `GET` | `/documents/{id}/contradictions` | stored contradiction report |
| `POST` | `/documents/{id}/query` | answer a query (routed + cited) |
| `POST` | `/internal/steps/{step}` | worker callback (queue target) |

---

## Configuration (`.env`)

| var | meaning |
|---|---|
| `GROQ_API_KEYS` | comma-separated keys (daily-cap failover) |
| `DATABASE_URL` | Postgres URL (sqlite fallback if unset) |
| `STORAGE_BACKEND` | `local` \| `gcs` \| `s3` |
| `QUEUE_BACKEND` | `inline` \| `http` \| `celery` \| `cloud_tasks` |
| `GROQ_MODEL_REASONING` | reasoning model (default `openai/gpt-oss-120b`) |

---

## Project layout

```
app/
  api/        routes/ controllers/ schemas/ deps.py app.py
  services/   document / orchestrator / query / contradiction
  repositories/ document / pipeline_step / llm_call
  pipeline/   base.py context.py state.py runner.py steps/
  agents/     base_agent.py
  ingestion/ entity_graph/ contradiction/ query/   (the verified components)
  llm/        base.py providers/ registry.py factory.py logging_provider.py
  storage/    base.py gcs.py local.py factory.py
  queue/      base.py cloud_tasks.py celery_queue.py http_queue.py inline.py factory.py
  db/         engine.py models.py migrations/ (alembic)
  models/     claims.py contradictions.py
workers/      api · orchestrator · ingest_worker · llm_worker · code_worker
frontend/     React + Vite + Tailwind + shadcn UI
tests/        offline unit + integration tests
```

---

## Design notes

- **No-RAG, strict** — entity merging = acronym-validated regex + LLM resolver;
  predicate grouping = Vocabulary Agent. No embeddings.
- **Tool-calling, fail-loud** — agents call a tool; permissive arg types + coercion for
  open-source-model quirks.
- **Idempotent, resumable pipeline** — at-least-once safe; `extract` checkpoints per
  section; enqueue-after-commit so the synchronous backend can't clobber state.
- **Contradiction report = confirmed + benign-with-explanation** — explained negatives
  prove grounded reasoning, not a noise generator.

<!-- TODO: add a "Results / evaluation" section once you've captured runs on the full document -->
