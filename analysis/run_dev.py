"""Run one frozen WardGate development pass or resume its local artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import subprocess
import time
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from adapters.wardgate import get_task_spec, run_regex_case
from analysis.paired import quantile
from customers.wardgate.generator import verify_manifest
from grader import score_pass, verify_decoys
from polaris_runner import (
    ClaudeBackend,
    ClaudeConfig,
    EngagementSpec,
    LocalConfig,
    LocalOllamaBackend,
    SpendLedger,
    make_client,
)
from polaris_runner.contract import validate_case
from polaris_runner.egress import egress_rejection
from polaris_runner.pricing import PICO_PER_USD, worst_case_picousd

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "customers" / "wardgate"
RUNS = ROOT / ".polaris"
STAGE_A = "cc67a2d"
# The recorded sampling seed value is withheld from this release; see the
# manifest's public_release note.
SEED: int | None = None
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
MAX_TOKENS = 1024
MAX_ATTEMPTS = 5
BATCH_RETRYABLE = {
    "infra:batch_expired", "infra:batch_errored:api_error",
    "infra:batch_errored:rate_limit_error", "infra:batch_errored:overloaded_error",
}
SYNC_RETRYABLE = {"infra:rate_limited", "infra:ollama_error"}


def read_rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def write_json(path: Path, payload: Any) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def frozen_inputs() -> tuple[list[dict], dict, EngagementSpec]:
    subprocess.run(["git", "merge-base", "--is-ancestor", STAGE_A, "HEAD"], cwd=ROOT, check=True)
    manifest = FIXTURE / "manifest.json"
    if subprocess.run(
        ["git", "diff", "--quiet", "HEAD", "--", "customers/wardgate", "adapters/wardgate", "grader"],
        cwd=ROOT,
    ).returncode:
        raise ValueError("Fixture, adapter, and grader must match their committed contents")
    errors = verify_manifest(data_dir=FIXTURE / "data", manifest_path=manifest, splits=("dev",))
    if errors:
        raise ValueError("; ".join(errors))
    if verify_decoys(ROOT / "grader" / "decoys" / "decoys.jsonl")["status"] != "PASS":
        raise ValueError("The grader decoy gate failed")
    spec = get_task_spec()
    engagement = EngagementSpec(
        system_prompt=spec["system_prompt"], output_schema=spec["response_schema"],
        pathways=frozenset(spec["pathways"]), data_class="synthetic",
    )
    rows = read_rows(FIXTURE / "data" / "dev" / "inputs.jsonl")
    if not rows or any(egress_rejection(validate_case(row), engagement) for row in rows):
        raise ValueError("The dev fixture failed egress screening")
    return rows, {
        "label_status": "provisional labels: human audit pending",
        "fixture_sha256": hashlib.sha256(manifest.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "stage_a_commit": STAGE_A,
        "prompt_sha256": engagement.prompt_sha256,
        "schema_sha256": engagement.schema_sha256,
        "harness_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
    }, engagement


def latency_sample(cases: list[dict]) -> list[dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for case in cases:
        groups[case["pathway"]].append(case)
    if len(cases) <= 60:
        return cases.copy()
    if SEED is None:
        raise SystemExit("the recorded sampling seed is withheld from this release")
    rng = random.Random(SEED)
    quotas = {key: 60 * len(group) // len(cases) for key, group in groups.items()}
    order = sorted(groups, key=lambda key: (-(60 * len(groups[key]) % len(cases)), key))
    for key in order[:60 - sum(quotas.values())]:
        quotas[key] += 1
    sampled = [case for key in sorted(groups) for case in rng.sample(groups[key], quotas[key])]
    rng.shuffle(sampled)
    return sampled


def save_score(path: Path, cases: list[dict], envelopes: list[dict], *, latency: bool) -> dict:
    if latency:
        times = [row["latency_s"] for row in envelopes if row["latency_s"] is not None]
        unresolved = sum((row["failure"] or "").startswith(("infra:", "harness:")) for row in envelopes)
        usable = bool(times) and len(times) == len(envelopes) == len(cases) and unresolved == 0
        summary = {
            "status": "COMPLETE" if usable else "CANNOT-MEASURE",
            "timed_cases": len(times), "cases": len(cases),
            "unresolved_infra_or_harness": unresolved,
            "p50_seconds": quantile(times, 0.5) if usable else None,
            "p95_seconds": quantile(times, 0.95) if usable else None,
            "first_seconds": envelopes[0]["latency_s"] if usable else None,
        }
    else:
        facts = read_rows(FIXTURE / "data" / "dev" / "facts.jsonl")
        summary = score_pass(cases, facts, envelopes)
    summary["api_cost_usd"] = sum(
        (row["usage"] or {}).get("cost_picousd", 0) for row in envelopes
    ) / PICO_PER_USD
    write_json(path / "score.json", summary)
    return summary


def run_sync(path: Path, cases: list[dict], handler: Any, *, paid: bool) -> list[dict]:
    recorded = path / "outputs"
    recorded.mkdir(exist_ok=True)
    output = []
    for case in cases:
        previous_seconds = 0.0
        history_complete = True
        for attempt in range(1, MAX_ATTEMPTS + 1):
            result = recorded / f'{case["case_id"]}-{attempt}.json'
            pending = result.with_suffix(".pending")
            if result.exists():
                stored = json.loads(result.read_text(encoding="utf-8"))
                envelope = stored.get("envelope", stored)
                elapsed = stored.get("elapsed_seconds")
            else:
                started = time.perf_counter()
                if attempt > 1:
                    time.sleep(2 ** (attempt - 1))
                if paid:
                    with pending.open("x", encoding="utf-8") as marker:
                        marker.write("Reserved for one caller. Reconcile the spend ledger before recovery.\n")
                envelope = handler(case)
                elapsed = time.perf_counter() - started
                write_json(result, {"envelope": envelope, "elapsed_seconds": elapsed})
                if paid:
                    pending.unlink()
            failure = envelope["failure"] or ""
            local_exec_failure = not paid and failure.startswith("infra:exec_failed:")
            retry = failure in SYNC_RETRYABLE or local_exec_failure
            if not retry or attempt == MAX_ATTEMPTS:
                if attempt > 1:
                    total = previous_seconds + elapsed if history_complete and elapsed is not None else None
                    envelope = {**envelope, "latency_s": total}
                break
            if elapsed is None:
                history_complete = False
            else:
                previous_seconds += elapsed
        output.append(envelope)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=["regex", "local", *MODELS])
    parser.add_argument("action", choices=["plan", "submit", "collect", "scored", "latency"])
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--attempt", type=int, choices=range(1, MAX_ATTEMPTS + 1), default=1)
    parser.add_argument("--variant", choices=("f2", "cap-3072", "cap-3072-uncached"), default="f2")
    parser.add_argument("--restart-latency", action="store_true")
    parser.add_argument("--compose", type=Path)
    args = parser.parse_args()
    paid = args.arm in MODELS
    if args.action in ("plan", "submit", "collect") and not paid:
        parser.error("Batch actions require a cloud arm")
    if args.action == "scored" and paid:
        parser.error("Cloud scored sweeps use the batch endpoint")
    if args.arm == "regex" and args.repeat != 1:
        parser.error("Regex is deterministic and has only one repeat")
    if args.action == "latency" and args.repeat != 1:
        parser.error("Only one separate latency sample is registered")
    if args.attempt != 1 and args.action not in ("submit", "collect"):
        parser.error("Explicit attempts apply only to batch actions")
    if args.variant != "f2" and args.arm != "haiku":
        parser.error("The remaining development budget supports the Haiku optimization only")
    if args.restart_latency and (args.action != "latency" or args.variant == "f2"):
        parser.error("A fresh latency sample is available only for an F3 optimization")

    cases, manifest, spec = frozen_inputs()
    latency = args.action == "latency"
    if latency:
        cases = latency_sample(cases)
    stage_path = RUNS / "f2" if args.variant == "f2" else RUNS / "f3" / args.variant
    latency_folder = "latency-restart" if args.restart_latency else "latency"
    path = stage_path / args.arm / (latency_folder if latency else f"repeat-{args.repeat}")
    config = ClaudeConfig(
        model=MODELS.get(args.arm, MODELS["haiku"]), max_tokens=MAX_TOKENS if args.variant == "f2" else 3072,
        effort="low", thinking="adaptive",
        cache="off" if args.variant.endswith("-uncached") else "5m",
    )
    ledger = None
    if paid:
        RUNS.mkdir(exist_ok=True)
        ledger = SpendLedger(RUNS / "overnight.sqlite3", stage_ceiling_usd=Decimal(6))
        backend = ClaudeBackend(make_client(), spec, ledger, config)

    if args.action == "plan":
        bounds = [backend.input_token_bound(validate_case(case)) for case in cases]
        # The token-count endpoint is free but still subject to the same input gate.
        checks = [backend.count_tokens(case) for case in (cases[0], max(cases, key=lambda row: len(row["note"])))]
        if max(checks) > min(bounds):
            raise ValueError("Observed token counts invalidate the conservative reserve floor")
        total = sum(worst_case_picousd(
            config.model, input_token_bound=bound, max_tokens=config.max_tokens, batch=True, cache=config.cache,
        ) for bound in bounds)
        print(json.dumps({"cloud_arm": args.arm, "case_count": len(cases), "sample_input_tokens": checks,
                          "maximum_batch_reserve_usd": total / PICO_PER_USD, "ledger": ledger.summary()}))
        return

    if args.arm == "local":
        if args.compose is None:
            parser.error("Local arm requires the path to the existing WardGate compose file")
        local_config = LocalConfig(compose_file=str(args.compose.resolve()), seed=42)
        backend = LocalOllamaBackend(spec, local_config)
    manifest.update({
        "arm": args.arm, "repeat": args.repeat, "latency_sample_seed": SEED if latency else None,
        "config": asdict(config) if paid else asdict(local_config) if args.arm == "local" else {},
        "case_ids": [row["case_id"] for row in cases],
    })
    path.mkdir(parents=True, exist_ok=True)
    metadata = path / "manifest.json"
    if metadata.exists():
        if json.loads(metadata.read_text(encoding="utf-8")) != manifest:
            raise ValueError("Existing pass used a different fixture, configuration, or harness commit")
    else:
        write_json(metadata, manifest)

    receipt = path / f"batch-{args.attempt}.json"
    prior = []
    if args.attempt > 1:
        prior = json.loads((path / f"attempt-{args.attempt - 1}.json").read_text(encoding="utf-8"))
    retry_ids = {row["case_id"] for row in prior if row["failure"] in BATCH_RETRYABLE}
    if args.action == "submit":
        pending = path / f"submit-{args.attempt}.pending"
        if receipt.exists():
            raise ValueError("Batch already submitted. Collect its recorded receipt.")
        requested = cases if args.attempt == 1 else [case for case in cases if case["case_id"] in retry_ids]
        if not requested:
            raise ValueError("No returned infrastructure failures eligible for another batch")
        with pending.open("x", encoding="utf-8") as marker:
            marker.write("Submission started; reconcile the ledger if the receipt is missing.\n")
        submitted = backend.submit_batch(requested)
        write_json(receipt, {**asdict(submitted), "submitted_at": datetime.now(UTC).isoformat()})
        pending.unlink()
        print(json.dumps({"batch_id": submitted.batch_id, "ledger": ledger.summary()}))
        return
    if args.action == "collect":
        data = json.loads(receipt.read_text(encoding="utf-8"))
        collected = backend.collect_batch(data["submission_id"])
        if not collected.ended:
            print(json.dumps({"status": collected.processing_status, "ledger": ledger.summary()}))
            return
        last = {row["case_id"]: row for row in (*collected.envelopes, *data["rejected"])}
        if args.attempt > 1 and last.keys() != retry_ids:
            raise ValueError("Retry result IDs do not match the preceding failed items")
        by_case = {row["case_id"]: row for row in prior}
        by_case.update(last)
        envelopes = [by_case[case["case_id"]] for case in cases]
        write_json(path / f"attempt-{args.attempt}.json", envelopes)
        write_json(path / f"collected-{args.attempt}.json", {
            "status": collected.processing_status, "cost_picousd": collected.cost_picousd,
            "collected_at": datetime.now(UTC).isoformat(),
        })
        retryable = sum(row["failure"] in BATCH_RETRYABLE for row in envelopes)
        if retryable and args.attempt < MAX_ATTEMPTS:
            print(json.dumps({"status": "RETRY REQUIRED", "eligible_cases": retryable,
                              "next_attempt": args.attempt + 1, "ledger": ledger.summary()}))
            return
    else:
        if args.arm == "local" and not any((path / "outputs").glob("*.json")):
            backend.run_case({
                "case_id": "warmup", "pathway": cases[0]["pathway"],
                "note": "Synthetic warm-up text. The status and clinical evidence are unspecified.",
            })
        if args.arm == "regex":
            def handler(case: dict) -> dict:
                started = time.perf_counter()
                result = run_regex_case(case)
                result["latency_s"] = time.perf_counter() - started
                return result
        else:
            handler = backend.run_case
        envelopes = run_sync(path, cases, handler, paid=paid)
    write_json(path / "envelopes.json", envelopes)
    summary = save_score(path, cases, envelopes, latency=latency)
    print(json.dumps({k: summary[k] for k in (
        "status", "weighted_error_per_100", "p50_seconds", "p95_seconds", "api_cost_usd"
    ) if k in summary}))
    if ledger is not None:
        print(json.dumps(ledger.summary()))


if __name__ == "__main__":
    main()
