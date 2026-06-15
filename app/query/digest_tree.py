"""Digest Tree Builder (3.5) — bottom-up hierarchical summaries.

Merges section summaries upward (section -> chapter -> ... -> global root) until the
entire document is represented in one digest that fits a single context window.
Summarization queries are then answered in ONE call from the root (or a subtree),
without re-reading any raw section — the key to staying under 128K for global queries.

Build strategy
--------------
- Leaves are the per-section summaries (already produced by the Local Agent).
- Pack sibling summaries up to a token budget, summarize each pack into a parent
  (one LLM call per parent). Repeat level by level until a single root remains.
- Every node records the leaf section_ids it covers, so an answer can cite sections.

Domain-general: the merge prompt names no industry or document type.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from app.llm.base import LLMClient
from app.llm.factory import get_llm

CHARS_PER_TOKEN = 4


def _est_tokens(text: str) -> int:
    return max(1, len(text) // CHARS_PER_TOKEN)


@dataclass
class DigestNode:
    id: str
    level: int                       # 0 = leaf section, increasing upward
    summary: str
    heading: str = ""
    children: list[str] = field(default_factory=list)   # child node ids
    section_ids: list[str] = field(default_factory=list) # leaf sections covered

    def to_dict(self) -> dict:
        return {
            "id": self.id, "level": self.level, "heading": self.heading,
            "summary": self.summary, "children": self.children,
            "section_ids": self.section_ids,
        }


@dataclass
class DigestTree:
    nodes: dict[str, DigestNode]
    root_id: str

    @property
    def root(self) -> DigestNode:
        return self.nodes[self.root_id]

    def to_dict(self) -> dict:
        return {"root_id": self.root_id,
                "nodes": {k: v.to_dict() for k, v in self.nodes.items()}}

    @classmethod
    def from_dict(cls, d: dict) -> "DigestTree":
        nodes = {k: DigestNode(**v) for k, v in d.get("nodes", {}).items()}
        return cls(nodes=nodes, root_id=d.get("root_id"))


MERGE_SYSTEM = (
    "You merge several partial summaries (consecutive parts of one larger document) "
    "into a single concise summary. Preserve the most important facts, figures, "
    "entities, and decisions; drop repetition. Make no assumptions about the "
    "document's domain. Return only the merged summary, 4-6 sentences."
)

GLOBAL_QA_SYSTEM = (
    "You answer a question using a hierarchical digest of a document. Use only the "
    "provided digest content. If the digest lacks the detail to answer precisely, "
    "say so and suggest the question needs the raw sections. Be concise and factual."
)


class DigestTreeBuilder:
    def __init__(self, llm: Optional[LLMClient] = None, model: Optional[str] = None,
                 pack_token_budget: int = 1500):
        self.llm = llm or get_llm()
        self.model = model
        self.pack_token_budget = pack_token_budget

    def _merge(self, summaries: list[str]) -> str:
        combined = "\n\n".join(f"- {s}" for s in summaries)
        return self.llm.complete(
            f"Merge these partial summaries into one:\n\n{combined}",
            system=MERGE_SYSTEM, model=self.model, max_tokens=600,
        ).strip()

    def _pack(self, nodes: list[DigestNode]) -> list[list[DigestNode]]:
        """Group consecutive nodes until their summaries approach the token budget."""
        groups: list[list[DigestNode]] = []
        cur: list[DigestNode] = []
        cur_tok = 0
        for n in nodes:
            t = _est_tokens(n.summary)
            if cur and cur_tok + t > self.pack_token_budget:
                groups.append(cur)
                cur, cur_tok = [], 0
            cur.append(n)
            cur_tok += t
        if cur:
            groups.append(cur)
        # avoid a final lonely group when possible by merging it back
        if len(groups) > 1 and len(groups[-1]) == 1:
            groups[-2].extend(groups[-1])
            groups.pop()
        return groups

    def build(self, leaves: list[DigestNode]) -> DigestTree:
        """leaves: level-0 nodes (section_id as id, the section summary as summary)."""
        nodes: dict[str, DigestNode] = {n.id: n for n in leaves}
        if not leaves:
            raise ValueError("no leaves to build a digest from")
        if len(leaves) == 1:
            return DigestTree(nodes=nodes, root_id=leaves[0].id)

        current = list(leaves)
        level = 1
        counter = 0
        while len(current) > 1:
            parents: list[DigestNode] = []
            for group in self._pack(current):
                counter += 1
                pid = f"D{level}-{counter}"
                if len(group) == 1:
                    # carry a singleton up unchanged (no LLM call needed)
                    child = group[0]
                    parent = DigestNode(id=pid, level=level, summary=child.summary,
                                        heading=child.heading, children=[child.id],
                                        section_ids=list(child.section_ids))
                else:
                    merged = self._merge([n.summary for n in group])
                    sect_ids = [sid for n in group for sid in n.section_ids]
                    parent = DigestNode(id=pid, level=level, summary=merged,
                                        heading=f"(merge of {len(group)} nodes)",
                                        children=[n.id for n in group],
                                        section_ids=sect_ids)
                nodes[parent.id] = parent
                parents.append(parent)
            current = parents
            level += 1

        return DigestTree(nodes=nodes, root_id=current[0].id)

    # ---- query-time ------------------------------------------------------

    def answer_global(self, tree: DigestTree, question: str) -> str:
        """Answer a global/summarization question from the root digest (one call)."""
        root = tree.root
        prompt = (f"DOCUMENT DIGEST:\n{root.summary}\n\n"
                  f"QUESTION: {question}\n\nAnswer from the digest.")
        return self.llm.complete(prompt, system=GLOBAL_QA_SYSTEM,
                                 model=self.model, max_tokens=700).strip()
