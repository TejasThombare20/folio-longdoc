"""QueryService — answer a query against an ingested document.

Reloads the needed ``pipeline_steps.output`` from Postgres per query (§15.6), rebuilds
the query-side artifacts (digest tree, document map, sections, resolved cards/relations),
and drives the existing ``QueryEngine`` (router → evidence → synthesizer). Every model
call is logged to ``llm_calls`` under a synthetic ``query`` step.
"""

from __future__ import annotations

import uuid
from typing import Optional, Union

from sqlalchemy.orm import Session

from app.config import get_settings
from app.ingestion.segmenter import Section
from app.llm.base import LLMProvider
from app.llm.factory import get_llm
from app.llm.logging_provider import LoggingLLMProvider
from app.models.claims import ClaimCard, OrderingRelation
from app.contradiction.judge_agent import JudgeAgent
from app.query.digest_tree import DigestNode, DigestTree
from app.query.document_map import DocumentMap
from app.query.query_engine import QueryEngine, QueryResult
from app.query.router import QueryRouter
from app.query.synthesizer import Synthesizer
from app.repositories import LLMCallRepository, PipelineStepRepository
from app.repositories.document_repo import DocumentRepository

UUIDish = Union[str, uuid.UUID]


class DocumentNotReady(RuntimeError):
    pass


class QueryService:
    def __init__(self, session: Session, llm: Optional[LLMProvider] = None):
        self._session = session
        self._steps = PipelineStepRepository(session)
        self._docs = DocumentRepository(session)
        self._llm_calls = LLMCallRepository(session)
        self._settings = get_settings()
        self._llm = llm or get_llm()

    def _agent_llm(self, document_id: uuid.UUID, agent: str) -> LLMProvider:
        return LoggingLLMProvider(
            self._llm, self._llm_calls,
            document_id=document_id, step_name="query", agent=agent,
            provider_name=self._settings.llm_backend,
        )

    def answer(self, document_id: UUIDish, query: str) -> QueryResult:
        did = document_id if isinstance(document_id, uuid.UUID) else uuid.UUID(str(document_id))
        doc = self._docs.get(did)
        if doc is None:
            raise LookupError(str(did))
        if doc.status != "ingested":
            raise DocumentNotReady(f"document status is {doc.status!r}; queries need 'ingested'")

        engine = self._build_engine(did)
        return engine.answer(query)

    def _build_engine(self, did: uuid.UUID) -> QueryEngine:
        seg = self._require(did, "segment")
        eg = self._require(did, "entity_graph")
        digest_out = self._output(did, "digest") or {}
        docmap_out = self._output(did, "document_map") or {"entries": []}

        sections = {d["section_id"]: Section(**d) for d in seg["sections"]}
        cards = [ClaimCard(**c) for c in eg.get("cards", [])]
        relations = [OrderingRelation(**r) for r in eg.get("relations", [])]
        digest = self._digest_tree(digest_out)
        document_map = DocumentMap.from_dict(docmap_out)

        return QueryEngine(
            router=QueryRouter(llm=self._agent_llm(did, "router"), model=self._settings.groq_model),
            synthesizer=Synthesizer(llm=self._agent_llm(did, "synthesizer")),
            digest_tree=digest,
            document_map=document_map,
            sections=sections,
            cards=cards,
            relations=relations,
            judge=JudgeAgent(llm=self._agent_llm(did, "judge"),
                             model=self._settings.groq_model_reasoning),
        )

    @staticmethod
    def _digest_tree(digest_out: dict) -> DigestTree:
        if digest_out.get("root_id") and digest_out.get("nodes"):
            return DigestTree.from_dict(digest_out)
        # No digest available → a minimal placeholder so the engine can still route.
        root = DigestNode(id="ROOT", level=0, summary="(no document digest available)")
        return DigestTree(nodes={"ROOT": root}, root_id="ROOT")

    def _output(self, did: uuid.UUID, step_name: str) -> Optional[dict]:
        row = self._steps.get(did, step_name)
        return row.output if row else None

    def _require(self, did: uuid.UUID, step_name: str) -> dict:
        out = self._output(did, step_name)
        if out is None:
            raise DocumentNotReady(f"missing {step_name!r} output for document {did}")
        return out
