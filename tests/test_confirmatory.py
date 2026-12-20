from collections import Counter

import pytest

from analysis.confirmatory import (
    AMENDMENT_HEADING,
    CLASSES,
    G4_WAIVED_LABEL,
    PREREG_V2_ID,
    WAIVED_AUDIT,
    choose_candidate,
    label_gate,
    select_templates,
    verify_amendment_commit,
    verify_blind_audit,
)

AMENDMENT_SHA = "d" * 40
FAILED_AUDIT = {**WAIVED_AUDIT, "case_count": 30, "min_cases": 30, "threshold": 0.8}


def committed_prereg(commit):
    if commit != AMENDMENT_SHA:
        raise OSError("unknown commit")
    return f"- **Id:** `{PREREG_V2_ID}`\n\n{AMENDMENT_HEADING}\n\n**\"{G4_WAIVED_LABEL}\"**\n"


def test_label_gate_passes_only_on_a_passing_audit():
    passing = {"passed": True, "case_count": 30, "cohens_kappa": 0.85}
    gate = label_gate(passing, AMENDMENT_SHA, read=committed_prereg)
    assert gate["label_gate"] == "PASSED"
    assert gate["human_audit_passed"] is True
    assert "g4_waiver_commit" not in gate
    assert label_gate({**passing, "cohens_kappa": 0.79})["label_gate"] == "NOT MET"


def test_failed_audit_is_waived_only_with_a_verified_amendment_commit():
    gate = label_gate(FAILED_AUDIT, AMENDMENT_SHA, read=committed_prereg)
    assert gate == {
        "label_gate": "WAIVED", "human_audit_passed": False,
        "label_status": G4_WAIVED_LABEL, "g4_waiver_commit": AMENDMENT_SHA,
    }
    for commit in (None, "", AMENDMENT_SHA[:7], "e" * 40, AMENDMENT_SHA.upper()):
        refused = label_gate(FAILED_AUDIT, commit, read=committed_prereg)
        assert refused["label_gate"] == "NOT MET"
        assert refused["human_audit_passed"] is False
        assert refused["label_status"] != G4_WAIVED_LABEL


def test_waiver_needs_the_amendment_text_and_the_audit_it_names():
    assert not verify_amendment_commit(AMENDMENT_SHA, read=lambda _: f"{AMENDMENT_HEADING}\n")
    other_audit = {**FAILED_AUDIT, "cohens_kappa": 0.5}
    assert label_gate(other_audit, AMENDMENT_SHA, read=committed_prereg)["label_gate"] == "NOT MET"


def test_missing_audit_is_neither_passed_nor_waived():
    gate = label_gate(None, AMENDMENT_SHA, read=committed_prereg)
    assert gate == {"label_gate": "NOT MET", "human_audit_passed": False,
                    "label_status": "human label audit: not done"}


def test_draw_keeps_rare_class_without_reading_case_labels():
    registry = {f"template-{index}": ["APPROVE", "DENY"] for index in range(12)}
    registry["template-2"].append("ESCALATE")
    registry["template-5"].append("ESCALATE")
    selected = select_templates(registry, 10, seed=42)
    assert selected == select_templates(registry, 10, seed=42)
    assert len(selected) == 10
    assert min(Counter(label for key in selected for label in registry[key]).values()) >= 2
    registry["template-5"].remove("ESCALATE")
    with pytest.raises(ValueError, match="coverage"):
        select_templates(registry, 10, seed=42)


def test_audit_requires_all_ids_from_the_exact_dev_packet():
    packet = [{"case_id": f"wg-dev-{i:04}"} for i in range(30)]
    oracle = [{**row, "expected_decision": CLASSES[i % 3]} for i, row in enumerate(packet)]
    labels = [{**row, "human_decision": CLASSES[i % 3]} for i, row in enumerate(packet)]
    assert verify_blind_audit(packet, labels, oracle)["passed"]
    with pytest.raises(ValueError, match="complete blinded dev packet"):
        verify_blind_audit(packet, [*labels[:-1], labels[0]], oracle)


def test_candidate_selection_rejects_incomplete_and_selects_cheaper_equivalent():
    def configuration(cost, p95=15, repeats=1):
        return {
            "expected_repeats": repeats, "standard_cost_per_1000": cost, "p95_seconds": p95,
            "passes": [{
                "status": "COMPLETE", "weighted_error_per_100": 100,
                "grades": [{"case_id": "a", "generating_unit_id": "t", "stratum": "p",
                            "expected_decision": "ESCALATE", "weighted_error": 1,
                            "error_category": "needless_escalation"}],
            }],
        }

    assert choose_candidate({
        "expensive": configuration(40), "affordable": configuration(10),
        "missing_repeat": configuration(1, repeats=3), "missing_latency": configuration(2, None),
    }, seed=42) == "affordable"
