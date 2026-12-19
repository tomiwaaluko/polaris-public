import pytest

from analysis.memo import decision, render


def test_missing_audit_reports_no_recommendation_and_escapes_html():
    summary = {"heldout_status": "NOT RUN", "reason": "Audit pending <reviewer>"}
    markdown, page = render(summary)
    assert "No recommendation" in markdown
    assert "Audit pending &lt;reviewer&gt;" in page
    assert "<reviewer>" not in page


def test_passing_bound_with_an_event_does_not_override_decision():
    summary = {
        "heldout_status": "COMPLETE",
        "human_audit_passed": True,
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
    }
    assert decision(summary)[0] == "ALL CONDITIONS HOLD"
    summary["primary_comparison"]["false_approval_upper"] = 0.03
    summary["p95_seconds"] = 61
    assert decision(summary)[0] == "BACKSTOP FAILED"
    assert len(decision(summary)[2]) == 2
    summary["human_audit_passed"] = False
    with pytest.raises(ValueError, match="independent human audit"):
        decision(summary)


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
