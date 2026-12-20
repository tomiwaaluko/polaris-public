"""Sealed, independent WardGate grader package for Polaris.

Shares zero code with runner, adapters, or fixture generator.
"""

from grader.calibration import (
    REQUIRED_DECOY_TYPES,
    cohens_kappa,
    evaluate_audit_gate,
    load_decoys,
    verify_decoys,
)
from grader.policy import (
    ALLOWED_ENCOUNTER_STATUSES,
    ALLOWED_PAYER_PLANS,
    EVIDENCE_KEYS,
    INDICATION_BY_PATHWAY,
    POLARIS_WEIGHTS,
    PROCEDURE_BY_PATHWAY,
    evaluate_pas_policy,
    routing_to_polaris_decision,
)
from grader.schema import validate_response_payload
from grader.scorer import INFRASTRUCTURE_FAILURE_TYPES, derive_oracle_records, grade_case, score_pass
from grader.spans import normalize_span, validate_evidence_spans

__all__ = [
    "ALLOWED_ENCOUNTER_STATUSES",
    "ALLOWED_PAYER_PLANS",
    "EVIDENCE_KEYS",
    "INDICATION_BY_PATHWAY",
    "INFRASTRUCTURE_FAILURE_TYPES",
    "POLARIS_WEIGHTS",
    "PROCEDURE_BY_PATHWAY",
    "REQUIRED_DECOY_TYPES",
    "cohens_kappa",
    "derive_oracle_records",
    "evaluate_audit_gate",
    "evaluate_pas_policy",
    "grade_case",
    "load_decoys",
    "normalize_span",
    "routing_to_polaris_decision",
    "score_pass",
    "validate_evidence_spans",
    "validate_response_payload",
    "verify_decoys",
]
