"""Run the confirmatory held-out pass (F4). Nothing runs until Stage B is committed and frozen (G5).

Every action first verifies the committed Stage B record. Collection never scores or prints
a held-out metric; ``analyze`` refuses until every scored arm has finished every repeat.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean
from typing import Any

from adapters.wardgate import get_task_spec, run_regex_case
from analysis.confirmatory import AUDIT_RESULT, label_gate, read_committed_prereg
from analysis.dev_summary import cost_at_standard_price
from analysis.memo import _decide
from analysis.paired import compare
from analysis.run_dev import BATCH_RETRYABLE, MAX_ATTEMPTS, read_rows, run_sync, write_json
from customers.wardgate.generator import generate_all_splits, verify_manifest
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

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "customers" / "wardgate"
RUNS = ROOT / ".polaris"
F4 = RUNS / "f4"
RECORD = "reports/stage_b/stage_b.json"
ADDENDUM = "docs/stage-b-addendum.md"
SEED = ***SEED-WITHHELD***
REPEATS = 3
HELD = ("reserved", "submitted", "ambiguous")
# Everything a held-out action executes must be committed, so harness_commit names the code that ran.
TRACKED_CLEAN = ("customers/wardgate", "adapters", "grader", "analysis", "polaris_runner",
                 "pyproject.toml", "uv.lock")
NO_UNTRACKED = ("adapters", "grader", "analysis", "polaris_runner")

Reader = Callable[[str, str], str]


def read_committed(commit: str, path: str) -> str:
    return subprocess.run(
        ["git", "show", f"{commit}:{path}"], cwd=ROOT, check=True, capture_output=True, encoding="utf-8",
    ).stdout


def verify_stage_b(
    commit: object, *, read: Reader = read_committed,
    prereg_read: Callable[[str], str] = read_committed_prereg, audit_path: Path = AUDIT_RESULT,
) -> dict[str, Any]:
    """Return the committed Stage B record, or raise: G5 needs a frozen, committed addendum."""
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("G5 needs the full 40-character SHA of the Stage B commit")
    try:
        record, addendum = json.loads(read(commit, RECORD)), read(commit, ADDENDUM)
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("G5 not met: the commit has no Stage B record and addendum") from exc
    status = record.get("status", "")
    if not status.startswith("FROZEN") or not record.get("approval"):
        raise ValueError(f"G5 not met: the committed Stage B record is {status!r}, not an approved freeze")
    if status not in addendum or record["approval"] not in addendum:
        raise ValueError("G5 not met: the committed addendum does not match its record")
    audit_bytes = audit_path.read_bytes()
    if hashlib.sha256(audit_bytes).hexdigest() != record.get("human_audit_result_sha256"):
        raise ValueError("The audit result file differs from the one Stage B recorded")
    gate = label_gate(json.loads(audit_bytes), record.get("g4_waiver_commit"), read=prereg_read)
    if gate["label_gate"] not in ("PASSED", "WAIVED") or gate["label_gate"] != record.get("label_gate"):
        raise ValueError("The label gate (G4) is neither passed nor waived by a verified amendment")
    return record


def engagement() -> EngagementSpec:
    spec = get_task_spec()
    return EngagementSpec(
        system_prompt=spec["system_prompt"], output_schema=spec["response_schema"],
        pathways=frozenset(spec["pathways"]), data_class="synthetic",
    )


def config_hash(config: dict[str, Any], spec: EngagementSpec) -> str:
    frozen = {"config": config, "prompt_sha256": spec.prompt_sha256, "schema_sha256": spec.schema_sha256}
    return hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()


def arms(record: dict[str, Any], spec: EngagementSpec) -> dict[str, dict[str, Any]]:
    """Each scored arm's kind, frozen configuration and repeat count, checked against Stage B."""
    planned = {}
    for arm in record["heldout_configurations"]:
        if arm == "regex":
            planned[arm] = {"kind": "regex", "config": {}, "repeats": 1}
        elif arm == "local":
            planned[arm] = {"kind": "local", "config": record["local_pin"]["config"], "repeats": REPEATS}
        else:
            frozen = record["frozen_configurations"][arm]
            if config_hash(frozen["config"], spec) != frozen["sha256"]:
                raise ValueError(f"{arm}: the prompt, schema or configuration differs from Stage B")
            planned[arm] = {"kind": "claude", "config": frozen["config"], "repeats": REPEATS}
    return planned


def drawn_cases(record: dict[str, Any], inputs: list[dict], clusters: list[dict]) -> list[dict]:
    """The held-out cases of the drawn templates; every template must give the same count."""
    drawn = {t for ids in record["heldout_draw"]["templates"].values() for t in ids}
    template = {row["case_id"]: row["generating_unit_id"] for row in clusters}
    chosen = sorted((row for row in inputs if template.get(row["case_id"]) in drawn), key=lambda r: r["case_id"])
    per_template: dict[str, int] = defaultdict(int)
    for row in chosen:
        per_template[template[row["case_id"]]] += 1
    expected = record["cases_per_template"]["heldout"]
    if per_template.keys() != drawn or set(per_template.values()) != {expected}:
        raise ValueError("The rendered held-out split does not give every drawn template its cases")
    return chosen


def matching_facts(cases: list[dict], facts: list[dict]) -> list[dict]:
    """The fact records of the drawn cases only; the scorer needs exactly one per input."""
    wanted = {case["case_id"] for case in cases}
    chosen = [row for row in facts if row["case_id"] in wanted]
    if len(chosen) != len(wanted):
        raise ValueError("Every drawn case needs exactly one fact record")
    return chosen


def check_order(arm: str, record: dict[str, Any], ledger: SpendLedger, root: Path) -> None:
    """One batch in flight at a time, and the candidate's repeats before any other paid arm."""
    if any(r.kind == "batch" and r.state in HELD for r in ledger.reservations()):
        raise ValueError("Another batch still holds a reservation; collect it before submitting")
    candidate = record["candidate"]
    if arm != candidate and not all(
        (root / candidate / f"repeat-{n}" / "envelopes.json").is_file() for n in range(1, REPEATS + 1)
    ):
        raise ValueError(f"Submit and collect all {REPEATS} {candidate} repeats before another paid arm")


def observe_local_pin(config: dict[str, Any], run: Callable[..., Any] = subprocess.run) -> dict[str, str]:
    compose = ["docker", "compose", "-f", config["compose_file"]]
    container = run([*compose, "ps", "-q", config["service"]], capture_output=True, text=True, check=True)
    image = run(["docker", "inspect", "--format", "{{.Config.Image}}", container.stdout.strip()],
                capture_output=True, text=True, check=True).stdout.strip()
    listing = run([*compose, "exec", "-T", config["service"], "ollama", "list"],
                  capture_output=True, text=True, check=True).stdout
    ids = [line.split()[1] for line in listing.splitlines()[1:] if line.split()[:1] == [config["model"]]]
    return {"ollama_image": image, "model_list_id": ids[0] if ids else ""}


def check_local_pin(pin: dict[str, Any], observed: dict[str, str]) -> None:
    if (not observed["model_list_id"] or observed["ollama_image"] != pin.get("ollama_image")
            or observed["model_list_id"] not in (pin.get("model_id") or "")):
        raise ValueError(f"The local 8B install {observed} differs from the Stage B pin")


def _reweighted(passes: list[dict], key: str) -> list[dict]:
    return [{**p, "grades": [{**g, "weighted_error": g["sensitivity_weights"][key]} for g in p["grades"]]}
            for p in passes]


def _template_shares(baseline: list[dict], candidate: list[dict]) -> dict[str, float]:
    """Each template's share of the primary difference (the outlier rule flags shares over 25%)."""
    totals: dict[str, float] = defaultdict(float)
    for side, sign in ((baseline, 1), (candidate, -1)):
        for run in side:
            for row in run["grades"]:
                totals[row["generating_unit_id"]] += sign * row["weighted_error"] / len(side)
    whole = sum(totals.values())
    return {t: value / whole for t, value in sorted(totals.items())} if whole else {}


def summarize(
    record: dict[str, Any], passes: dict[str, list[dict]], *, stage_b_commit: str, fixture_sha256: str,
) -> dict[str, Any]:
    """The memo's input. Refuses unless every scored arm finished every repeat."""
    expected = {arm: 1 if arm == "regex" else REPEATS for arm in record["heldout_configurations"]}
    short = [arm for arm, n in expected.items() if len(passes.get(arm, [])) != n]
    if short:
        raise ValueError(f"Held-out metrics stay sealed until every repeat is collected: {', '.join(short)}")
    candidate = record["candidate"]
    base = {
        **{key: record[key] for key in ("label_gate", "human_audit_passed", "label_status") if key in record},
        **({"g4_waiver_commit": record["g4_waiver_commit"]} if record.get("g4_waiver_commit") else {}),
        "stage_a_commit": record["stage_a"]["v1_freeze_commit"], "stage_b_commit": stage_b_commit,
        "fixture_sha256": fixture_sha256, "candidate": candidate,
    }
    broken = sorted(arm for arm, runs in passes.items() if any(p["status"] != "COMPLETE" for p in runs))
    if candidate in broken or "local" in broken:
        reasons = sorted({f"{arm}: {p.get('reason')}" for arm in broken for p in passes[arm]
                          if p["status"] != "COMPLETE"})
        return {**base, "heldout_status": "CANNOT-MEASURE", "reason": "; ".join(reasons)}
    primary = compare(passes["local"], passes[candidate], seed=SEED)
    gate = record["label_gate"]
    summary = {
        **base, "heldout_status": "COMPLETE", "primary_comparison": primary,
        "minimum_lift_per_100": record["minimum_lift_D_per_100"],
        "standard_cost_per_1000": cost_at_standard_price(
            [g for p in passes[candidate] for g in p["grades"]],
            record["frozen_configurations"][candidate]["config"]["model"]),
        "p95_seconds": record["selection_trace"][candidate]["p95_seconds"],
        "minimum_detectable_lift_per_100": record["sizing"]["smallest_detectable_lift_per_100"],
    }
    k = record["secondary_family_k"]
    usable = [arm for arm in record["heldout_configurations"] if arm not in broken]
    secondary = {
        f"{a} vs {b}": compare(passes[a], passes[b], seed=SEED, alpha=0.05 / k)
        for i, a in enumerate(usable) for b in usable[i + 1:] if {a, b} != {"local", candidate}
    }
    sensitivity = {}
    for key, minimum in record["minimum_lift_D_sensitivity_per_100"].items():
        pair = compare(_reweighted(passes["local"], key), _reweighted(passes[candidate], key), seed=SEED)
        outcome = _decide({**summary, "primary_comparison": pair, "minimum_lift_per_100": minimum}, gate)[0]
        sensitivity[key] = {"comparison": pair, "minimum_lift_per_100": minimum, "outcome": outcome}
    shares = _template_shares(passes["local"], passes[candidate])
    summary["measurements"] = {
        "arms": {arm: {key: [p.get(key) for p in runs] for key in (
            "status", "weighted_error_per_100", "false_approval_count", "failed_output_rate",
            "decision_accuracy", "unresolved_infra_rate", "api_cost_usd")} for arm, runs in passes.items()},
        "not_scored": {arm: "pass CANNOT-MEASURE" for arm in broken},
        "secondary_family": {"k": k, "alpha_per_comparison": 0.05 / k, "comparisons": secondary},
        "weight_sensitivity": sensitivity,
        "decision_flips_under_weights": sorted(
            key for key, row in sensitivity.items()
            if row["outcome"] != _decide(summary, gate)[0]),
        "templates_over_25_percent": sorted(t for t, share in shares.items() if abs(share) > 0.25),
        "template_shares": shares,
    }
    return summary


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def prepare(commit: str, *, rendered: bool = True) -> tuple[dict, EngagementSpec, dict[str, Any]]:
    record = verify_stage_b(commit)
    if _git("merge-base", "--is-ancestor", commit, "HEAD").returncode:
        raise ValueError("The Stage B commit is not an ancestor of HEAD")
    if _git("diff", "--quiet", "HEAD", "--", *TRACKED_CLEAN).returncode:
        raise ValueError(f"Tracked files under {', '.join(TRACKED_CLEAN)} must match HEAD")
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", *NO_UNTRACKED).stdout.split()
    if untracked:
        raise ValueError(f"Untracked code would run outside the harness commit: {', '.join(untracked)}")
    if verify_decoys(ROOT / "grader" / "decoys" / "decoys.jsonl")["status"] != "PASS":
        raise ValueError("The grader decoy gate failed")
    if rendered:
        errors = verify_manifest(data_dir=FIXTURE / "data", manifest_path=FIXTURE / "manifest.json",
                                 splits=("heldout",))
        if errors:
            raise ValueError("; ".join(errors))
    spec = engagement()
    return record, spec, arms(record, spec)


def render(commit: str) -> dict[str, Any]:
    """Materialize the held-out split only; the committed manifest is not rewritten."""
    record, _, _ = prepare(commit, rendered=False)
    committed = json.loads((FIXTURE / "manifest.json").read_text(encoding="utf-8"))
    fresh = generate_all_splits(out_dir=FIXTURE / "data", seed=committed["seed"], materialize_splits=("heldout",))
    if fresh["splits"] != committed["splits"] or fresh["code_sha256"] != committed["code_sha256"]:
        raise ValueError("The rendered fixture differs from the sealed manifest; stop before any inference")
    errors = verify_manifest(data_dir=FIXTURE / "data", manifest_path=FIXTURE / "manifest.json", splits=("heldout",))
    if errors:
        raise ValueError("; ".join(errors))
    return {"status": "RENDERED", "heldout_cases": committed["splits"]["heldout"]["case_count"],
            "drawn_templates": sum(len(ids) for ids in record["heldout_draw"]["templates"].values())}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["render", "submit", "collect", "scored", "analyze"])
    parser.add_argument("arm", nargs="?")
    parser.add_argument("--stage-b-commit", required=True)
    parser.add_argument("--repeat", type=int, choices=(1, 2, 3), default=1)
    parser.add_argument("--attempt", type=int, choices=range(1, MAX_ATTEMPTS + 1), default=1)
    parser.add_argument("--out", type=Path, default=F4 / "summary.json")
    args = parser.parse_args()
    if args.action == "render":
        print(json.dumps(render(args.stage_b_commit)))
        return
    record, spec, planned = prepare(args.stage_b_commit)
    data = FIXTURE / "data" / "heldout"
    cases = drawn_cases(record, read_rows(data / "inputs.jsonl"), read_rows(data / "clusters.jsonl"))
    if any(egress_rejection(validate_case(row), spec) for row in cases):
        raise ValueError("The held-out cases failed egress screening")
    fixture_sha = hashlib.sha256((FIXTURE / "manifest.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    if args.action == "analyze":
        facts = matching_facts(cases, read_rows(data / "facts.jsonl"))
        passes = {}
        for arm, plan in planned.items():
            runs = [F4 / arm / f"repeat-{n}" / "envelopes.json" for n in range(1, plan["repeats"] + 1)]
            passes[arm] = [score_pass(cases, facts, json.loads(p.read_text(encoding="utf-8")))
                           for p in runs if p.is_file()]
        summary = summarize(record, passes, stage_b_commit=args.stage_b_commit, fixture_sha256=fixture_sha)
        write_json(args.out, summary)
        print(json.dumps({"heldout_status": summary["heldout_status"], "summary": str(args.out)}))
        return

    if args.arm not in planned:
        parser.error(f"arm must be one of {sorted(planned)}")
    plan = planned[args.arm]
    if args.repeat > plan["repeats"]:
        parser.error(f"{args.arm} has {plan['repeats']} repeat(s)")
    if (args.action in ("submit", "collect")) != (plan["kind"] == "claude"):
        parser.error("Claude arms use submit and collect; local and regex use scored")
    path = F4 / args.arm / f"repeat-{args.repeat}"
    manifest = {
        "arm": args.arm, "repeat": args.repeat, "stage_b_commit": args.stage_b_commit,
        "label_status": record["label_status"], "fixture_sha256": fixture_sha, "config": plan["config"],
        "prompt_sha256": spec.prompt_sha256, "schema_sha256": spec.schema_sha256,
        "harness_commit": _git("rev-parse", "HEAD").stdout.strip(), "case_ids": [c["case_id"] for c in cases],
    }
    path.mkdir(parents=True, exist_ok=True)
    stored = path / "manifest.json"
    if stored.exists():
        previous = json.loads(stored.read_text(encoding="utf-8"))
        if {k: v for k, v in previous.items() if k != "harness_commit"} != {
                k: v for k, v in manifest.items() if k != "harness_commit"}:
            raise ValueError("Existing pass used a different Stage B, fixture or configuration")
    else:
        write_json(stored, manifest)

    if plan["kind"] != "claude":
        if plan["kind"] == "local":
            local_config = LocalConfig(**plan["config"])
            check_local_pin(record["local_pin"], observe_local_pin(plan["config"]))
            backend = LocalOllamaBackend(spec, local_config)
            if not any((path / "outputs").glob("*.json")):
                backend.run_case({"case_id": "warmup", "pathway": cases[0]["pathway"],
                                  "note": "Synthetic warm-up text. The status and clinical evidence are unspecified."})
            handler = backend.run_case
        else:
            def handler(case: dict) -> dict:
                started = time.perf_counter()
                result = run_regex_case(case)
                result["latency_s"] = time.perf_counter() - started
                return result
        envelopes = run_sync(path, cases, handler, paid=False)
        write_json(path / "envelopes.json", envelopes)
        print(json.dumps({"status": "COLLECTED", "cases": len(envelopes),
                          "unresolved": sum((e["failure"] or "").startswith(("infra:", "harness:")) for e in envelopes)}))
        return

    ledger = SpendLedger(RUNS / "overnight.sqlite3")
    backend = ClaudeBackend(make_client(), spec, ledger, ClaudeConfig(**plan["config"]))
    receipt = path / f"batch-{args.attempt}.json"
    prior = []
    if args.attempt > 1:
        prior = json.loads((path / f"attempt-{args.attempt - 1}.json").read_text(encoding="utf-8"))
    retry_ids = {row["case_id"] for row in prior if row["failure"] in BATCH_RETRYABLE}
    if args.action == "submit":
        if receipt.exists():
            raise ValueError("Batch already submitted. Collect its recorded receipt.")
        if (path / "envelopes.json").exists():
            raise ValueError("This repeat is already collected")
        check_order(args.arm, record, ledger, F4)
        requested = cases if args.attempt == 1 else [c for c in cases if c["case_id"] in retry_ids]
        if not requested:
            raise ValueError("No returned infrastructure failures eligible for another batch")
        pending = path / f"submit-{args.attempt}.pending"
        with pending.open("x", encoding="utf-8") as marker:
            marker.write("Submission started; reconcile the ledger if the receipt is missing.\n")
        submitted = backend.submit_batch(requested)
        write_json(receipt, {**asdict(submitted), "submitted_at": datetime.now(UTC).isoformat()})
        pending.unlink()
        print(json.dumps({"batch_id": submitted.batch_id, "ledger": ledger.summary()}))
        return
    data_receipt = json.loads(receipt.read_text(encoding="utf-8"))
    collected = backend.collect_batch(data_receipt["submission_id"])
    if not collected.ended:
        print(json.dumps({"status": collected.processing_status, "ledger": ledger.summary()}))
        return
    last = {row["case_id"]: row for row in (*collected.envelopes, *data_receipt["rejected"])}
    if args.attempt > 1 and last.keys() != retry_ids:
        raise ValueError("Retry result IDs do not match the preceding failed items")
    by_case = {row["case_id"]: row for row in prior}
    by_case.update(last)
    envelopes = [by_case[case["case_id"]] for case in cases]
    write_json(path / f"attempt-{args.attempt}.json", envelopes)
    retryable = sum(row["failure"] in BATCH_RETRYABLE for row in envelopes)
    if retryable and args.attempt < MAX_ATTEMPTS:
        print(json.dumps({"status": "RETRY REQUIRED", "eligible_cases": retryable,
                          "next_attempt": args.attempt + 1, "ledger": ledger.summary()}))
        return
    write_json(path / "envelopes.json", envelopes)
    print(json.dumps({"status": "COLLECTED", "cases": len(envelopes), "ledger": ledger.summary()}))


if __name__ == "__main__":
    main()
