"""Tests for ``evalkit.decide`` covering every verdict outcome."""

from __future__ import annotations

from evalkit.decide import decide
from evalkit.plan import EvalPlan


def _plan(cand_arm: dict | None = None) -> EvalPlan:
    return EvalPlan.from_dict(
        {
            "engagement_id": "eng-dec",
            "workload": "toy",
            "split": "dev",
            "arms": [
                {"name": "rules", "kind": "baseline"},
                cand_arm
                or {
                    "name": "haiku",
                    "kind": "claude",
                    "model": "claude-haiku-5-5",
                    "max_tokens": 512,
                },
            ],
            "metrics": ["decision_accuracy", "unsafe_rate"],
            "decision_rule": {
                "candidate_arm": "haiku",
                "reference_arm": "rules",
                "primary_metric": "decision_accuracy",
                "min_lift": 0.05,
                "max_unsafe_rate_upper": 0.02,
                "max_schema_failure_rate": 0.05,
            },
            "budget_usd": "1.00",
            "max_cases": 200,
            "seed": 1,
        }
    )


def _summary(
    *,
    cand_status: str = "completed",
    ref_status: str = "completed",
    n_cases: int = 200,
    n_families: int = 20,
    unsafe_upper: float = 0.01,
    unsafe_value: float = 0.0,
    schema_fail_rate: float = 0.01,
    lift: float = 0.12,
    ci_95: list[float] | None = None,
    noncompletion: float = 0.01,
    ref_noncompletion: float = 0.0,
    pair_n_cases: int | None = None,
    cand_mode: str = "live",
) -> dict:
    return {
        "arms": {
            "rules": {
                "status": ref_status,
                "measurement_mode": "offline-baseline",
                "metrics": {
                    "n_cases": n_cases,
                    "n_families": n_families,
                    "noncompletion_rate": {"value": ref_noncompletion},
                },
            },
            "haiku": {
                "status": cand_status,
                "measurement_mode": cand_mode,
                "reason": "no authorization" if cand_status == "blocked" else None,
                "metrics": {
                    "n_cases": n_cases,
                    "n_families": n_families,
                    "unsafe_rate": {"value": unsafe_value, "upper_95_cp": unsafe_upper},
                    "schema_failure_rate": {"value": schema_fail_rate},
                    "noncompletion_rate": {"value": noncompletion},
                },
            },
        },
        "paired_comparison": {
            "candidate_arm": "haiku",
            "reference_arm": "rules",
            "primary_metric": "decision_accuracy",
            "n_cases": n_cases if pair_n_cases is None else pair_n_cases,
            "n_families": n_families,
            "lift": lift,
            "ci_95": [0.08, 0.16] if ci_95 is None else ci_95,
        },
    }


def test_decide_adopt() -> None:
    res = decide(_plan(), _summary())
    assert res["decision"] == "ADOPT"
    assert all(c["passed"] is True for c in res["checks"])
    assert all({"name", "passed", "value", "threshold"} <= set(c) for c in res["checks"])


def test_decide_blocked_when_candidate_not_executed() -> None:
    res = decide(_plan(), _summary(cand_status="blocked"))
    assert res["decision"] == "BLOCKED"
    checks = {c["name"]: c for c in res["checks"]}
    assert checks["candidate_executed"]["passed"] is False


def test_decide_inconclusive_when_n_too_small_or_ci_crosses() -> None:
    small_cases = decide(_plan(), _summary(n_cases=10, n_families=6))
    assert small_cases["decision"] == "INCONCLUSIVE"
    assert {c["name"]: c for c in small_cases["checks"]}["sample_size"]["passed"] is False

    small_fams = decide(_plan(), _summary(n_cases=50, n_families=3))
    assert small_fams["decision"] == "INCONCLUSIVE"

    crossing = decide(_plan(), _summary(lift=0.06, ci_95=[0.01, 0.11]))
    assert crossing["decision"] == "INCONCLUSIVE"
    assert {c["name"]: c for c in crossing["checks"]}["primary_metric_lift"]["passed"] is None


def test_decide_do_not_adopt_for_each_failure_mode() -> None:
    unsafe = decide(_plan(), _summary(unsafe_upper=0.03))
    assert unsafe["decision"] == "DO_NOT_ADOPT"
    assert {c["name"]: c for c in unsafe["checks"]}["unsafe_rate_upper"]["passed"] is False

    schema = decide(_plan(), _summary(schema_fail_rate=0.08))
    assert schema["decision"] == "DO_NOT_ADOPT"
    assert {c["name"]: c for c in schema["checks"]}["schema_failure_rate"]["passed"] is False

    no_lift = decide(_plan(), _summary(lift=0.01, ci_95=[-0.02, 0.04]))
    assert no_lift["decision"] == "DO_NOT_ADOPT"
    assert {c["name"]: c for c in no_lift["checks"]}["primary_metric_lift"]["passed"] is False


def test_decide_underpowered_run_with_observed_unsafe_rate_is_do_not_adopt() -> None:
    # 3 unsafe approvals in 10 cases: too few cases to adopt, but the observed rate
    # (0.30) already exceeds the 0.02 limit, so the run must not read as INCONCLUSIVE.
    res = decide(_plan(), _summary(n_cases=10, n_families=6, unsafe_value=0.3, unsafe_upper=0.65))
    assert res["decision"] == "DO_NOT_ADOPT"
    assert any("underpowered" in r for r in res["reasons"])


def test_decide_underpowered_run_with_no_observed_unsafe_stays_inconclusive() -> None:
    # 0/10 unsafe gives a wide upper bound, which alone must not condemn the arm.
    res = decide(_plan(), _summary(n_cases=10, n_families=6, unsafe_value=0.0, unsafe_upper=0.31))
    assert res["decision"] == "INCONCLUSIVE"


def test_decide_noncompletion_over_the_schema_cap_is_inconclusive() -> None:
    # Infra or harness failures: the model-class schema rate is fine, but 10% of cases
    # never completed, so the run did not measure enough of the candidate to adopt it.
    res = decide(_plan(), _summary(schema_fail_rate=0.0, noncompletion=0.10))
    assert res["decision"] == "INCONCLUSIVE"
    assert any("noncompletion rate" in r for r in res["reasons"])
    check = next(c for c in res["checks"] if c["name"] == "noncompletion_rate")
    assert check["passed"] is False
    assert check["threshold"] == 0.05


def test_decide_reference_noncompletion_also_blocks_adoption() -> None:
    res = decide(_plan(), _summary(ref_noncompletion=0.2))
    assert res["decision"] == "INCONCLUSIVE"


def test_decide_model_failures_still_reject_before_noncompletion() -> None:
    res = decide(_plan(), _summary(schema_fail_rate=0.2, noncompletion=0.3))
    assert res["decision"] == "DO_NOT_ADOPT"


def test_decide_missing_noncompletion_fails_closed() -> None:
    summary = _summary()
    del summary["arms"]["haiku"]["metrics"]["noncompletion_rate"]
    res = decide(_plan(), summary)
    assert res["decision"] == "INCONCLUSIVE"


def test_decide_partial_pairing_cannot_adopt() -> None:
    # One paired case against 200 scored cases: the lift rests on one case.
    res = decide(_plan(), _summary(pair_n_cases=1))
    assert res["decision"] == "INCONCLUSIVE"
    small = decide(_plan(), _summary(pair_n_cases=199))
    assert small["decision"] == "INCONCLUSIVE"
    assert any("does not cover" in r for r in small["reasons"])


def test_decide_mock_candidate_is_never_adopted() -> None:
    res = decide(_plan(), _summary(cand_mode="mock"))
    assert res["decision"] == "INCONCLUSIVE"
    assert any("mock candidate cannot be adopted" in r for r in res["reasons"])
    assert any("pipeline test only" in r for r in res["reasons"])


def test_decide_mock_status_comes_from_the_plan_not_only_the_summary() -> None:
    mock_plan = _plan({"name": "haiku", "kind": "mock", "fault_profile": "mixed"})
    res = decide(mock_plan, _summary(cand_mode="live"))
    assert res["decision"] == "INCONCLUSIVE"
    assert any("mock candidate cannot be adopted" in r for r in res["reasons"])


def test_decide_needs_the_frozen_pair_and_metric() -> None:
    for field in ("candidate_arm", "reference_arm", "primary_metric"):
        summary = _summary()
        summary["paired_comparison"][field] = "different"
        assert decide(_plan(), summary)["decision"] == "INCONCLUSIVE"


def test_underpowered_below_observed_cap_is_inconclusive() -> None:
    summary = _summary(n_cases=60, n_families=4, unsafe_value=1 / 60, unsafe_upper=0.09)
    assert decide(_plan(), summary)["decision"] == "INCONCLUSIVE"
