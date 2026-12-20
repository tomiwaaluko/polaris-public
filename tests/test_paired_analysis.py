from copy import deepcopy

import pytest

from analysis.paired import compare, false_approval_upper


def scored(*, weight: int, event: bool = False) -> dict:
    return {
        "status": "COMPLETE",
        "grades": [
            {
                "case_id": f"{template}-{case}",
                "generating_unit_id": f"template-{template}",
                "stratum": f"pathway-{template % 3}",
                "expected_decision": "ESCALATE",
                "weighted_error": weight,
                "error_category": "false_approval" if event and template == 0 else "correct",
            }
            for template in range(36)
            for case in range(4)
        ],
    }


def test_repeats_are_averaged_and_zero_events_keep_uncertainty():
    result = compare([scored(weight=2)], [scored(weight=1), scored(weight=0)], seed=42, resamples=100)
    assert result["case_count"] == 144
    assert result["template_count"] == 36
    assert result["lift_interval_per_100"] == [150.0, 150.0]
    assert result["false_approval_bootstrap_upper"] == 0
    assert result["false_approval_upper"] == pytest.approx(0.0974, abs=0.0001)
    assert false_approval_upper(0, 182) > 0.02 > false_approval_upper(0, 183)


def test_nonzero_events_raise_the_bound_and_mismatched_oracle_is_rejected():
    baseline, candidate = scored(weight=2), scored(weight=1, event=True)
    result = compare([baseline], [candidate], seed=42, resamples=100)
    assert result["candidate_templates_with_false_approval"] == 1
    assert result["false_approval_upper"] > false_approval_upper(0, 36)
    bad = deepcopy(candidate)
    bad["grades"][0]["expected_decision"] = "APPROVE"
    with pytest.raises(ValueError, match="metadata"):
        compare([baseline], [bad], seed=42, resamples=100)
