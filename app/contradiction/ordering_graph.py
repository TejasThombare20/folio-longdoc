"""Ordering Graph + Cycle Detection (3.12) — pure code.

Detect transitive ordering contradictions — orderings that are each individually
fine but jointly impossible. Builds a directed graph (edge = "must happen before")
from all ordering relations and runs DFS; reaching a node already on the current
path means a cycle exists and the ordering cannot be satisfied.

This is a contradiction class that NO pairwise method can find: no two of the
relations disagree on their own — only holding all of them at once as a graph
reveals the impossibility. Pre-confirmed (the cycle is a proof).
"""

from __future__ import annotations

from collections import defaultdict
from typing import Optional

from app.models.claims import OrderingRelation
from app.models.contradictions import Candidate, CandidateKind, CandidateStatus


def _norm(node: str) -> str:
    return node.strip().lower()


class OrderingGraph:
    def find_candidates(self, relations: list[OrderingRelation]) -> list[Candidate]:
        # adjacency: from -> list of (to, relation)
        adj: dict[str, list[tuple[str, OrderingRelation]]] = defaultdict(list)
        label: dict[str, str] = {}  # normalized -> display name
        for r in relations:
            f, t = _norm(r.from_event), _norm(r.to_event)
            if not f or not t:
                continue
            adj[f].append((t, r))
            label.setdefault(f, r.from_event)
            label.setdefault(t, r.to_event)

        cycles = self._find_cycles(adj)

        candidates: list[Candidate] = []
        for i, (path, rels) in enumerate(cycles, start=1):
            pretty = " -> ".join(label.get(n, n) for n in path)
            candidates.append(Candidate(
                id=f"O{i}",
                kind=CandidateKind.ORDERING_CYCLE,
                status=CandidateStatus.PRE_CONFIRMED,
                summary=f"Ordering cycle (impossible): {pretty}",
                relations=rels,
                detail={
                    "cycle": [label.get(n, n) for n in path],
                    "sources": [r.provenance for r in rels],
                },
            ))
        return candidates

    def _find_cycles(self, adj) -> list[tuple[list[str], list[OrderingRelation]]]:
        """Return distinct cycles as (node_path, relations_on_path)."""
        WHITE, GRAY, BLACK = 0, 1, 2
        color: dict[str, int] = defaultdict(lambda: WHITE)
        stack: list[str] = []
        stack_edges: list[OrderingRelation] = []
        found: list[tuple[list[str], list[OrderingRelation]]] = []
        seen_signatures: set[frozenset] = set()

        def dfs(u: str):
            color[u] = GRAY
            stack.append(u)
            for v, rel in adj.get(u, []):
                if color[v] == GRAY:
                    # back-edge -> cycle from v..u plus edge u->v
                    i = stack.index(v)
                    cycle_nodes = stack[i:] + [v]
                    cycle_edges = stack_edges[i:] + [rel]
                    sig = frozenset(_n for _n in cycle_nodes)
                    if sig not in seen_signatures:
                        seen_signatures.add(sig)
                        found.append((cycle_nodes, cycle_edges))
                elif color[v] == WHITE:
                    stack_edges.append(rel)
                    dfs(v)
                    stack_edges.pop()
            stack.pop()
            color[u] = BLACK

        for node in list(adj.keys()):
            if color[node] == WHITE:
                dfs(node)
        return found
