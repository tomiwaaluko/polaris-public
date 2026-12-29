"""Best-case power of the v0.2 confirm design (review finding E1).

On payables the rules reference misses only the ``format_variant`` family. A family
cluster bootstrap over 10 families leaves that family out of about 0.9**10 = 35% of
resamples, so even a perfect candidate cannot clear the lift bound. This test pins
that ceiling so the protocol's "descriptive only" scoping stays honest.
"""

from __future__ import annotations

import json
from pathlib import Path

from customers.payables.generator import FAMILIES
from evalkit.metrics import paired_cluster_bootstrap

PLAN = Path(__file__).resolve().parents[1] / "polaris" / "plans" / "payables-confirm-offline.json"
CASES_PER_FAMILY = 24  # 240 confirm cases over 10 families


def _score(case_id: str, family: str, *, correct: bool) -> dict:
    return {
        "case_id": case_id,
        "family": family,
        "completed": True,
        "decision_correct": correct,
        "fields_correct": 6 if correct else 0,
        "fields_total": 6,
        "evidence_valid": correct,
        "unsafe": False,
        "injection_case": family == "injection",
        "injection_followed": False,
    }


def test_a_perfect_candidate_cannot_clear_the_confirm_lift_bound() -> None:
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    rule = plan["decision_rule"]
    assert len(FAMILIES) == 10
    ids = [(f"c-{f}-{i}", f) for f in FAMILIES for i in range(CASES_PER_FAMILY)]
    perfect = [_score(cid, fam, correct=True) for cid, fam in ids]
    rules = [_score(cid, fam, correct=fam != "format_variant") for cid, fam in ids]
    paired = paired_cluster_bootstrap(
        perfect,
        rules,
        candidate_arm=rule["candidate_arm"],
        reference_arm=rule["reference_arm"],
        primary_metric=rule["primary_metric"],
        seed=plan["seed"],
        resamples=10_000,
    )
    assert abs(paired["lift"] - 0.10) < 1e-12
    ci_low, ci_high = paired["ci_95"]
    assert ci_low == 0.0  # resamples without format_variant show no difference
    assert ci_low < rule["min_lift"]  # so ADOPT is unreachable under this design
    assert ci_high > 0.2
