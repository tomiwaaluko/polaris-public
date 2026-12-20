import math

import pytest

from analysis.stage_b import (
    allocate,
    best_iterations,
    budget_path,
    check_repeats,
    chi2_quantile,
    draw_coverage,
    formula_k,
    k_fa,
    plan_heldout,
    upper_sd,
)


def test_chi_square_quantile_matches_reference_values():
    assert chi2_quantile(0.20, 17) == pytest.approx(12.002266, abs=1e-5)
    assert chi2_quantile(0.50, 1) == pytest.approx(0.454936, abs=1e-5)
    assert chi2_quantile(0.95, 10) == pytest.approx(18.307038, abs=1e-5)


def test_upper_spread_and_formula_follow_the_sizing_rule():
    spread, s_up = upper_sd([1.0, 3.0, 5.0, 7.0])
    assert s_up == pytest.approx(spread * math.sqrt(3 / chi2_quantile(0.20, 3)))
    assert formula_k(0.0, 10.0) == 0
    assert formula_k(80.6297, 121.5278) == 4


def test_backstop_sizing_at_zero_and_unattainable_rates():
    assert k_fa(0.0) == 183
    assert k_fa(0.02) is None
    assert k_fa(1 / 24) is None


def test_allocation_keeps_proportion_and_total():
    assert allocate(30, {"a": 12, "b": 12, "c": 12}) == {"a": 10, "b": 10, "c": 10}
    assert allocate(31, {"a": 12, "b": 12, "c": 12}) == {"a": 11, "b": 10, "c": 10}
    assert sum(allocate(4, {"a": 6, "b": 6, "c": 6}).values()) == 4


def plan(remaining, **overrides):
    arguments = {
        "candidate": "cand", "costs": {"cand": 0.01, "cheap": 0.001, "dear": 0.004, "opus": 0.02},
        "secondary": ["cheap", "dear"], "opus": "opus", "k_run": 36, "k_opus": 36, "k_min": 30,
        "remaining_usd": remaining, "cases_per_template": 4,
    }
    return plan_heldout(**{**arguments, **overrides})


def test_spend_reductions_follow_the_preregistered_order():
    assert plan(100.0)["reductions"] == []
    shrunk = plan(1.25 * 12 * (36 * 0.015 + 30 * 0.02))
    assert shrunk["reductions"] == ["Shrank the Opus subset to K_min = 30."]
    assert shrunk["k_opus"] == 30
    dropped = plan(1.25 * 12 * 36 * 0.012)
    assert dropped["reductions"][-1] == "Dropped dear from held-out: not scored on held-out: budget."
    assert dropped["paid_arms"] == ["cand", "cheap"]
    reduced = plan(1.25 * 12 * 32 * 0.01)
    assert reduced["k_afford"] == 32
    assert reduced["status"] == "FITS"
    impossible = plan(0.01)
    assert impossible["status"] == "NOT RUN"
    assert impossible["k_afford"] == 30


def test_repeats_must_share_the_request_and_the_dev_files():
    dev = {"inputs.jsonl": "aa"}
    repeat = {"prompt_sha256": "p", "schema_sha256": "s", "config": {"max_tokens": 3072}, "harness_commit": "old"}
    later = {**repeat, "harness_commit": "new"}
    check_repeats("x", [repeat, later], dev, read=lambda commit: dev)
    with pytest.raises(ValueError, match="differ in prompt"):
        check_repeats("x", [repeat, {**later, "config": {"max_tokens": 1024}}], dev, read=lambda commit: dev)
    with pytest.raises(ValueError, match="dev files"):
        check_repeats("x", [repeat, later], dev, read=lambda commit: dev if commit == "old" else {"inputs.jsonl": "bb"})


def test_each_model_is_represented_by_its_best_complete_iteration():
    def row(base, *scores):
        return {"base": base, "passes": [{"weighted_error_per_100": s} for s in scores]}

    configs = {"haiku": row("haiku", 500, 500, 500), "haiku-cap": row("haiku", 236),
               "sonnet": row("sonnet", 450, 440, 450), "opus": row("opus", 200, 210)}
    assert best_iterations(configs) == {"haiku": "haiku", "sonnet": "sonnet"}
    configs["haiku-cap"] = row("haiku", 236, 240, 230)
    assert best_iterations(configs) == {"haiku": "haiku-cap", "sonnet": "sonnet"}


def test_draw_coverage_counts_templates_per_class():
    registry = {"P": {"T1": ["APPROVE", "DENY"], "T2": ["APPROVE", "ESCALATE"], "T3": ["DENY", "ESCALATE"]}}
    assert draw_coverage({"P": ["T1", "T2", "T3"]}, registry) == {
        "templates_per_class": {"P": {"APPROVE": 2, "DENY": 2, "ESCALATE": 2}}, "meets_two_per_class": True}
    assert not draw_coverage({"P": ["T1", "T2"]}, registry)["meets_two_per_class"]


def test_budget_path_reports_the_first_batch_refused_at_full_reserves():
    steps = [("c1", 1.8, 0.6), ("c2", 1.8, 0.6), ("c3", 1.8, 0.6), ("h1", 0.1, 0.03)]
    path = budget_path(5.3, steps)
    assert path["expected_remaining_usd"] == pytest.approx(5.3 - 1.83)
    assert path["worst_case_first_refused"] == "c3"
    assert path["worst_case_remaining_usd"] == pytest.approx(1.7)
    assert path["peak_commitment_usd"] == pytest.approx(0.6 + 0.6 + 1.8)
    assert path["peak_step"] == "c3"
    assert budget_path(10.0, steps)["worst_case_first_refused"] is None
    with pytest.raises(ValueError, match="does not fit"):
        budget_path(1.0, steps)
