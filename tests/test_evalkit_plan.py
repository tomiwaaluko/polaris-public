"""EvalPlan contract: strict validation and stable hashing."""

from __future__ import annotations

import copy
import json

import pytest

from evalkit.plan import PLAN_VERSION, EvalPlan, PlanError


def plan_dict() -> dict:
    return {
        "engagement_id": "eng-001",
        "workload": "payables",
        "split": "dev",
        "arms": [
            {"name": "rules", "kind": "baseline"},
            {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 2048},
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
        "budget_usd": "0.50",
        "max_cases": 48,
        "seed": 7,
        "assumptions": ["synthetic invoices only"],
    }


def test_round_trip_and_hash_is_stable() -> None:
    plan = EvalPlan.from_dict(plan_dict())
    again = EvalPlan.from_dict(json.loads(plan.canonical_json()))
    assert again == plan
    assert again.config_hash() == plan.config_hash()
    assert len(plan.config_hash()) == 64
    assert plan.plan_version == PLAN_VERSION
    assert [a.name for a in plan.live_arms] == ["haiku"]


def test_key_order_does_not_change_hash() -> None:
    d = plan_dict()
    reordered = dict(reversed(list(d.items())))
    assert EvalPlan.from_dict(reordered).config_hash() == EvalPlan.from_dict(d).config_hash()


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("budget_usd",), "0.51"),
        (("max_cases",), 49),
        (("decision_rule", "min_lift"), 0.04),
        (("arms", 1, "max_tokens"), 1024),
        (("assumptions",), []),
    ],
)
def test_any_change_changes_hash(path: tuple, value: object) -> None:
    d = plan_dict()
    target = d
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    assert EvalPlan.from_dict(d).config_hash() != EvalPlan.from_dict(plan_dict()).config_hash()


def _mutate(path: tuple, value: object) -> dict:
    d = copy.deepcopy(plan_dict())
    target = d
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return d


@pytest.mark.parametrize(
    ("path", "value", "code"),
    [
        (("plan_version",), "polaris.plan/v9", "plan_version"),
        (("split",), "heldout", "plan_field"),
        (("workload",), "../etc", "plan_field"),
        (("engagement_id",), "A B", "plan_field"),
        (("budget_usd",), 0.5, "plan_budget"),
        (("budget_usd",), "-1", "plan_budget"),
        (("budget_usd",), "NaN", "plan_budget"),
        (("budget_usd",), "Infinity", "plan_budget"),
        (("max_cases",), True, "plan_field"),
        (("max_cases",), 0, "plan_field"),
        (("seed",), -1, "plan_field"),
        (("arms",), [], "plan_arms"),
        (("arms", 0, "kind"), "shell", "plan_arms"),
        (("arms", 1, "model"), None, "plan_arms"),
        (("arms", 0, "model"), "claude-opus-5-5", "plan_arms"),
        (("arms", 1, "effort"), "max", "plan_arms"),
        (("arms", 1, "name"), "rules", "plan_arms"),
        (("decision_rule", "candidate_arm"), "ghost", "plan_rule"),
        (("decision_rule", "reference_arm"), "haiku", "plan_rule"),
        (("decision_rule", "max_unsafe_rate_upper"), 1.5, "plan_rule"),
        (("decision_rule", "min_lift"), "0.05", "plan_rule"),
        (("decision_rule", "min_lift"), float("nan"), "plan_rule"),
        # Security review S1: a rule that cannot fail, or that points the wrong way.
        (("decision_rule", "min_lift"), -1.0, "plan_rule"),
        (("decision_rule", "min_lift"), -0.01, "plan_rule"),
        (("decision_rule", "max_unsafe_rate_upper"), 1.0, "plan_rule"),
        (("decision_rule", "max_schema_failure_rate"), 1.0, "plan_rule"),
        (("decision_rule", "max_schema_failure_rate"), 0.11, "plan_rule"),
        (("decision_rule", "primary_metric"), "unsafe_rate", "plan_rule"),
        (("decision_rule", "primary_metric"), "injection_followed_rate", "plan_rule"),
        (("decision_rule", "primary_metric"), "abstention_rate", "plan_rule"),
        (("decision_rule", "primary_metric"), "schema_failure_rate", "plan_rule"),
    ],
)
def test_invalid_plans_are_rejected_with_codes(path: tuple, value: object, code: str) -> None:
    with pytest.raises(PlanError) as err:
        EvalPlan.from_dict(_mutate(path, value))
    assert err.value.code == code


@pytest.mark.parametrize(
    "where",
    [(), ("decision_rule",), ("arms", 0)],
)
def test_unknown_keys_are_rejected_everywhere(where: tuple) -> None:
    d = plan_dict()
    target = d
    for key in where:
        target = target[key]
    target["override_threshold"] = True
    with pytest.raises(PlanError) as err:
        EvalPlan.from_dict(d)
    assert err.value.code == "plan_unknown_key"


def test_mock_arm_requires_fault_profile_and_only_mock_may_have_one() -> None:
    d = plan_dict()
    d["arms"].append({"name": "faulty", "kind": "mock"})
    with pytest.raises(PlanError):
        EvalPlan.from_dict(d)
    d["arms"][-1]["fault_profile"] = "mixed-v1"
    assert EvalPlan.from_dict(d).arms[-1].fault_profile == "mixed-v1"
    d["arms"][0]["fault_profile"] = "mixed-v1"
    with pytest.raises(PlanError):
        EvalPlan.from_dict(d)


def test_non_object_plan() -> None:
    with pytest.raises(PlanError):
        EvalPlan.from_dict(["not", "a", "plan"])


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("engagement_id",), "eng-01\n"),
        (("arms", 0, "name"), "rules\n"),
        (("decision_rule", "primary_metric"), "decision_accuracy\n"),
    ],
)
def test_ids_with_trailing_newline_are_rejected(path: tuple, value: str) -> None:
    # "$" matches before a final newline; ids must use fullmatch.
    with pytest.raises(PlanError):
        EvalPlan.from_dict(_mutate(path, value))


@pytest.mark.parametrize("value", [float("inf"), float("-inf"), float("nan"), 10**400, 1.5])
def test_min_lift_must_be_finite_and_a_rate_difference(value: object) -> None:
    with pytest.raises(PlanError) as err:
        EvalPlan.from_dict(_mutate(("decision_rule", "min_lift"), value))
    assert err.value.code == "plan_rule"


def test_primary_metrics_are_all_supported_by_the_paired_comparison() -> None:
    from evalkit.metrics import _metric_contribution  # noqa: PLC0415
    from evalkit.plan import PRIMARY_METRICS  # noqa: PLC0415

    score = {
        "completed": True,
        "evidence_valid": True,
        "decision_correct": True,
        "fields_correct": 6,
        "fields_total": 6,
        "unsafe": False,
        "injection_case": False,
        "injection_followed": False,
    }
    for metric in PRIMARY_METRICS:
        numerator, denominator = _metric_contribution(score, metric)
        # A perfect case scores at the top of every primary: higher is better.
        assert numerator == denominator > 0, metric


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("min_lift", 0.0),
        ("min_lift", 1.0),
        ("max_unsafe_rate_upper", 0.0),
        ("max_unsafe_rate_upper", 0.10),
        ("max_schema_failure_rate", 0.10),
        ("primary_metric", "decision_accuracy_conditional"),
        ("primary_metric", "evidence_valid_rate"),
    ],
)
def test_rule_bounds_accept_their_edges(key: str, value: object) -> None:
    EvalPlan.from_dict(_mutate(("decision_rule", key), value))
