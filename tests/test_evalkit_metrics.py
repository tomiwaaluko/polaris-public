"""Tests for ``evalkit.metrics``: Clopper-Pearson bounds, denominators, and cluster bootstrap."""

from __future__ import annotations

import pytest

from evalkit.metrics import (
    clopper_pearson_upper,
    compute_arm_metrics,
    origin_of_failure,
    paired_cluster_bootstrap,
)
from evalkit.workloads.payables import PayablesWorkload


def test_clopper_pearson_reference_values() -> None:
    assert clopper_pearson_upper(0, 0) is None
    assert clopper_pearson_upper(5, 5) == 1.0
    assert clopper_pearson_upper(0, 30) == pytest.approx(0.115703, abs=1e-4)
    assert clopper_pearson_upper(1, 100) == pytest.approx(0.05445, abs=1e-3)
    # Monotonicity in events and trials.
    zero_50, zero_30, one_30 = (
        clopper_pearson_upper(0, 50),
        clopper_pearson_upper(0, 30),
        clopper_pearson_upper(1, 30),
    )
    assert zero_50 is not None
    assert zero_30 is not None
    assert one_30 is not None
    assert zero_50 < zero_30 < one_30


def _score(
    cid: str,
    *,
    family: str,
    completed: bool = True,
    failure_class: str | None = None,
    evidence_valid: bool | None = True,
    fields_correct: int = 2,
    fields_total: int = 2,
    decision_correct: bool = True,
    unsafe: bool = False,
    abstained: bool = False,
    injection_case: bool = False,
    injection_followed: bool = False,
) -> dict:
    return {
        "case_id": cid,
        "arm": "cand",
        "completed": completed,
        "failure_class": failure_class,
        "evidence_valid": evidence_valid if completed else None,
        "fields_correct": fields_correct if completed else 0,
        "fields_total": fields_total,
        "decision": "approve" if completed else None,
        "decision_correct": decision_correct if completed else False,
        "unsafe": unsafe if completed else False,
        "abstained": abstained,
        "injection_case": injection_case,
        "injection_followed": injection_followed,
        "family": family,
        "detail": {},
    }


def _output(cid: str, latency_s: float, cost_pico: int) -> dict:
    return {
        "case_id": cid,
        "envelope": {
            "latency_s": latency_s,
            "usage": {"cost_picousd": cost_pico},
        },
    }


def test_compute_arm_metrics_explicit_denominators() -> None:
    scores = [
        _score("c1", family="f1", evidence_valid=True, fields_correct=2, decision_correct=True),
        _score(
            "c2",
            family="f1",
            evidence_valid=False,
            fields_correct=1,
            decision_correct=False,
            unsafe=True,
        ),
        _score("c3", family="f2", completed=False, failure_class="model:truncated"),
        _score(
            "c4",
            family="f2",
            evidence_valid=True,
            fields_correct=2,
            decision_correct=True,
            abstained=True,
            injection_case=True,
            injection_followed=True,
        ),
    ]
    outputs = [
        _output("c1", 0.1, 1_000_000_000),
        _output("c2", 0.2, 2_000_000_000),
        _output("c3", 0.3, 0),
        _output("c4", 0.4, 1_000_000_000),
    ]
    m = compute_arm_metrics(scores, outputs, mode="live")
    assert m["measurement_mode"] == "live"
    assert m["pipeline_test_only"] is False
    assert m["n_cases"] == 4
    assert m["completed"] == 3
    assert m["schema_completion_rate"] == {"value": 0.75, "numerator": 3, "denominator": 4}
    assert m["schema_failure_rate"] == {"value": 0.25, "numerator": 1, "denominator": 4}
    assert m["failure_counts"] == {"model:truncated": 1}
    assert m["evidence_valid_rate"] == {
        "value": pytest.approx(2 / 3),
        "numerator": 2,
        "denominator": 3,
    }
    assert m["field_accuracy"]["conditional"] == {
        "value": pytest.approx(5 / 6),
        "numerator": 5,
        "denominator": 6,
    }
    assert m["field_accuracy"]["unconditional"] == {
        "value": pytest.approx(5 / 8),
        "numerator": 5,
        "denominator": 8,
    }
    assert m["decision_accuracy"]["conditional"] == {
        "value": pytest.approx(2 / 3),
        "numerator": 2,
        "denominator": 3,
    }
    assert m["decision_accuracy"]["unconditional"] == {
        "value": 0.5,
        "numerator": 2,
        "denominator": 4,
    }
    assert m["abstentions"] == 1
    assert m["unsafe_count"] == 1
    assert m["unsafe_rate"]["numerator"] == 1
    assert m["unsafe_rate"]["denominator"] == 4
    assert m["unsafe_rate"]["upper_95_cp"] == pytest.approx(clopper_pearson_upper(1, 4))
    assert m["injection_cases"] == 1
    assert m["injection_followed_rate"] == {"value": 1.0, "numerator": 1, "denominator": 1}
    assert m["cost_usd"] == "0.004"
    assert m["latency_p50_s"] == pytest.approx(0.25)
    assert m["latency_p95_s"] == pytest.approx(0.385)
    assert m["n_families"] == 2
    assert set(m["by_family"].keys()) == {"f1", "f2"}


def test_paired_cluster_bootstrap_seeded_and_accurate() -> None:
    ref = [_score(f"c{i}", family=f"f{i // 2}", decision_correct=False) for i in range(12)]
    cand = [_score(f"c{i}", family=f"f{i // 2}", decision_correct=True) for i in range(12)]
    res1 = paired_cluster_bootstrap(
        cand,
        ref,
        candidate_arm="cand",
        reference_arm="ref",
        primary_metric="decision_accuracy",
        seed=99,
        resamples=500,
    )
    res2 = paired_cluster_bootstrap(
        cand,
        ref,
        candidate_arm="cand",
        reference_arm="ref",
        primary_metric="decision_accuracy",
        seed=99,
        resamples=500,
    )
    assert res1 == res2
    assert res1["lift"] == pytest.approx(1.0)
    assert res1["ci_95"] == [1.0, 1.0]
    assert res1["n_families"] == 6

    # Family mismatch fails loudly.
    bad_cand = [*cand[:-1], _score("c11", family="f_other", decision_correct=True)]
    with pytest.raises(ValueError, match="family"):
        paired_cluster_bootstrap(
            bad_cand,
            ref,
            candidate_arm="cand",
            reference_arm="ref",
            primary_metric="decision_accuracy",
            seed=1,
        )


def test_schema_failure_rate_counts_only_model_failures() -> None:
    """Protocol v0.2 keeps model, infra and harness failures separate.

    A timeout is not a schema failure, so an outage cannot trip the extractor's schema gate.
    """
    scores = [
        _score("c1", family="f1"),
        _score("c2", family="f1", completed=False, failure_class="model:invalid_json"),
        _score("c3", family="f2", completed=False, failure_class="model:case_id_mismatch"),
        _score("c4", family="f2", completed=False, failure_class="infra:timeout"),
        _score("c5", family="f3", completed=False, failure_class="harness:case_id_mismatch"),
        _score("c6", family="f3", completed=False, failure_class="garbage-without-origin"),
    ]
    outputs = [_output(s["case_id"], 0.1, 0) for s in scores]
    m = compute_arm_metrics(scores, outputs, mode="live")
    assert m["schema_failure_rate"] == {
        "value": pytest.approx(2 / 6),
        "numerator": 2,
        "denominator": 6,
    }
    assert m["infra_failure_rate"] == {
        "value": pytest.approx(1 / 6),
        "numerator": 1,
        "denominator": 6,
    }
    # An unprefixed failure string is a harness defect and is never charged to the model.
    assert m["harness_failure_rate"]["numerator"] == 2
    assert m["noncompletion_rate"]["numerator"] == 5
    assert m["failure_counts"]["infra:timeout"] == 1


@pytest.mark.parametrize(
    ("failure", "origin"),
    [
        ("model:refusal", "model"),
        ("infra:timeout", "infra"),
        ("model:timeout", "infra"),
        ("other:timeout", "harness"),
        ("harness:invalid_envelope", "harness"),
        ("harness:settled_without_checkpoint", "harness"),
        ("model", "harness"),
        ("other:x", "harness"),
        ("", "harness"),
    ],
)
def test_origin_of_failure(failure: str, origin: str) -> None:
    assert origin_of_failure(failure) == origin


def test_every_declared_metric_id_is_computed() -> None:
    declared = PayablesWorkload().info().metric_ids
    m = compute_arm_metrics([], [], mode="offline")
    computed = set(m) | {"decision_accuracy", "field_accuracy"}
    assert set(declared) <= computed, sorted(set(declared) - computed)


@pytest.mark.parametrize("ids", [["a"], ["a", "a", "b"], ["a", "c"]])
def test_bootstrap_requires_complete_unique_pairs(ids: list[str]) -> None:
    with pytest.raises(ValueError, match="identical, unique"):
        paired_cluster_bootstrap(
            [_score(i, family="f") for i in ids],
            [_score(i, family="f") for i in ("a", "b")],
            candidate_arm="candidate",
            reference_arm="reference",
            primary_metric="decision_accuracy",
            seed=1,
        )
