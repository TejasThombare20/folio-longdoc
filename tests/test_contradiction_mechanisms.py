"""Deterministic unit tests for the three code mechanisms — NO LLM, NO network.

These are the highest-value proof in the system: the contradiction-finding core is
pure code, so it passes or fails with certainty. Run:

    .venv/bin/python -m pytest tests/test_contradiction_mechanisms.py -v
    (or)  .venv/bin/python tests/test_contradiction_mechanisms.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.claims import ClaimCard, OrderingRelation
from app.contradiction.bucket_grouper import BucketGrouper
from app.contradiction.arithmetic_validator import ArithmeticValidator
from app.contradiction.ordering_graph import OrderingGraph
from app.contradiction.candidate_pool import CandidatePool


def _card(eid, pred, value, unit=None, quals=None, tags=None, part_of=None, sub="x"):
    return ClaimCard(
        subject_raw=sub, predicate_raw=pred, value=value, unit=unit,
        qualifiers=quals or {}, raw_sentence=f"{sub} {pred} {value}", provenance="S?",
        entity_id=eid, predicate_canonical=pred, tags=tags or [], part_of=part_of,
    )


# --------------------------------------------------------------------------

def test_bucket_plain_mismatch():
    cards = [
        _card("E1", "CAR", 16.33, "%", {"date": "2024-03-31"}),
        _card("E1", "CAR", 15.00, "%", {"date": "2024-03-31"}),
    ]
    cands = BucketGrouper().find_candidates(cards)
    assert len(cands) == 1
    assert cands[0].detail["subtype"] == "plain_mismatch"
    print("  [bucket] plain_mismatch detected ✓")


def test_bucket_check_qualifiers():
    cards = [
        _card("E1", "AMC_RATE", 12, "%", {"fy": "2023"}),
        _card("E1", "AMC_RATE", 15, "%", {"fy": "2024"}),
    ]
    cands = BucketGrouper().find_candidates(cards)
    assert len(cands) == 1
    assert cands[0].detail["subtype"] == "check_qualifiers"
    print("  [bucket] check_qualifiers (differing qualifiers) detected ✓")


def test_bucket_skips_identical_and_singletons():
    cards = [
        _card("E2", "WARRANTY", 90),       # identical values -> skip
        _card("E2", "WARRANTY", 90),
        _card("E3", "LONE", 5),            # singleton -> skip
    ]
    cands = BucketGrouper().find_candidates(cards)
    assert cands == []
    print("  [bucket] identical-value bucket and singleton correctly skipped ✓")


def test_arithmetic_mismatch():
    cards = [
        _card("E1", "TOTAL_FEE", 9_000_000, tags=["TOTAL"], part_of="G1", sub="Total"),
        _card("E1", "FEE_PART", 2_000_000, tags=["PART"], part_of="G1", sub="M1"),
        _card("E1", "FEE_PART", 2_500_000, tags=["PART"], part_of="G1", sub="M2"),
        _card("E1", "FEE_PART", 3_000_000, tags=["PART"], part_of="G1", sub="M3"),
        _card("E1", "FEE_PART", 2_000_000, tags=["PART"], part_of="G1", sub="M4"),
    ]
    cands = ArithmeticValidator().find_candidates(cards)
    assert len(cands) == 1
    assert cands[0].detail["delta"] == -500_000  # 9.0M stated vs 9.5M parts
    assert cands[0].status.value == "pre_confirmed"
    print(f"  [arithmetic] mismatch delta={cands[0].detail['delta']:+} pre-confirmed ✓")


def test_arithmetic_consistent_skipped():
    cards = [
        _card("E1", "TOTAL", 100, tags=["TOTAL"], part_of="G2", sub="T"),
        _card("E1", "PART", 60, tags=["PART"], part_of="G2", sub="a"),
        _card("E1", "PART", 40, tags=["PART"], part_of="G2", sub="b"),
    ]
    assert ArithmeticValidator().find_candidates(cards) == []
    print("  [arithmetic] consistent total (60+40=100) correctly skipped ✓")


def test_ordering_cycle():
    rels = [
        OrderingRelation("BEFORE", "Data Migration", "UAT", "S04"),
        OrderingRelation("BEFORE", "UAT", "Go-Live", "S05"),
        OrderingRelation("BEFORE", "Go-Live", "Data Migration", "S10"),
    ]
    cands = OrderingGraph().find_candidates(rels)
    assert len(cands) == 1
    assert cands[0].status.value == "pre_confirmed"
    print(f"  [ordering] cycle detected: {cands[0].detail['cycle']} ✓")


def test_ordering_no_cycle():
    rels = [
        OrderingRelation("BEFORE", "A", "B", "S1"),
        OrderingRelation("BEFORE", "B", "C", "S2"),
    ]
    assert OrderingGraph().find_candidates(rels) == []
    print("  [ordering] acyclic chain -> no false cycle ✓")


def test_candidate_pool_merges_all():
    cards = [
        _card("E1", "CAR", 16.33, "%", {"date": "2024"}),
        _card("E1", "CAR", 15.00, "%", {"date": "2024"}),
        _card("E1", "TOTAL_FEE", 9_000_000, tags=["TOTAL"], part_of="G1", sub="Total"),
        _card("E1", "FEE_PART", 5_000_000, tags=["PART"], part_of="G1", sub="M1"),
        _card("E1", "FEE_PART", 3_000_000, tags=["PART"], part_of="G1", sub="M2"),
    ]
    rels = [
        OrderingRelation("BEFORE", "A", "B", "S1"),
        OrderingRelation("BEFORE", "B", "A", "S2"),
    ]
    pool = CandidatePool().build(cards, rels)
    kinds = sorted({c.kind.value for c in pool})
    assert kinds == ["arithmetic", "bucket_mismatch", "ordering_cycle"]
    assert [c.id for c in pool] == [f"K{i}" for i in range(1, len(pool) + 1)]
    print(f"  [pool] merged {len(pool)} candidates from all 3 mechanisms ✓")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    print("=" * 60)
    for fn in fns:
        fn()
    print("=" * 60)
    print(f"ALL {len(fns)} DETERMINISTIC TESTS PASSED ✓ (zero API calls)")
