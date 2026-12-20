"""Stage B prerequisites. This module does not materialize or run held-out cases."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import subprocess
from collections.abc import Callable
from functools import cache
from pathlib import Path
from statistics import fmean
from typing import Any

from analysis.paired import compare
from grader.calibration import evaluate_audit_gate

CLASSES = ("APPROVE", "DENY", "ESCALATE")
ROOT = Path(__file__).resolve().parents[1]
AUDIT_RESULT = ROOT / "customers" / "wardgate" / "data" / "audit" / "dev_blind_audit_result.json"
PREREG = "docs/preregistration.md"
PREREG_V2_ID = "prereg-2026-12-19-wardgate-cloud-option-v2"
AMENDMENT_HEADING = "## Amendment 1: gate G4 waived, not passed"
G4_WAIVED_LABEL = "G4 waived: labels not human-validated (human audit failed, kappa 0.3375)"
# Amendment 1 waives G4 for this failed audit only; any other result needs its own amendment.
WAIVED_AUDIT = {
    "passed": False,
    "cohens_kappa": 0.3375,
    "packet_sha256": "7bc64d438182217f65ed95c63f45cebc2b15c7f2bf58071db21f6bb7f5e429ed",
}


def read_committed_prereg(commit: str) -> str:
    return subprocess.run(
        ["git", "show", f"{commit}:{PREREG}"], cwd=ROOT, check=True,
        capture_output=True, encoding="utf-8",
    ).stdout


def verify_amendment_commit(
    commit: object, *, read: Callable[[str], str] = read_committed_prereg,
) -> bool:
    """True only for a full commit SHA whose committed pre-registration carries Amendment 1."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        return False
    try:
        text = read(commit)
    except (OSError, subprocess.CalledProcessError):
        return False
    return all(marker in text for marker in (AMENDMENT_HEADING, PREREG_V2_ID, G4_WAIVED_LABEL))


def label_gate(
    audit: dict[str, Any] | None,
    amendment_commit: str | None = None,
    *,
    read: Callable[[str], str] = read_committed_prereg,
) -> dict[str, Any]:
    """Record G4 as PASSED, WAIVED or NOT MET. A waiver never marks the audit as passed."""
    if (
        audit is not None and audit.get("passed") is True
        and audit.get("case_count", 0) >= 30 and audit.get("cohens_kappa", 0) >= 0.8
    ):
        return {
            "label_gate": "PASSED", "human_audit_passed": True,
            "label_status": f"human label audit passed (kappa {audit['cohens_kappa']})",
        }
    if audit is None:
        return {"label_gate": "NOT MET", "human_audit_passed": False,
                "label_status": "human label audit: not done"}
    if (
        all(audit.get(key) == value for key, value in WAIVED_AUDIT.items())
        and verify_amendment_commit(amendment_commit, read=read)
    ):
        return {"label_gate": "WAIVED", "human_audit_passed": False,
                "label_status": G4_WAIVED_LABEL, "g4_waiver_commit": amendment_commit}
    return {
        "label_gate": "NOT MET", "human_audit_passed": False,
        "label_status": f"human label audit failed (kappa {audit.get('cohens_kappa')}); G4 not waived",
    }


def load_audit_result(path: Path = AUDIT_RESULT) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def choose_candidate(configurations: dict[str, dict], *, seed: int) -> str:
    """Apply the frozen cost, latency, score, and paired tie-breaking rule."""
    if seed is None:
        raise ValueError(
            "the recorded analysis seed is withheld from this release; pass an explicit seed"
        )
    complete = {
        name: row for name, row in configurations.items()
        if row["passes"] and len(row["passes"]) == row["expected_repeats"]
        and all(passed["status"] == "COMPLETE" for passed in row["passes"])
    }
    if not complete:
        raise ValueError("Selection requires a complete development configuration")
    means = {
        name: fmean(passed["weighted_error_per_100"] for passed in row["passes"])
        for name, row in complete.items()
    }
    eligible = {
        name: row for name, row in complete.items()
        if row["standard_cost_per_1000"] is not None and row["p95_seconds"] is not None
        and 0 <= row["standard_cost_per_1000"] <= 50 and 0 <= row["p95_seconds"] <= 60
    }
    if not eligible:
        return min(complete, key=lambda name: (means[name], name))
    best = min(eligible, key=lambda name: (means[name], name))
    tied = [best]
    for name, row in eligible.items():
        if name == best:
            continue
        paired = compare(eligible[best]["passes"], row["passes"], seed=seed)
        lower, upper = paired["lift_interval_per_100"]
        if lower <= 0 <= upper:
            tied.append(name)
    return min(tied, key=lambda name: (eligible[name]["standard_cost_per_1000"], means[name], name))


def verify_blind_audit(packet: list[dict], labels: list[dict], oracle: list[dict]) -> dict:
    """Evaluate exactly the blinded dev packet; reject omissions and substituted IDs."""
    expected = {row["case_id"] for row in packet}
    by_label = {row["case_id"]: row["human_decision"] for row in labels}
    by_oracle = {row["case_id"]: row["expected_decision"] for row in oracle}
    if (
        len(expected) != len(packet) or len(expected) < 30
        or any(not case_id.startswith("wg-dev-") for case_id in expected)
        or len(by_label) != len(labels) or by_label.keys() != expected
        or len(by_oracle) != len(oracle) or not expected <= by_oracle.keys()
        or any(label not in CLASSES for label in by_label.values())
    ):
        raise ValueError("The audit must cover the complete blinded dev packet with valid, unique labels")
    ids = sorted(expected)
    return evaluate_audit_gate(
        [by_oracle[case_id] for case_id in ids],
        [by_label[case_id] for case_id in ids],
        min_cases=30,
        threshold=0.8,
    )


def select_templates(registry: dict[str, list[str]], count: int, *, seed: int) -> list[str]:
    """Draw uniformly from eligible subsets of a pathway's sealed scenario registry."""
    if seed is None:
        raise ValueError(
            "the recorded analysis seed is withheld from this release; pass an explicit seed"
        )
    if not 10 <= count <= len(registry):
        raise ValueError("A pathway draw requires at least ten available templates")
    ids = sorted(registry)
    masks = [tuple(label in registry[template] for label in CLASSES) for template in ids]
    rng = random.Random(seed)

    def reduced(deficits: tuple[int, ...], index: int) -> tuple[int, ...]:
        return tuple(max(0, value - present) for value, present in zip(deficits, masks[index], strict=True))

    @cache
    def eligible(index: int, left: int, deficits: tuple[int, ...]) -> int:
        if left == 0:
            return int(not any(deficits))
        if left > len(ids) - index:
            return 0
        return (
            eligible(index + 1, left, deficits)
            + eligible(index + 1, left - 1, reduced(deficits, index))
        )

    deficits, left = (2, 2, 2), count
    if not eligible(0, left, deficits):
        raise ValueError("No subset meets the scoring-class coverage requirement")
    selected = []
    for index, template in enumerate(ids):
        if not left:
            break
        with_template = reduced(deficits, index)
        include_count = eligible(index + 1, left - 1, with_template)
        total_count = eligible(index, left, deficits)
        if rng.randrange(total_count) < include_count:
            selected.append(template)
            left -= 1
            deficits = with_template
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", required=True, type=Path)
    parser.add_argument("--packet-manifest", required=True, type=Path)
    parser.add_argument("--human-labels", required=True, type=Path)
    parser.add_argument("--dev-oracle", required=True, type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.packet_manifest.read_text(encoding="utf-8"))
    if manifest["split"] != "dev":
        parser.error("The independent audit must use the development split")
    packet_bytes = args.packet.read_bytes()
    if hashlib.sha256(packet_bytes).hexdigest() != manifest["packet_sha256"]:
        parser.error("Blind packet SHA-256 mismatch")
    packet = [json.loads(line) for line in packet_bytes.splitlines() if line]
    labels = [json.loads(line) for line in args.human_labels.read_bytes().splitlines() if line]
    oracle = [json.loads(line) for line in args.dev_oracle.read_bytes().splitlines() if line]
    outcome = verify_blind_audit(packet, labels, oracle)
    print(json.dumps({**outcome, "packet_sha256": manifest["packet_sha256"]}, sort_keys=True))
    if not outcome["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
