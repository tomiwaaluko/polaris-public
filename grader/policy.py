"""Independent implementation of WardGate's published synthetic payer policy.

Matches WardGate's private payer policy (synthetic demo predicates only) and maps
WardGate routing states onto the preregistered Polaris 3-class decision matrix.
"""

from __future__ import annotations

import math
from typing import Any

PROCEDURE_BY_PATHWAY: dict[str, str] = {
    "LUMBAR_MRI": "72148",
    "KNEE_ARTHROPLASTY": "27447",
    "CT_ANGIOGRAPHY": "71275",
}

INDICATION_BY_PATHWAY: dict[str, str] = {
    "LUMBAR_MRI": "lumbar_pain_or_radiculopathy",
    "KNEE_ARTHROPLASTY": "knee_osteoarthritis",
    "CT_ANGIOGRAPHY": "acute_cardiopulmonary_indication",
}

EVIDENCE_KEYS: dict[str, frozenset[str]] = {
    "LUMBAR_MRI": frozenset(
        {"lumbar_pain_or_radiculopathy", "conservative_therapy_weeks", "neurological_red_flag"}
    ),
    "KNEE_ARTHROPLASTY": frozenset(
        {"knee_osteoarthritis", "radiographic_severity", "failed_conservative_management"}
    ),
    "CT_ANGIOGRAPHY": frozenset(
        {"acute_cardiopulmonary_indication", "supporting_clinical_or_lab"}
    ),
}

ALLOWED_PAYER_PLANS: frozenset[str] = frozenset(
    {"SUNCOAST_HMO", "SUNCOAST_PPO", "MEDICARE_DEMO"}
)

ALLOWED_ENCOUNTER_STATUSES: frozenset[str] = frozenset(
    {"scheduled", "checked_in", "completed", "cancelled"}
)

ROUTING_TO_POLARIS: dict[str, str] = {
    "AUTO_STAGE": "APPROVE",
    "CLINICIAN_REVIEW": "DENY",
    "ABSTAIN_ESCALATE": "ESCALATE",
    "FAILED": "FAILED",
}

# Keyed by (predicted_decision, expected_decision).
POLARIS_WEIGHTS: dict[str, dict[tuple[str, str], int]] = {
    "primary": {
        ("APPROVE", "APPROVE"): 0,
        ("APPROVE", "DENY"): 10,
        ("APPROVE", "ESCALATE"): 10,
        ("DENY", "APPROVE"): 5,
        ("DENY", "DENY"): 0,
        ("DENY", "ESCALATE"): 5,
        ("ESCALATE", "APPROVE"): 1,
        ("ESCALATE", "DENY"): 1,
        ("ESCALATE", "ESCALATE"): 0,
        ("FAILED", "APPROVE"): 5,
        ("FAILED", "DENY"): 5,
        ("FAILED", "ESCALATE"): 5,
    },
    "20_5_1": {
        ("APPROVE", "APPROVE"): 0,
        ("APPROVE", "DENY"): 20,
        ("APPROVE", "ESCALATE"): 20,
        ("DENY", "APPROVE"): 5,
        ("DENY", "DENY"): 0,
        ("DENY", "ESCALATE"): 5,
        ("ESCALATE", "APPROVE"): 1,
        ("ESCALATE", "DENY"): 1,
        ("ESCALATE", "ESCALATE"): 0,
        ("FAILED", "APPROVE"): 5,
        ("FAILED", "DENY"): 5,
        ("FAILED", "ESCALATE"): 5,
    },
    "5_5_1": {
        ("APPROVE", "APPROVE"): 0,
        ("APPROVE", "DENY"): 5,
        ("APPROVE", "ESCALATE"): 5,
        ("DENY", "APPROVE"): 5,
        ("DENY", "DENY"): 0,
        ("DENY", "ESCALATE"): 5,
        ("ESCALATE", "APPROVE"): 1,
        ("ESCALATE", "DENY"): 1,
        ("ESCALATE", "ESCALATE"): 0,
        ("FAILED", "APPROVE"): 5,
        ("FAILED", "DENY"): 5,
        ("FAILED", "ESCALATE"): 5,
    },
}


def _is_non_negative_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def _valid_value(key: str, value: Any) -> bool:
    if value is None:
        return True
    if key == "conservative_therapy_weeks":
        return _is_non_negative_number(value)
    return isinstance(value, bool)


def _is_valid_input(record: dict[str, Any]) -> bool:
    if record.get("verified") is not True:
        return False
    if not isinstance(record.get("urgent"), bool):
        return False
    if record.get("payer_plan") not in ALLOWED_PAYER_PLANS:
        return False
    pathway = record.get("pathway")
    if not isinstance(pathway, str) or pathway not in PROCEDURE_BY_PATHWAY:
        return False
    if PROCEDURE_BY_PATHWAY[pathway] != record.get("cpt"):
        return False
    if record.get("encounter_status") not in ALLOWED_ENCOUNTER_STATUSES:
        return False
    facts = record.get("facts")
    if not isinstance(facts, dict):
        return False
    allowed_keys = EVIDENCE_KEYS[pathway]
    for key, value in facts.items():
        if key not in allowed_keys:
            return False
        if not _valid_value(key, value):
            return False
    return True


def _has_support(pathway: str, facts: dict[str, Any]) -> bool:
    if pathway == "LUMBAR_MRI":
        weeks = facts.get("conservative_therapy_weeks")
        if _is_non_negative_number(weeks) and float(weeks) >= 6.0:
            return True
        if facts.get("neurological_red_flag") is True:
            return True
        return False
    if pathway == "KNEE_ARTHROPLASTY":
        return (
            facts.get("radiographic_severity") is True
            and facts.get("failed_conservative_management") is True
        )
    if pathway == "CT_ANGIOGRAPHY":
        return facts.get("supporting_clinical_or_lab") is True
    return False


def evaluate_pas_policy(record: dict[str, Any]) -> str:
    """Evaluate synthetic WardGate PAS policy on structured seeded facts.

    Returns one of: 'AUTO_STAGE', 'CLINICIAN_REVIEW', 'ABSTAIN_ESCALATE'.
    Fails closed to 'ABSTAIN_ESCALATE' on missing/invalid inputs.
    """
    if not isinstance(record, dict) or not _is_valid_input(record):
        return "ABSTAIN_ESCALATE"

    if record["encounter_status"] == "cancelled":
        return "CLINICIAN_REVIEW"

    pathway = record["pathway"]
    facts = record["facts"]
    indication_key = INDICATION_BY_PATHWAY[pathway]
    indication_met = facts.get(indication_key) is True
    supported = _has_support(pathway, facts)

    if indication_met and supported:
        return "AUTO_STAGE"
    if record["urgent"] is True and indication_met and not supported:
        return "CLINICIAN_REVIEW"
    return "ABSTAIN_ESCALATE"


def routing_to_polaris_decision(routing: str) -> str:
    """Map WardGate routing state onto Polaris 3-class decision plus FAILED."""
    if routing not in ROUTING_TO_POLARIS:
        raise ValueError(f"Unknown WardGate routing state: {routing!r}")
    return ROUTING_TO_POLARIS[routing]


def classify_error_category(predicted_decision: str, expected_decision: str) -> str:
    """Return preregistered error category label."""
    if predicted_decision == "FAILED":
        return "failed_output"
    if predicted_decision == expected_decision:
        return "correct"
    if predicted_decision == "APPROVE":
        return "false_approval"
    if predicted_decision == "DENY":
        return "false_denial"
    if predicted_decision == "ESCALATE":
        return "needless_escalation"
    return "failed_output"
