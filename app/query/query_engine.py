"""QueryEngine — orchestrates a user query end-to-end.

    query -> Router -> (one of)
                         DIGEST        : answer from the digest tree (summaries)
                         MAP_SECTIONS  : load the hinted raw sections
                         CONTRADICTION : run the contradiction engine
                     -> Synthesizer -> grounded answer with citations

This is the query-side integration: it holds the prebuilt artifacts (digest tree,
document map, section text, resolved cards/relations) and routes each query to the
right evidence, then hands everything to the Synthesizer for the final answer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.ingestion.segmenter import Section
from app.models.claims import ClaimCard, OrderingRelation
from app.query.digest_tree import DigestTree
from app.query.document_map import DocumentMap
from app.query.router import QueryRouter, Route, RouteDecision
from app.query.synthesizer import Synthesizer, Evidence
from app.contradiction.candidate_pool import CandidatePool
from app.contradiction.judge_agent import JudgeAgent
from app.contradiction.report_agent import ReportAgent, ContradictionReport


@dataclass
class QueryResult:
    query: str
    decision: RouteDecision
    answer: str
    evidence_labels: list[str] = field(default_factory=list)
    report: Optional[ContradictionReport] = None   # set for CONTRADICTION route


class QueryEngine:
    def __init__(
        self,
        router: QueryRouter,
        synthesizer: Synthesizer,
        digest_tree: DigestTree,
        document_map: DocumentMap,
        sections: dict[str, Section],
        cards: Optional[list[ClaimCard]] = None,
        relations: Optional[list[OrderingRelation]] = None,
        judge: Optional[JudgeAgent] = None,
        max_sections: int = 5,
    ):
        self.router = router
        self.synth = synthesizer
        self.tree = digest_tree
        self.map = document_map
        self.sections = sections
        self.cards = cards or []
        self.relations = relations or []
        self.judge = judge
        self.max_sections = max_sections

    def answer(self, query: str) -> QueryResult:
        decision = self.router.route(query, self.map)

        if decision.route == Route.DIGEST:
            return self._answer_digest(query, decision)
        if decision.route == Route.MAP_SECTIONS:
            return self._answer_sections(query, decision)
        return self._answer_contradiction(query, decision)

    # ---- DIGEST ---------------------------------------------------------

    def _answer_digest(self, query: str, decision: RouteDecision) -> QueryResult:
        evidence = [Evidence("DIGEST", self.tree.root.summary)]
        # add any section-scoped summaries the router hinted at
        for sid in decision.sections_hint:
            node = self.tree.nodes.get(sid)
            if node:
                evidence.append(Evidence(sid, node.summary))
        answer = self.synth.synthesize(query, "DIGEST", evidence)
        return QueryResult(query, decision, answer, [e.label for e in evidence])

    # ---- MAP_SECTIONS ---------------------------------------------------

    def _answer_sections(self, query: str, decision: RouteDecision) -> QueryResult:
        hints = decision.sections_hint or [e.section_id for e in self.map.entries][: self.max_sections]
        evidence: list[Evidence] = []
        for sid in hints[: self.max_sections]:
            sec = self.sections.get(sid)
            if sec:
                evidence.append(Evidence(sid, sec.text))
        answer = self.synth.synthesize(query, "MAP_SECTIONS", evidence)
        return QueryResult(query, decision, answer, [e.label for e in evidence])

    # ---- CONTRADICTION --------------------------------------------------

    def _answer_contradiction(self, query: str, decision: RouteDecision) -> QueryResult:
        candidates = CandidatePool().build(self.cards, self.relations)
        judged = self.judge.judge_all(candidates) if (self.judge and candidates) else []
        report = ReportAgent().build(judged)
        evidence = [Evidence("CONTRADICTIONS", ReportAgent().render_text(report))]
        answer = self.synth.synthesize(query, "CONTRADICTION", evidence)
        return QueryResult(query, decision, answer, ["CONTRADICTIONS"], report=report)
