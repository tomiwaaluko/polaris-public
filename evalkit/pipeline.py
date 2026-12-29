"""Shared, workload-agnostic evaluation pipeline implementing ``evalkit.service.EvalService``."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from evalkit import decide as decide_mod
from evalkit import registry
from evalkit.arms import (
    DEFAULT_CLAUDE_MAX_TOKENS,
    ArmResult,
    TransportFactory,
    execute_arm,
    measurement_mode,
)
from evalkit.metrics import compute_arm_metrics, paired_cluster_bootstrap, quantile
from evalkit.plan import EvalPlan
from evalkit.service import Authorization
from evalkit.workload import Workload
from grader.locate import locate_quote
from polaris_runner.contract import Envelope, PayloadError, validate_case
from polaris_runner.pricing import (
    PICO_PER_USD,
    PRICE_SNAPSHOT_DATE,
    PRICE_SOURCE_URL,
    PRICES,
    worst_case_picousd,
)

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9_-]{8,}|Bearer\s+\S+|[A-Za-z0-9_-]{40,})")
_FORBIDDEN_LABEL_KEYS = frozenset(
    {
        "oracle",
        "expected",
        "expected_decision",
        "label",
        "labels",
        "ground_truth",
        "truth",
        "decision",
        "family",
        "stratum",
        "template_id",
        "injection",
        "injection_case",
        "injection_spans",
        "criterion_spans",
        "unsafe",
        "facts",
    }
)
_MANIFEST_REQUIRED_KEYS = frozenset({"workload", "version", "split", "files"})
_FRAMING_OVERHEAD_TOKENS = 256


def _redact(text: str, *, max_len: int = 240) -> str:
    first_line = text.splitlines()[0] if text else ""
    cleaned = _SECRET_RE.sub("[REDACTED]", first_line)
    return cleaned[:max_len]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _format_picousd(amount_pico: int) -> str:
    if amount_pico == 0:
        return "0"
    return format((Decimal(amount_pico) / PICO_PER_USD).normalize(), "f")


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    encoded = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    tmp.write_bytes(encoded.encode("utf-8"))
    tmp.replace(path)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
    return rows


def _record_quote(
    located: dict[str, dict[str, Any]],
    note: str,
    key: str,
    quote: str,
    occurrence: object = None,
) -> None:
    occ = occurrence if isinstance(occurrence, int) and not isinstance(occurrence, bool) else None
    loc = locate_quote(note, quote, occurrence=occ)
    located[key] = {"status": loc.status, "start": loc.start, "end": loc.end}


def _locate_quote_list(located: dict[str, dict[str, Any]], note: str, evidence: object) -> None:
    if not isinstance(evidence, list):
        return
    for idx, item in enumerate(evidence):
        if isinstance(item, Mapping) and isinstance(item.get("quote"), str):
            name = str(item.get("criterion") or item.get("field") or f"evidence[{idx}]")
            _record_quote(located, note, name, item["quote"], item.get("occurrence"))


def _locate_quotes(note: str, response: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    """Locate quotations found in a structured response against ``note``."""
    located: dict[str, dict[str, Any]] = {}
    _locate_quote_list(located, note, response.get("evidence"))
    fields_map = response.get("fields")
    if isinstance(fields_map, Mapping):
        for name, item in fields_map.items():
            if isinstance(item, Mapping) and isinstance(item.get("quote"), str):
                _record_quote(located, note, str(name), item["quote"], item.get("occurrence"))
    for key, value in response.items():
        if key in ("evidence", "fields"):
            continue
        if isinstance(value, Mapping) and isinstance(value.get("quote"), str):
            _record_quote(located, note, str(key), value["quote"], value.get("occurrence"))
        elif isinstance(value, str) and (key == "quote" or key.endswith("_quote")):
            _record_quote(located, note, str(key), value)
    return located


def _build_output_record(
    *,
    run_id: str,
    arm: str,
    case: Mapping[str, Any],
    envelope: Envelope,
    workload: Workload,
) -> dict[str, Any]:
    response = envelope.get("response")
    decision: str | None = None
    located: dict[str, dict[str, Any]] = {}
    if isinstance(response, Mapping):
        decision = workload.decide(case, response)
        located = _locate_quotes(str(case["note"]), response)
    return {
        "run_id": run_id,
        "arm": arm,
        "case_id": str(envelope["case_id"]),
        "envelope": dict(envelope),
        "decision": decision,
        "located": located,
    }


def _check_manifest(
    split_dir: Path,
    workload: str,
    split: str,
    expected_version: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    checks: list[dict[str, Any]] = []
    manifest_path = split_dir / "manifest.json"
    if not manifest_path.is_file():
        checks.append(
            {"name": "manifest_exists", "passed": False, "detail": "manifest.json missing"}
        )
        return checks, None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        checks.append(
            {"name": "manifest_exists", "passed": False, "detail": _redact(type(exc).__name__)}
        )
        return checks, None
    if not isinstance(manifest, dict) or not _MANIFEST_REQUIRED_KEYS.issubset(manifest.keys()):
        checks.append(
            {
                "name": "manifest_exists",
                "passed": False,
                "detail": "manifest missing required keys",
            }
        )
        return checks, None
    checks.append({"name": "manifest_exists", "passed": True, "detail": "ok"})
    checks.append(
        {
            "name": "manifest_workload_matches",
            "passed": manifest["workload"] == workload,
            "detail": f"expected {workload!r}, got {manifest['workload']!r}",
        }
    )
    checks.append(
        {
            "name": "manifest_split_matches",
            "passed": manifest["split"] == split,
            "detail": f"expected {split!r}, got {manifest['split']!r}",
        }
    )
    if expected_version is not None:
        checks.append(
            {
                "name": "manifest_version_matches",
                "passed": manifest["version"] == expected_version,
                "detail": f"expected {expected_version!r}, got {manifest['version']!r}",
            }
        )
    validator = getattr(registry.load_module(workload), "valid_manifest", None)
    if validator is not None:
        checks.append(
            {
                "name": "manifest_contract",
                "passed": validator(manifest),
                "detail": "workload file set and seed commitment",
            }
        )
    return checks, manifest


def _check_manifest_covers_split(split_dir: Path, files: object) -> dict[str, Any]:
    """Every file in the split, and both cases and oracle, must be hashed by the manifest."""
    listed = set(files) if isinstance(files, Mapping) else set()
    present = {p.name for p in split_dir.iterdir() if p.is_file() and p.name != "manifest.json"}
    missing = sorted(({"cases.jsonl", "oracle.jsonl"} | present) - listed)
    return {
        "name": "manifest_covers_split",
        "passed": not missing,
        "detail": "ok" if not missing else f"not hashed by the manifest: {missing}",
    }


def _check_manifest_hashes(split_dir: Path, files: object) -> dict[str, Any]:
    if not isinstance(files, Mapping) or not files:
        return {"name": "manifest_hashes", "passed": False, "detail": "manifest files map empty"}
    bad: list[str] = []
    for rel_name, expected in files.items():
        if (
            not isinstance(rel_name, str)
            or "/" in rel_name
            or "\\" in rel_name
            or rel_name in ("", ".", "..")
        ):
            bad.append(f"invalid filename {rel_name!r}")
            continue
        target = split_dir / rel_name
        if not target.is_file():
            bad.append(f"missing {rel_name}")
            continue
        if not isinstance(expected, str) or _sha256_file(target) != expected:
            bad.append(f"hash mismatch for {rel_name}")
    return {
        "name": "manifest_hashes",
        "passed": not bad,
        "detail": "ok" if not bad else "; ".join(bad),
    }


def _inspect_cases_file(cases_path: Path) -> tuple[str | None, int, list[dict[str, Any]]]:
    if not cases_path.is_file():
        missing = [
            {"name": name, "passed": False, "detail": "cases.jsonl missing"}
            for name in ("cases_schema", "no_label_keys", "case_id_unique", "cases_non_empty")
        ]
        return None, 0, missing
    cases_sha256 = _sha256_file(cases_path)
    case_count = 0
    schema_errors: list[str] = []
    label_key_hits: list[str] = []
    seen_ids: set[str] = set()
    duplicate_ids: list[str] = []
    with cases_path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except ValueError:
                schema_errors.append(f"line {line_no}: invalid JSON")
                continue
            if not isinstance(obj, dict):
                schema_errors.append(f"line {line_no}: not an object")
                continue
            hits = sorted(set(obj.keys()) & _FORBIDDEN_LABEL_KEYS)
            if hits:
                label_key_hits.append(f"line {line_no}: forbidden keys {hits}")
            try:
                checked = validate_case(obj)
            except PayloadError as exc:
                schema_errors.append(f"line {line_no}: {exc}")
                continue
            case_count += 1
            if checked.case_id in seen_ids:
                duplicate_ids.append(checked.case_id)
            else:
                seen_ids.add(checked.case_id)
    dups = sorted(set(duplicate_ids))[:5]
    return (
        cases_sha256,
        case_count,
        [
            {
                "name": "cases_schema",
                "passed": not schema_errors,
                "detail": "ok" if not schema_errors else "; ".join(schema_errors[:5]),
            },
            {
                "name": "no_label_keys",
                "passed": not label_key_hits,
                "detail": "ok" if not label_key_hits else "; ".join(label_key_hits[:5]),
            },
            {
                "name": "case_id_unique",
                "passed": not duplicate_ids,
                "detail": "ok" if not duplicate_ids else f"duplicates: {dups}",
            },
            {
                "name": "cases_non_empty",
                "passed": case_count > 0,
                "detail": f"{case_count} cases",
            },
        ],
    )


def _record_output_telemetry(
    out: Mapping[str, Any] | None,
    stop_reasons: Counter[str],
    latencies: list[float],
) -> int:
    if not out:
        return 0
    env = out.get("envelope") or {}
    cost_pico = 0
    usage = env.get("usage")
    if isinstance(usage, Mapping):
        sr = usage.get("stop_reason")
        if sr:
            stop_reasons[str(sr)] += 1
        pico = usage.get("cost_picousd")
        if isinstance(pico, int) and not isinstance(pico, bool):
            cost_pico = pico
    lat = env.get("latency_s")
    if isinstance(lat, (int, float)) and not isinstance(lat, bool):
        latencies.append(float(lat))
    return cost_pico


def _diagnose_arm(
    arm_name: str,
    arm_scores: list[dict[str, Any]],
    outputs_by_arm_case: Mapping[tuple[str, str], dict[str, Any]],
    summary_arm: Mapping[str, Any],
    *,
    split: str,
    remaining_examples: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    failure_classes: Counter[str] = Counter()
    stop_reasons: Counter[str] = Counter()
    evidence_failures: Counter[str] = Counter()
    examples: list[dict[str, Any]] = []
    schema_errors = 0
    latencies: list[float] = []
    cost_pico = 0

    for s in arm_scores:
        fc = s.get("failure_class")
        if fc:
            failure_classes[str(fc)] += 1
            if fc in ("model:invalid_json", "model:schema_violation", "model:truncated"):
                schema_errors += 1
        if s.get("completed") and s.get("evidence_valid") is False:
            evidence_failures["invalid_evidence"] += 1
        out = outputs_by_arm_case.get((arm_name, str(s["case_id"])))
        cost_pico += _record_output_telemetry(out, stop_reasons, latencies)
        is_issue = bool(fc or s.get("unsafe") or s.get("evidence_valid") is False)
        if split == "dev" and len(examples) < remaining_examples and is_issue:
            reason = str(fc) if fc else ("unsafe" if s.get("unsafe") else "invalid_evidence")
            env = (out.get("envelope") or {}) if out else {}
            raw_excerpt = str(env.get("failure") or (out.get("decision") if out else "") or "")
            examples.append(
                {
                    "case_id": str(s["case_id"]),
                    "arm": arm_name,
                    "failure": reason,
                    "excerpt": _redact(raw_excerpt, max_len=120),
                }
            )

    arm_cost = summary_arm.get("cost_usd", _format_picousd(cost_pico))
    return (
        {
            "cases": len(arm_scores),
            "failure_classes": dict(sorted(failure_classes.items())),
            "stop_reasons": dict(sorted(stop_reasons.items())),
            "schema_errors": schema_errors,
            "evidence_failures": dict(sorted(evidence_failures.items())),
            "cost_usd": str(arm_cost),
            "latency_p50_s": quantile(latencies, 0.5),
            "latency_p95_s": quantile(latencies, 0.95),
        },
        examples,
    )


def _check_idempotent_summary(
    summary_path: Path,
    *,
    run_id: str,
    config_hash: str,
    dataset_digest: str | None,
    authorization: Authorization,
) -> dict[str, Any] | None:
    if not summary_path.is_file():
        return None
    stored = json.loads(summary_path.read_text(encoding="utf-8"))
    if stored.get("config_hash") != config_hash:
        msg = f"run_id {run_id!r} already exists with a different config_hash"
        raise ValueError(msg)
    if stored.get("run_id") != run_id:
        msg = f"run_dir already belongs to run_id {stored.get('run_id')!r}"
        raise ValueError(msg)
    if stored.get("status") != "failed" and stored.get("dataset_manifest_sha256") != (
        dataset_digest
    ):
        # The same plan over a different pool is a different measurement: never hand
        # back, or resume, a run scored on other data.
        msg = f"run_id {run_id!r} was measured on a different dataset"
        raise ValueError(msg)
    status = stored.get("status")
    if status == "completed" or (status == "offline-only" and not authorization.live_allowed):
        return stored
    return None


def _ensure_plan_file(
    plan_path: Path,
    *,
    run_id: str,
    config_hash: str,
    dataset_digest: str,
    plan: EvalPlan,
) -> None:
    if plan_path.is_file():
        existing_plan = json.loads(plan_path.read_text(encoding="utf-8"))
        if existing_plan.get("run_id") != run_id:
            msg = "plan.json belongs to a different run_id"
            raise ValueError(msg)
        if (
            existing_plan.get("config_hash") != config_hash
            or existing_plan.get("plan") != plan.to_dict()
        ):
            msg = f"plan.json in {plan_path.parent} has mismatched config_hash"
            raise ValueError(msg)
        if existing_plan.get("dataset_manifest_sha256") != dataset_digest:
            msg = f"plan.json in {plan_path.parent} was started on a different dataset"
            raise ValueError(msg)
        return
    _write_json_atomic(
        plan_path,
        {
            "run_id": run_id,
            "config_hash": config_hash,
            "dataset_manifest_sha256": dataset_digest,
            "plan": plan.to_dict(),
        },
    )


def _resolve_dataset(
    resolve: Any,  # noqa: ANN401 - the registry hook or a test override
    plan: EvalPlan,
) -> tuple[Path | None, str | None, Exception | None]:
    """Locate the split and digest its manifest; a failure is returned, not raised."""
    try:
        split_dir = Path(resolve(plan.workload, plan.split))
        return split_dir, _sha256_file(split_dir / "manifest.json"), None
    except (OSError, ValueError) as exc:
        return None, None, exc


def _check_workload_serves_split(plan: EvalPlan, split_dir: Path) -> None:
    """The cases the arms receive must be exactly the cases in the graded directory."""
    wl = registry.load_workload(plan.workload)
    served = [dict(c) for c in wl.cases(plan.split)]
    lines = (split_dir / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    on_disk = [json.loads(line) for line in lines if line.strip()]
    if served != on_disk:
        msg = (
            f"workload {plan.workload!r} serves different {plan.split} cases than the "
            "directory being validated and graded"
        )
        raise ValueError(msg)


def _load_prior_outputs(
    outputs_path: Path, *, run_id: str, plan: EvalPlan
) -> dict[tuple[str, str], dict[str, Any]]:
    """Load checkpointed outputs for a resume, refusing anything that is not this run's.

    A record from another run, or a second record for the same (arm, case), means the
    run directory was reused or edited. Resuming over it would score cases twice or mix
    runs, so the run fails closed instead.
    """
    prior_by_arm_case: dict[tuple[str, str], dict[str, Any]] = {}
    if not outputs_path.is_file():
        return prior_by_arm_case
    allowed = {a.name for a in plan.arms}
    assigned = set(_assigned_case_ids(plan))
    for rec in _read_jsonl(outputs_path):
        if rec.get("run_id") != run_id:
            msg = f"outputs.jsonl holds a record from run_id {rec.get('run_id')!r}"
            raise ValueError(msg)
        arm_name = str(rec.get("arm", ""))
        case_id = str(rec.get("case_id", ""))
        if arm_name not in allowed or case_id not in assigned:
            msg = "outputs.jsonl holds an unassigned arm or case_id"
            raise ValueError(msg)
        if rec.get("envelope", {}).get("case_id") != case_id:
            msg = "outputs.jsonl envelope does not match its assignment"
            raise ValueError(msg)
        if (arm_name, case_id) in prior_by_arm_case:
            msg = f"outputs.jsonl holds two records for arm {arm_name!r}, case {case_id!r}"
            raise ValueError(msg)
        prior_by_arm_case[(arm_name, case_id)] = rec
    return prior_by_arm_case


def _assigned_case_ids(plan: EvalPlan) -> list[str]:
    """The case IDs a plan assigns to every arm, in order (``max_cases`` from the split)."""
    wl = registry.load_workload(plan.workload)
    return [str(c["case_id"]) for c in list(wl.cases(plan.split))[: plan.max_cases]]


def _coverage_problem(
    assigned: list[str],
    scores: list[dict[str, Any]],
    outputs: list[dict[str, Any]],
) -> str | None:
    """Explain why an arm lacks exactly one output and one score per assigned case."""
    for kind, rows in (("output", outputs), ("score", scores)):
        ids = [str(r.get("case_id", "")) for r in rows]
        dupes = [i for i, count in Counter(ids).items() if count > 1]
        if dupes:
            return f"{len(dupes)} case(s) with more than one {kind}"
        missing = set(assigned) - set(ids)
        extra = set(ids) - set(assigned)
        if missing or extra:
            return (
                f"{kind}s do not match the assigned cases "
                f"({len(missing)} missing, {len(extra)} unassigned)"
            )
    return None


def _enforce_coverage(
    plan: EvalPlan,
    arm_results: dict[str, ArmResult],
    scores_by_arm: Mapping[str, list[dict[str, Any]]],
    outputs_by_arm: Mapping[str, list[dict[str, Any]]],
) -> dict[str, ArmResult]:
    """Fail any completed arm that does not score every assigned case exactly once.

    Metrics use the arm's own scores as N, so a dropped or duplicated case would silently
    change the denominator. Protocol v0.2 counts every assigned case; an arm that cannot
    show that is failed with a harness reason instead of being measured.
    """
    assigned = _assigned_case_ids(plan)
    checked = dict(arm_results)
    for name, res in arm_results.items():
        if res.status != "completed":
            continue
        problem = _coverage_problem(
            assigned, list(scores_by_arm.get(name, [])), list(outputs_by_arm.get(name, []))
        )
        if problem is not None:
            checked[name] = replace(
                res, status="failed", reason=f"harness:coverage_mismatch: {problem}"
            )
    return checked


class Pipeline:
    """Workload-agnostic evaluation pipeline implementing ``evalkit.service.EvalService``."""

    def __init__(
        self,
        *,
        root: Path = registry.REPO_ROOT,
        split_dirs: Mapping[str, Mapping[str, Path]] | None = None,
        transport_factory: TransportFactory | None = None,
        local_compose_file: str | None = None,
        bootstrap_resamples: int = 10_000,
        min_cases: int = decide_mod.MIN_CASES_DEFAULT,
        min_families: int = decide_mod.MIN_FAMILIES_DEFAULT,
    ) -> None:
        self._root = Path(root).resolve()
        self._split_dirs = {
            w: {s: Path(p) for s, p in splits.items()} for w, splits in (split_dirs or {}).items()
        }
        self._transport_factory = transport_factory
        self._local_compose_file = local_compose_file
        self._bootstrap_resamples = bootstrap_resamples
        self._min_cases = min_cases
        self._min_families = min_families

    def _resolve_split_dir(self, workload: str, split: str) -> Path:
        overrides = self._split_dirs.get(workload)
        return registry.resolve_split_dir(
            workload,
            split,
            root=self._root,
            overrides=overrides,
        )

    def workloads(self) -> list[dict[str, Any]]:
        """Return public ``WorkloadInfo`` dicts for every loadable registered workload."""
        out: list[dict[str, Any]] = []
        for name in registry.available():
            try:
                wl = registry.load_workload(name)
            except ModuleNotFoundError:
                # Built-in workloads owned by other workstreams may not be present yet.
                if name in registry.BUILTIN_WORKLOADS:
                    continue
                raise
            raw = asdict(wl.info())
            raw["splits"] = dict(raw["splits"])
            raw["fixture_sha256"] = dict(raw["fixture_sha256"])
            raw["decision_labels"] = list(raw["decision_labels"])
            raw["unsafe_labels"] = list(raw["unsafe_labels"])
            raw["metric_ids"] = list(raw["metric_ids"])
            raw["limitations"] = list(raw["limitations"])
            out.append(raw)
        return out

    def _preflight_dataset(
        self,
        plan: EvalPlan,
        split_dir: Path | None,
        resolve_error: Exception | None,
    ) -> Path:
        """Refuse to measure unless the split resolves, validates and is what the workload reads."""
        if resolve_error is not None or split_dir is None:
            raise resolve_error or ValueError("dataset unavailable")
        validation = self.validate_dataset(plan.workload, plan.split)
        if not validation["ok"]:
            failed = [c["name"] for c in validation["checks"] if not c["passed"]]
            msg = f"dataset validation failed: {failed}"
            raise ValueError(msg)
        if plan.split == "confirm" and validation["cases"] != plan.max_cases:
            msg = "confirm split size differs from the frozen case count"
            raise ValueError(msg)
        _check_workload_serves_split(plan, split_dir)
        return split_dir

    def validate_dataset(self, workload: str, split: str) -> dict[str, Any]:
        """Validate manifest, file hashes, public case schema, uniqueness, and leakage."""
        split_dir = self._resolve_split_dir(workload, split)
        wl = registry.load_workload(workload)
        checks, manifest = _check_manifest(split_dir, workload, split, wl.info().version)
        if manifest is not None:
            checks.append(_check_manifest_hashes(split_dir, manifest.get("files")))
            checks.append(_check_manifest_covers_split(split_dir, manifest.get("files")))

        oracle_path = split_dir / "oracle.jsonl"
        oracle_exists = oracle_path.is_file() and oracle_path.stat().st_size > 0
        checks.append(
            {
                "name": "oracle_present",
                "passed": oracle_exists,
                "detail": "ok" if oracle_exists else "oracle.jsonl missing or empty",
            }
        )
        cases_sha256, case_count, case_checks = _inspect_cases_file(split_dir / "cases.jsonl")
        checks.extend(case_checks)

        return {
            "ok": all(c["passed"] for c in checks),
            "workload": workload,
            "split": split,
            "cases": case_count,
            "fixture_sha256": cases_sha256,
            "checks": checks,
        }

    def estimate_cost(self, plan: EvalPlan) -> dict[str, Any]:
        """Return conservative upper-bound cost estimates per arm and in total."""
        wl = registry.load_workload(plan.workload)
        spec = wl.engagement_spec()
        # Enforce POLARIS_SEALED_DIR for confirm splits (never fall back to dev).
        self._resolve_split_dir(plan.workload, plan.split)
        cases = list(wl.cases(plan.split))[: plan.max_cases]
        n_cases = len(cases)
        max_note_len = max((len(str(c.get("note", ""))) for c in cases), default=0)
        note_tokens = math.ceil(max_note_len / 4)
        sys_tokens = math.ceil(len(spec.system_prompt) / 4)
        schema_tokens = math.ceil(len(json.dumps(spec.output_schema)) / 4)
        input_token_bound = note_tokens + sys_tokens + schema_tokens + _FRAMING_OVERHEAD_TOKENS

        per_arm: dict[str, dict[str, Any]] = {}
        total_pico = 0
        for arm in plan.arms:
            if arm.kind == "baseline":
                per_arm[arm.name] = {
                    "cases": n_cases,
                    "usd_upper": "0",
                    "basis": "model-free baseline",
                }
            elif arm.kind == "mock":
                per_arm[arm.name] = {
                    "cases": n_cases,
                    "usd_upper": "0",
                    "basis": "mock pipeline test (no API calls)",
                }
            elif arm.kind == "local":
                per_arm[arm.name] = {
                    "cases": n_cases,
                    "usd_upper": "0",
                    "basis": "local inference (no API fee)",
                }
            elif arm.kind == "claude":
                if arm.model not in PRICES:
                    msg = f"no documented price for model {arm.model!r}"
                    raise ValueError(msg)
                max_tokens = arm.max_tokens or DEFAULT_CLAUDE_MAX_TOKENS
                per_case_pico = worst_case_picousd(
                    arm.model,
                    input_token_bound=input_token_bound,
                    max_tokens=max_tokens,
                    batch=False,
                    cache="off",
                )
                arm_pico = per_case_pico * n_cases
                total_pico += arm_pico
                per_arm[arm.name] = {
                    "cases": n_cases,
                    "usd_upper": _format_picousd(arm_pico),
                    "basis": (
                        f"{n_cases} cases x ({input_token_bound} input tok bound + "
                        f"{max_tokens} max_tokens) at {arm.model} rates (incl. 1.1x multiplier)"
                    ),
                }

        return {
            "per_arm": per_arm,
            "total_usd_upper": _format_picousd(total_pico),
            "pricing_source": f"{PRICE_SOURCE_URL} (snapshot {PRICE_SNAPSHOT_DATE})",
        }

    def _run_grade_worker(
        self,
        *,
        workload: str,
        split_dir: Path,
        outputs_path: Path,
        scores_path: Path,
    ) -> int:
        worker_script = self._root / "evalkit" / "grade_worker.py"
        argv = [
            sys.executable,
            "-I",
            str(worker_script),
            "--root",
            str(self._root),
            "--workload",
            workload,
            "--split-dir",
            str(split_dir),
            "--outputs",
            str(outputs_path),
            "--out",
            str(scores_path),
            "--scorer-module",
            registry.module_path(workload),
        ]
        proc = subprocess.run(argv, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            detail = _redact(proc.stderr or proc.stdout or f"exit {proc.returncode}")
            msg = f"grade worker failed: {detail}"
            raise RuntimeError(msg)
        receipt = json.loads(proc.stdout.strip().splitlines()[-1])
        if not receipt.get("ok"):
            msg = f"grade worker reported failure: {_redact(str(receipt.get('error', '')))}"
            raise RuntimeError(msg)
        return int(receipt["worker_pid"])

    def _compute_status(
        self,
        arm_results: Mapping[str, ArmResult],
        plan: EvalPlan,
    ) -> str:
        statuses = {r.status for r in arm_results.values()}
        if "failed" in statuses:
            return "failed"
        if "blocked" in statuses:
            executed = [r for r in arm_results.values() if r.status == "completed"]
            if not executed:
                return "blocked"
            kinds = {a.name: a.kind for a in plan.arms}
            if all(kinds[r.arm] in ("baseline", "mock") for r in executed):
                return "offline-only"
            return "partial"
        return "completed"

    def _execute_plan_arms(
        self,
        plan: EvalPlan,
        *,
        run_id: str,
        run_dir: Path,
        authorization: Authorization,
        outputs_path: Path,
        prior_by_arm_case: dict[tuple[str, str], dict[str, Any]],
    ) -> dict[str, ArmResult]:
        wl = registry.load_workload(plan.workload)
        spec = wl.engagement_spec()
        cases = list(wl.cases(plan.split))[: plan.max_cases]
        arm_results: dict[str, ArmResult] = {}
        outputs_path.parent.mkdir(parents=True, exist_ok=True)
        with outputs_path.open("a", encoding="utf-8", newline="\n") as out_handle:
            for arm in plan.arms:
                existing_envs: dict[str, Envelope] = {
                    cid: rec["envelope"]
                    for (aname, cid), rec in prior_by_arm_case.items()
                    if aname == arm.name and isinstance(rec.get("envelope"), Mapping)
                }

                def _checkpoint(
                    case: Mapping[str, Any],
                    env: Envelope,
                    _arm_name: str = arm.name,
                ) -> None:
                    record = _build_output_record(
                        run_id=run_id, arm=_arm_name, case=case, envelope=env, workload=wl
                    )
                    line = (
                        json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
                        + "\n"
                    )
                    out_handle.write(line)
                    out_handle.flush()
                    os.fsync(out_handle.fileno())
                    prior_by_arm_case[(_arm_name, record["case_id"])] = record

                try:
                    res = execute_arm(
                        arm,
                        plan,
                        wl,
                        spec,
                        cases,
                        run_dir=run_dir,
                        authorization=authorization,
                        existing=existing_envs,
                        on_envelope=_checkpoint,
                        transport_factory=self._transport_factory,
                        local_compose_file=self._local_compose_file,
                    )
                except Exception as exc:  # noqa: BLE001 - capture and redact arm errors
                    res = ArmResult(
                        arm=arm.name,
                        status="failed",
                        measurement_mode=measurement_mode(arm.kind),
                        envelopes=[],
                        cost_picousd=0,
                        reason=f"{type(exc).__name__}: {_redact(str(exc))}",
                    )
                arm_results[arm.name] = res
        return arm_results

    def _summarize_run(
        self,
        plan: EvalPlan,
        *,
        run_id: str,
        config_hash: str,
        arm_results: Mapping[str, ArmResult],
        scores_by_arm: Mapping[str, list[dict[str, Any]]],
        outputs_by_arm: Mapping[str, list[dict[str, Any]]],
        worker_pid: int | None,
        artifacts: dict[str, str],
    ) -> dict[str, Any]:
        arms_summary: dict[str, dict[str, Any]] = {}
        for arm in plan.arms:
            res = arm_results[arm.name]
            entry: dict[str, Any] = {
                "status": res.status,
                "measurement_mode": res.measurement_mode,
                "pipeline_test_only": res.measurement_mode == "mock",
                "cost_usd": res.cost_usd,
                "metrics": (
                    compute_arm_metrics(
                        scores_by_arm.get(arm.name, []),
                        outputs_by_arm.get(arm.name, []),
                        mode=res.measurement_mode,
                    )
                    if res.status == "completed"
                    else None
                ),
            }
            if res.reason is not None:
                entry["reason"] = res.reason
            arms_summary[arm.name] = entry

        rule = plan.decision_rule
        paired: dict[str, Any] | None = None
        if (
            arm_results[rule.candidate_arm].status == "completed"
            and arm_results[rule.reference_arm].status == "completed"
        ):
            paired = paired_cluster_bootstrap(
                scores_by_arm.get(rule.candidate_arm, []),
                scores_by_arm.get(rule.reference_arm, []),
                candidate_arm=rule.candidate_arm,
                reference_arm=rule.reference_arm,
                primary_metric=rule.primary_metric,
                seed=plan.seed,
                resamples=self._bootstrap_resamples,
            )

        return {
            "run_id": run_id,
            "config_hash": config_hash,
            "workload": plan.workload,
            "split": plan.split,
            "status": self._compute_status(arm_results, plan),
            "worker_pid": worker_pid,
            "arms": arms_summary,
            "paired_comparison": paired,
            "artifacts": artifacts,
        }

    def run(
        self,
        plan: EvalPlan,
        *,
        run_id: str,
        run_dir: Path,
        authorization: Authorization,
    ) -> dict[str, Any]:
        """Execute or resume a frozen evaluation plan. Idempotent per ``run_id``."""
        if not _SAFE_ID_RE.fullmatch(run_id):
            msg = f"invalid run_id: {run_id!r}"
            raise ValueError(msg)
        run_dir = Path(run_dir)
        run_dir.mkdir(parents=True, exist_ok=True)
        config_hash = plan.config_hash()

        plan_path = run_dir / "plan.json"
        outputs_path = run_dir / "outputs.jsonl"
        scores_path = run_dir / "scores.jsonl"
        summary_path = run_dir / "summary.json"
        artifacts = {
            "plan": str(plan_path),
            "outputs": str(outputs_path),
            "scores": str(scores_path),
            "summary": str(summary_path),
        }

        split_dir, dataset_digest, resolve_error = _resolve_dataset(self._resolve_split_dir, plan)
        stored = _check_idempotent_summary(
            summary_path,
            run_id=run_id,
            config_hash=config_hash,
            dataset_digest=dataset_digest,
            authorization=authorization,
        )
        if outputs_path.exists() and not plan_path.is_file():
            msg = "cannot resume outputs without the original plan.json"
            raise ValueError(msg)
        if stored is not None:
            self._preflight_dataset(plan, split_dir, resolve_error)
        if dataset_digest is not None:
            _ensure_plan_file(
                plan_path,
                run_id=run_id,
                config_hash=config_hash,
                dataset_digest=dataset_digest,
                plan=plan,
            )
        if stored is not None:
            return stored
        prior_by_arm_case = _load_prior_outputs(outputs_path, run_id=run_id, plan=plan)

        try:
            split_dir = self._preflight_dataset(plan, split_dir, resolve_error)
            arm_results = self._execute_plan_arms(
                plan,
                run_id=run_id,
                run_dir=run_dir,
                authorization=authorization,
                outputs_path=outputs_path,
                prior_by_arm_case=prior_by_arm_case,
            )
            worker_pid: int | None = None
            scores_by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
            outputs_by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
            if outputs_path.is_file() and outputs_path.stat().st_size > 0:
                worker_pid = self._run_grade_worker(
                    workload=plan.workload,
                    split_dir=split_dir,
                    outputs_path=outputs_path,
                    scores_path=scores_path,
                )
                for rec in _read_jsonl(outputs_path):
                    outputs_by_arm[str(rec["arm"])].append(rec)
                for score in _read_jsonl(scores_path):
                    scores_by_arm[str(score["arm"])].append(score)
            arm_results = _enforce_coverage(plan, arm_results, scores_by_arm, outputs_by_arm)
            summary = self._summarize_run(
                plan,
                run_id=run_id,
                config_hash=config_hash,
                arm_results=arm_results,
                scores_by_arm=scores_by_arm,
                outputs_by_arm=outputs_by_arm,
                worker_pid=worker_pid,
                artifacts=artifacts,
            )
            summary["dataset_manifest_sha256"] = dataset_digest
        except Exception as exc:  # noqa: BLE001 - persist redacted failure summary
            summary = {
                "run_id": run_id,
                "config_hash": config_hash,
                "dataset_manifest_sha256": dataset_digest,
                "workload": plan.workload,
                "split": plan.split,
                "status": "failed",
                "worker_pid": None,
                "arms": {},
                "paired_comparison": None,
                "error": f"{type(exc).__name__}: {_redact(str(exc))}",
                "artifacts": artifacts,
            }
        _write_json_atomic(summary_path, summary)
        return summary

    def diagnose(self, run_dir: Path) -> dict[str, Any]:
        """Produce aggregate failure analysis (``polaris.failures/v1``); dev examples only."""
        run_dir = Path(run_dir)
        summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
        split = summary.get("split")
        if split != "dev":
            # Hypotheses and examples drawn from held-out errors would steer the next
            # iteration toward the held-out set. A held-out run reports its aggregate
            # metrics in summary.json and nothing more; a missing split is not assumed dev.
            msg = f"failure diagnosis is dev-only; this run's split is {split!r}"
            raise PermissionError(msg)
        run_id = str(summary.get("run_id", ""))
        outputs_by_arm_case = {
            (str(o["arm"]), str(o["case_id"])): o for o in _read_jsonl(run_dir / "outputs.jsonl")
        }
        scores_by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for s in _read_jsonl(run_dir / "scores.jsonl"):
            scores_by_arm[str(s["arm"])].append(s)

        arms_out: dict[str, dict[str, Any]] = {}
        examples: list[dict[str, Any]] = []
        max_examples = 10
        for arm_name in sorted(summary.get("arms", {})):
            arm_diag, arm_examples = _diagnose_arm(
                arm_name,
                scores_by_arm.get(arm_name, []),
                outputs_by_arm_case,
                summary["arms"][arm_name],
                split=split,
                remaining_examples=max_examples - len(examples),
            )
            arms_out[arm_name] = arm_diag
            examples.extend(arm_examples)

        hypotheses: list[dict[str, str]] = []
        total_schema = sum(a["schema_errors"] for a in arms_out.values())
        total_ev = sum(sum(a["evidence_failures"].values()) for a in arms_out.values())
        if total_schema > 0:
            hypotheses.append(
                {
                    "finding": "One or more arms produced schema or format failures.",
                    "evidence": f"{total_schema} schema/truncation/JSON errors across arms.",
                    "proposed_dev_experiment": (
                        "Inspect dev-split failures and test tighter schema instructions or "
                        "higher max_tokens on dev only."
                    ),
                }
            )
        if total_ev > 0:
            hypotheses.append(
                {
                    "finding": "Completed outputs failed evidence-grounding checks.",
                    "evidence": f"{total_ev} invalid_evidence events across completed cases.",
                    "proposed_dev_experiment": (
                        "Audit quote-verbatim instructions and locator outcomes on dev only."
                    ),
                }
            )

        return {
            "schema": "polaris.failures/v1",
            "run_id": run_id,
            "split": split,
            "arms": arms_out,
            "examples": examples if split == "dev" else [],
            "hypotheses": hypotheses,
            "heldout_used": False,
        }

    def decide(self, plan: EvalPlan, summary: Mapping[str, Any]) -> dict[str, Any]:
        """Apply ``plan.decision_rule`` deterministically to ``summary``."""
        return decide_mod.decide(
            plan,
            summary,
            min_cases=self._min_cases,
            min_families=self._min_families,
        )


# The Advisor CLI loads its EvalService as ``evalkit.pipeline:PipelineService``.
PipelineService = Pipeline
