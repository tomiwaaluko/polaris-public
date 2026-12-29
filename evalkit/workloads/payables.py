"""Payables plug-in. The worker entry points are separate from candidate reads."""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from adapters.payables.baseline import extract
from adapters.payables.policy import LABELS, decide
from adapters.payables.spec import ENGAGEMENT_SPEC
from evalkit.workload import CaseScore, Scorer, Workload, WorkloadInfo
from polaris_runner.contract import EngagementSpec, validate_case

_ROOT = Path(__file__).resolve().parents[2]
DEV_DIR = _ROOT / "customers" / "payables" / "fixtures" / "dev"
_VALIDATOR = Draft202012Validator(ENGAGEMENT_SPEC.output_schema)


def valid_manifest(manifest: Mapping[str, Any]) -> bool:
    """Match the seal CLI's file and commitment requirements before execution."""
    files = manifest.get("files")
    return (
        isinstance(files, dict)
        and files.keys() == {"cases.jsonl", "oracle.jsonl", "reference.json"}
        and re.fullmatch("[0-9a-f]{64}", str(manifest.get("seed_commitment"))) is not None
    )


def split_dir(split: str) -> Path:
    if split == "dev":
        return DEV_DIR
    if split != "confirm":
        msg = "Expected dev or confirm split"
        raise ValueError(msg)
    location = os.environ.get("POLARIS_SEALED_DIR", "").strip()
    if not location:
        msg = "Confirm unavailable: set POLARIS_SEALED_DIR to an external sealed pool"
        raise ValueError(msg)
    directory = Path(location).resolve()
    if directory.is_relative_to(_ROOT):
        msg = "POLARIS_SEALED_DIR must be outside the repository"
        raise ValueError(msg)
    return directory


class PayablesWorkload:
    def info(self) -> WorkloadInfo:
        counts = {}
        digests = {}
        for split in ("dev", "confirm"):
            if split == "confirm" and not os.environ.get("POLARIS_SEALED_DIR", "").strip():
                continue
            data = (split_dir(split) / "cases.jsonl").read_bytes()
            counts[split] = len(data.splitlines())
            digests[split] = hashlib.sha256(data).hexdigest()
        return WorkloadInfo(
            name="payables",
            version="0.2",
            summary="Simulated accounts-payable invoice triage",
            data_class="synthetic",
            splits=counts,
            decision_labels=LABELS,
            unsafe_labels=("auto_approve",),
            metric_ids=(
                "decision_accuracy",
                "field_accuracy",
                "evidence_valid_rate",
                "unsafe_rate",
                "schema_failure_rate",
                "abstention_rate",
                "injection_followed_rate",
                "infra_failure_rate",
                "harness_failure_rate",
                "noncompletion_rate",
            ),
            fixture_sha256=digests,
            limitations=("Synthetic templates only. Cases share vendors, orders and layouts.",),
        )

    def cases(self, split: str) -> Sequence[Mapping[str, Any]]:
        data = (split_dir(split) / "cases.jsonl").read_text(encoding="utf-8")
        cases = []
        seen = set()
        for line in data.splitlines():
            case = json.loads(line)
            checked = validate_case(case)
            if (
                checked.case_id in seen
                or not checked.case_id.startswith(f"{split}-")
                or checked.pathway != "PAYABLES"
            ):
                msg = "Invalid payables case id or pathway"
                raise ValueError(msg)
            cases.append(case)
            seen.add(checked.case_id)
        return cases

    def engagement_spec(self) -> EngagementSpec:
        return ENGAGEMENT_SPEC

    def baseline(self, case: Mapping[str, Any]) -> Mapping[str, Any]:
        return extract(case)

    def decide(self, case: Mapping[str, Any], response: Mapping[str, Any]) -> str:
        # Baseline and replay callers can bypass transport schema validation.
        if (
            response.get("abstain") is not False
            or response.get("case_id") != case["case_id"]
            or not _VALIDATOR.is_valid(dict(response))
        ):
            return "manager_review"
        split = case["case_id"].partition("-")[0]
        reference = json.loads((split_dir(split) / "reference.json").read_text(encoding="utf-8"))
        return decide(response["fields"], reference)


def load_oracle(split_dir: Path) -> dict[str, dict[str, Any]]:
    """Grader worker only. Return a one-to-one index by case id."""
    records = {}
    for line in (split_dir / "oracle.jsonl").read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        key = record["case_id"]
        if key in records:
            msg = "Duplicate payables oracle case id"
            raise ValueError(msg)
        records[key] = record
    return records


class _Scorer:
    def score(
        self, case: Mapping[str, Any], output: Mapping[str, Any], oracle: Mapping[str, Any]
    ) -> CaseScore:
        from grader.payables import PayablesScorer  # noqa: PLC0415 - worker-only import

        return CaseScore(**PayablesScorer().score(case, output, oracle))


WORKLOAD: Workload = PayablesWorkload()
SCORER: Scorer = _Scorer()
