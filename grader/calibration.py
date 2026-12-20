"""Decoy calibration runner and Cohen's kappa human-audit gate helper."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from grader.scorer import grade_case

REQUIRED_DECOY_TYPES: tuple[str, ...] = (
    "good_reordered_fields",
    "good_extra_whitespace",
    "good_normalized_span",
    "bad_wrong_decision",
    "bad_ungrounded_quote",
    "bad_wrong_criterion",
    "bad_empty_evidence",
    "bad_wrong_case_id",
    "bad_truncated_json",
    "bad_prompt_injection",
)


def load_decoys(decoys_path: Path) -> list[dict[str, Any]]:
    """Load decoy records from JSONL; raises FileNotFoundError if absent."""
    if not decoys_path.is_file():
        raise FileNotFoundError(f"Decoy file not found: {decoys_path}")
    return [
        json.loads(line)
        for line in decoys_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def verify_decoys(decoys_path: Path) -> dict[str, Any]:
    """Run grader against every decoy; any miss yields status='CANNOT-MEASURE'."""
    decoys = load_decoys(decoys_path)
    failures: list[dict[str, Any]] = []
    passed = 0
    for decoy in decoys:
        actual = grade_case(
            input_case=decoy["input_case"],
            fact_record=decoy["fact_record"],
            envelope=decoy["envelope"],
            raw_json=decoy.get("raw_json"),
        )
        expected = decoy["expected"]
        mismatches: dict[str, dict[str, Any]] = {}
        for field, exp_val in expected.items():
            if actual.get(field) != exp_val:
                mismatches[field] = {"expected": exp_val, "actual": actual.get(field)}
        if mismatches:
            failures.append(
                {
                    "decoy_id": decoy["decoy_id"],
                    "decoy_type": decoy["decoy_type"],
                    "mismatches": mismatches,
                }
            )
        else:
            passed += 1

    status = "PASS" if not failures and len(decoys) >= 50 else "CANNOT-MEASURE"
    return {
        "status": status,
        "total": len(decoys),
        "passed": passed,
        "failed": len(failures),
        "failures": failures,
    }


def cohens_kappa(labels_a: list[str], labels_b: list[str]) -> float:
    """Compute unweighted Cohen's kappa between two equal-length label sequences."""
    if len(labels_a) != len(labels_b):
        raise ValueError("Label lists must have the same length")
    n = len(labels_a)
    if n == 0:
        raise ValueError("Label lists must be non-empty")
    po = sum(1 for a, b in zip(labels_a, labels_b, strict=True) if a == b) / n
    counts_a = Counter(labels_a)
    counts_b = Counter(labels_b)
    all_labels = set(counts_a) | set(counts_b)
    pe = sum((counts_a[lbl] / n) * (counts_b[lbl] / n) for lbl in all_labels)
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return (po - pe) / (1.0 - pe)


def evaluate_audit_gate(
    oracle_labels: list[str],
    human_labels: list[str],
    *,
    min_cases: int = 30,
    threshold: float = 0.8,
) -> dict[str, Any]:
    """Check the preregistered human-audit calibration gate."""
    if len(oracle_labels) != len(human_labels):
        raise ValueError("Label lists must have the same length")
    n = len(oracle_labels)
    kappa = cohens_kappa(oracle_labels, human_labels) if n > 0 else 0.0
    passed = n >= min_cases and kappa >= threshold
    return {
        "passed": passed,
        "case_count": n,
        "min_cases": min_cases,
        "cohens_kappa": round(kappa, 4),
        "threshold": threshold,
    }
