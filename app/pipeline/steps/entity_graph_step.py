"""Entity-graph step — resolve entities + canonicalize predicates onto real cards.

Closes integration gaps #1 and #2:
  #1 — apply ``entity_id`` (Entity Resolver) + ``predicate_canonical`` (Vocabulary
       Agent) onto the actually-extracted cards (previously done via fixtures).
  #2 — auto-tag TOTAL/PART + ``part_of`` (conservative heuristic) so the Arithmetic
       Validator runs on real data.

A generic PRIMARY entity is seeded with the bare reference forms ("the Company",
"the Bank", "the Group", …) so co-references resolve correctly WITHOUT hardcoding any
document-specific name (domain-general).
"""

from __future__ import annotations

from app.entity_graph.entity_resolver import EntityRegistry, EntityResolver
from app.entity_graph.total_part_tagger import tag_totals_and_parts
from app.entity_graph.vocabulary_agent import PredicateRegistry, VocabularyAgent
from app.models.claims import ClaimCard
from app.pipeline.base import PipelineStep, StepResult
from app.pipeline.context import PipelineContext
from app.pipeline.state import StepName

# Bare references that, by convention, denote the document's primary reporting entity.
BARE_PRIMARY_NAMES = [
    "the Company",
    "the Bank",
    "the Group",
    "the Issuer",
    "the Corporation",
    "the Organisation",
]


class EntityGraphStep(PipelineStep):
    name = StepName.ENTITY_GRAPH

    def execute(self, ctx: PipelineContext) -> StepResult:
        ext = ctx.require_step_output(StepName.EXTRACT.value)
        cards: list[ClaimCard] = []
        relations: list[dict] = []
        for sec in ext["sections"]:
            cards.extend(ClaimCard(**cd) for cd in sec["claims"])
            relations.extend(sec["relations"])

        # Seed a generic primary entity so "the Bank"/"the Company"/… co-refer to it.
        registry = EntityRegistry()
        registry.seed_primary(BARE_PRIMARY_NAMES[0], enum="PRIMARY_ENTITY")
        primary_id = next(iter(registry.entities))
        for alias in BARE_PRIMARY_NAMES[1:]:
            registry.add_surface(alias, primary_id)

        preds = PredicateRegistry()
        resolver = EntityResolver(
            llm=ctx.agent_llm("entity_resolver"), model=ctx.settings.groq_model_reasoning
        )
        vocab = VocabularyAgent(
            llm=ctx.agent_llm("vocabulary"), model=ctx.settings.groq_model_reasoning
        )

        for c in cards:
            if not (c.subject_raw or "").strip() or not (c.predicate_raw or "").strip():
                continue
            c.entity_id = resolver.resolve(c, registry).entity_id
            c.predicate_canonical = vocab.canonicalize_card(c, preds).enum

        groups = tag_totals_and_parts(cards)

        return StepResult(
            output={
                "entities": registry.to_dict(),
                "predicates": preds.to_dict(),
                "cards": [c.to_dict() for c in cards],
                "relations": relations,
            },
            metrics={
                "entities": len(registry.entities),
                "predicates": len(preds.predicates),
                "cards": len(cards),
                "total_part_groups": groups,
            },
        )
