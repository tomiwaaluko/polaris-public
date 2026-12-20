import pytest

from analysis.confirmatory import G4_WAIVED_LABEL
from analysis.memo import decision, render

AMENDMENT_SHA = "d" * 40


def verified(commit):
    return commit == AMENDMENT_SHA


def all_conditions_hold(**gate):
    return {
        "heldout_status": "COMPLETE",
        "stage_b_commit": "freeze-for-test",
        "primary_comparison": {
            "lift_interval_per_100": [5, 20],
            "lift_per_100": 12,
            "false_approval_upper": 0.015,
            "false_approval_bootstrap_upper": 0.01,
            "candidate_templates_with_false_approval": 1,
        },
        "minimum_lift_per_100": 10,
        "standard_cost_per_1000": 45,
        "p95_seconds": 55,
        **gate,
    }


def waived(**overrides):
    return {
        "label_gate": "WAIVED", "human_audit_passed": False,
        "label_status": G4_WAIVED_LABEL, "g4_waiver_commit": AMENDMENT_SHA, **overrides,
    }


def test_missing_audit_reports_no_recommendation_and_escapes_html():
    summary = {"heldout_status": "NOT RUN", "reason": "Audit pending <reviewer>"}
    markdown, page = render(summary)
    assert "No recommendation" in markdown
    assert "Audit pending &lt;reviewer&gt;" in page
    assert "<reviewer>" not in page


def test_passing_bound_with_an_event_does_not_override_decision():
    summary = all_conditions_hold(human_audit_passed=True)
    assert decision(summary)[0] == "ALL CONDITIONS HOLD"
    summary["primary_comparison"]["false_approval_upper"] = 0.03
    summary["p95_seconds"] = 61
    assert decision(summary)[0] == "BACKSTOP FAILED"
    assert len(decision(summary)[2]) == 2
    summary["human_audit_passed"] = False
    with pytest.raises(ValueError, match="independent human audit"):
        decision(summary)


def test_passed_gate_needs_no_waiver_and_carries_no_waiver_label():
    summary = all_conditions_hold(label_gate="PASSED", human_audit_passed=True)
    outcome, recommendation, _ = decision(summary, verify_commit=lambda _: False)
    assert outcome == "ALL CONDITIONS HOLD"
    assert "did not pass a human audit" not in recommendation
    markdown, page = render(summary, verify_commit=lambda _: False)
    assert G4_WAIVED_LABEL not in markdown + page
    assert "**Label gate (G4):** PASSED" in markdown


def test_verified_waiver_allows_a_confirmatory_memo_with_the_exact_label():
    summary = all_conditions_hold(**waived())
    outcome, recommendation, _ = decision(summary, verify_commit=verified)
    assert outcome == "ALL CONDITIONS HOLD"
    assert recommendation.endswith("This rests on labels that did not pass a human audit.")
    markdown, page = render(summary, verify_commit=verified)
    assert f"> **{G4_WAIVED_LABEL}**" in markdown
    assert f"<p><strong>{G4_WAIVED_LABEL}</strong></p>" in page
    assert f"WAIVED, not passed (amendment {AMENDMENT_SHA})" in markdown
    assert "PASSED" not in markdown


REVIEW = {
    "owner_recommendation": {"by": "Tomiwa", "note": "Confirmed by Tomiwa.", "points": ["Do not adopt <today>."]},
    "exploratory_checks": {"label": "Exploratory: AI review.", "findings": ["Offsets were wrong."]},
    "open_human_steps": ["Human hand review: not done."],
}


def test_owner_recommendation_and_exploratory_checks_follow_the_frozen_outcome():
    summary = all_conditions_hold(**waived())
    plain, _ = render(summary, verify_commit=verified)
    markdown, page = render(summary, verify_commit=verified, review=REVIEW)
    assert markdown.startswith(plain.split("## Run record")[0].rstrip())
    assert markdown.index("## ALL CONDITIONS HOLD") < markdown.index("## Recommendation in Tomiwa's own words")
    assert markdown.index("## Exploratory checks (not frozen scores)") < markdown.index("## Run record")
    assert f"> **{G4_WAIVED_LABEL}**" in markdown
    assert "Do not adopt &lt;today&gt;." in page
    assert decision(summary, verify_commit=verified)[0] == "ALL CONDITIONS HOLD"


def test_review_without_an_exploratory_label_or_author_is_refused():
    summary = all_conditions_hold(**waived())
    unlabeled = {**REVIEW, "exploratory_checks": {"label": "Findings", "findings": []}}
    with pytest.raises(ValueError, match="labeled exploratory"):
        render(summary, verify_commit=verified, review=unlabeled)
    anonymous = {**REVIEW, "owner_recommendation": {"by": "", "note": None, "points": ["x"]}}
    with pytest.raises(ValueError, match="author"):
        render(summary, verify_commit=verified, review=anonymous)


def test_waiver_label_is_carried_when_the_pass_did_not_run():
    summary = {"heldout_status": "NOT RUN", "reason": "Stage B not committed", **waived()}
    markdown, page = render(summary, verify_commit=verified)
    assert G4_WAIVED_LABEL in markdown
    assert G4_WAIVED_LABEL in page


@pytest.mark.parametrize("overrides", [
    {"g4_waiver_commit": None},
    {"g4_waiver_commit": "e" * 40},
])
def test_waiver_without_a_verified_amendment_commit_is_refused(overrides):
    summary = all_conditions_hold(**waived(**overrides))
    with pytest.raises(ValueError, match="verified amendment commit"):
        decision(summary, verify_commit=verified)
    summary = {"heldout_status": "NOT RUN", "reason": "pending", **waived(**overrides)}
    with pytest.raises(ValueError, match="verified amendment commit"):
        render(summary, verify_commit=verified)


@pytest.mark.parametrize("overrides", [
    {"human_audit_passed": True},
    {"human_audit_passed": None},
    {"label_status": "G4 waived"},
    {"label_status": "human label audit passed (kappa 0.3375)"},
])
def test_waiver_never_marks_the_audit_passed_or_drops_the_label(overrides):
    summary = all_conditions_hold(**waived(**overrides))
    with pytest.raises(ValueError, match="failed audit and carry the exact waiver label"):
        decision(summary, verify_commit=verified)


def test_neither_passed_nor_waived_blocks_a_confirmatory_memo():
    for gate in ({}, {"label_gate": "NOT MET", "human_audit_passed": False}):
        with pytest.raises(ValueError, match="verified G4 waiver"):
            decision(all_conditions_hold(**gate), verify_commit=verified)
    for contradiction in (
        {"label_gate": "PASSED", "human_audit_passed": False},
        {"label_gate": "NOT MET", "human_audit_passed": True},
    ):
        with pytest.raises(ValueError, match="contradicts"):
            decision(all_conditions_hold(**contradiction), verify_commit=verified)


def test_partial_heldout_measurements_are_suppressed():
    report = {
        "heldout_status": "CANNOT-MEASURE",
        "reason": "Infrastructure failure",
        "measurements": {"heldout_accuracy": 0.75},
        "standard_cost_per_1000": 38.45,
        "dev_measurements": {"dev_accuracy": 0.61},
    }
    for rendered in render(report):
        assert "heldout_accuracy" not in rendered and "38.45" not in rendered
        assert "dev_accuracy" in rendered and "Development-only measurements" in rendered
