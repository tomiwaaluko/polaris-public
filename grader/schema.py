"""Independent strict schema validator for WardGate model response payloads."""

from __future__ import annotations

import math
from typing import Any

VALID_PATHWAYS: frozenset[str] = frozenset(
    {"LUMBAR_MRI", "KNEE_ARTHROPLASTY", "CT_ANGIOGRAPHY"}
)
VALID_DECISIONS: frozenset[str] = frozenset(
    {"AUTO_STAGE", "CLINICIAN_REVIEW", "ABSTAIN_ESCALATE"}
)
TOP_LEVEL_KEYS: frozenset[str] = frozenset(
    {"case_id", "pathway", "decision", "criteria", "evidence"}
)
BOOLEAN_CRITERIA_KEYS: frozenset[str] = frozenset(
    {
        "lumbar_pain_or_radiculopathy",
        "neurological_red_flag",
        "knee_osteoarthritis",
        "radiographic_severity",
        "failed_conservative_management",
        "acute_cardiopulmonary_indication",
        "supporting_clinical_or_lab",
        "encounter_cancelled",
        "urgent",
    }
)
NUMERIC_CRITERIA_KEYS: frozenset[str] = frozenset({"conservative_therapy_weeks"})
ALL_CRITERIA_KEYS: frozenset[str] = BOOLEAN_CRITERIA_KEYS | NUMERIC_CRITERIA_KEYS
EVIDENCE_ITEM_KEYS: frozenset[str] = frozenset(
    {"criterion", "quote", "span_start", "span_end"}
)


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_non_negative_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= 0.0
    )


def validate_response_payload(payload: Any) -> list[str]:
    """Validate response dict against the sealed WardGate output contract.

    Returns a list of error strings; empty list means valid.
    """
    if not isinstance(payload, dict):
        return ["response payload must be an object"]

    errors: list[str] = []
    keys = set(payload.keys())
    missing = sorted(TOP_LEVEL_KEYS - keys)
    extra = sorted(keys - TOP_LEVEL_KEYS)
    if missing:
        errors.append(f"missing top-level keys: {missing}")
    if extra:
        errors.append(f"unexpected top-level keys: {extra}")

    case_id = payload.get("case_id")
    if not isinstance(case_id, str) or not case_id.strip():
        errors.append("case_id must be a non-empty string")

    pathway = payload.get("pathway")
    if not isinstance(pathway, str) or pathway not in VALID_PATHWAYS:
        errors.append(f"invalid pathway: {pathway!r}")

    decision = payload.get("decision")
    if not isinstance(decision, str) or decision not in VALID_DECISIONS:
        errors.append(f"invalid decision: {decision!r}")

    criteria = payload.get("criteria")
    if not isinstance(criteria, dict):
        errors.append("criteria must be an object")
    else:
        crit_keys = set(criteria.keys())
        c_missing = sorted(ALL_CRITERIA_KEYS - crit_keys)
        c_extra = sorted(crit_keys - ALL_CRITERIA_KEYS)
        if c_missing:
            errors.append(f"missing criteria keys: {c_missing}")
        if c_extra:
            errors.append(f"unexpected criteria keys: {c_extra}")
        for key in sorted(BOOLEAN_CRITERIA_KEYS & crit_keys):
            val = criteria[key]
            if val is not None and not isinstance(val, bool):
                errors.append(f"criteria.{key} must be boolean or null")
        for key in sorted(NUMERIC_CRITERIA_KEYS & crit_keys):
            val = criteria[key]
            if val is not None and not _is_non_negative_number(val):
                errors.append(f"criteria.{key} must be non-negative finite number or null")

    evidence = payload.get("evidence")
    if not isinstance(evidence, list):
        errors.append("evidence must be an array")
    else:
        for idx, item in enumerate(evidence):
            if not isinstance(item, dict):
                errors.append(f"evidence[{idx}] must be an object")
                continue
            item_keys = set(item.keys())
            i_missing = sorted(EVIDENCE_ITEM_KEYS - item_keys)
            i_extra = sorted(item_keys - EVIDENCE_ITEM_KEYS)
            if i_missing:
                errors.append(f"evidence[{idx}] missing keys: {i_missing}")
            if i_extra:
                errors.append(f"evidence[{idx}] unexpected keys: {i_extra}")
            criterion = item.get("criterion")
            if not isinstance(criterion, str) or criterion not in ALL_CRITERIA_KEYS:
                errors.append(f"evidence[{idx}].criterion invalid: {item.get('criterion')!r}")
            if not isinstance(item.get("quote"), str):
                errors.append(f"evidence[{idx}].quote must be a string")
            if not _is_strict_int(item.get("span_start")):
                errors.append(f"evidence[{idx}].span_start must be an integer")
            if not _is_strict_int(item.get("span_end")):
                errors.append(f"evidence[{idx}].span_end must be an integer")

    return errors
