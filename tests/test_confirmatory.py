from collections import Counter

import pytest

from analysis.confirmatory import CLASSES, choose_candidate, select_templates, verify_blind_audit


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
