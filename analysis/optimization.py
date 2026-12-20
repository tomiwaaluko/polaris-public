"""Summarize F3 measurements and a development-only routing replay."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from analysis.confirmatory import label_gate, load_audit_result
from analysis.dev_summary import cost_at_standard_price
from analysis.run_dev import FIXTURE, frozen_inputs, read_rows
from grader import score_pass
from polaris_runner import SpendLedger


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_replay_fingerprints(current: dict, *recorded: dict) -> None:
    for entry in recorded:
        for field in ("fixture_sha256", "prompt_sha256", "schema_sha256"):
            if not current.get(field) or current[field] != entry.get(field):
                raise ValueError(f"Replay artifact does not match current dev {field}")


def route_on_abstain(cheap: list[dict], fallback: list[dict]) -> tuple[list[dict], list[dict]]:
    """Replay a fixed rule using only the declared output, with no access to gold."""
    by_id = {row["case_id"]: row for row in fallback}
    if (
        len(by_id) != len(fallback) or len(cheap) != len(by_id)
        or {row["case_id"] for row in cheap} != by_id.keys()
    ):
        raise ValueError("Routing replay requires matched unique case IDs")
    routed, fallbacks_used = [], []
    for row in cheap:
        if row["response"] and row["response"].get("decision") == "ABSTAIN_ESCALATE":
            row = by_id[row["case_id"]]
            fallbacks_used.append(row)
        routed.append(row)
    return routed, fallbacks_used


def summarize(root: Path, gate: dict) -> dict:
    cases, current, _ = frozen_inputs()
    facts = read_rows(FIXTURE / "data" / "dev" / "facts.jsonl")
    variants = {}
    for key in ("cap-3072", "cap-3072-uncached"):
        run = root / "f3" / key / "haiku" / "repeat-1"
        results = load(run / "envelopes.json")
        score = load(run / "score.json")
        if score["status"] != "COMPLETE":
            raise ValueError(f"Incomplete variant: {key}")
        collected = load(run / "collected-1.json")
        receipt = load(run / "batch-1.json")
        manifest = load(run / "manifest.json")
        verify_replay_fingerprints(current, manifest)
        variants[key] = {
            "run_manifest": manifest,
            "case_count": score["total_cases"],
            "weighted_errors_per_100": score["weighted_error_per_100"],
            "decision_accuracy": score["decision_accuracy"],
            "failed_output_count": score["failed_output_count"],
            "failure_counts": score["failure_counts_by_type"],
            "api_batch_cost_usd": score["api_cost_usd"],
            "same_usage_at_standard_price_per_1000": cost_at_standard_price(results, "claude-haiku-5-5"),
            "cache_read_tokens": sum((row["usage"] or {}).get("cache_read_input_tokens", 0) for row in results),
            "batch_submitted_at": receipt["submitted_at"],
            "batch_collected_at": collected["collected_at"],
        }
    cheap = load(root / "f3" / "cap-3072" / "haiku" / "repeat-1" / "envelopes.json")
    fallback = root / "f2" / "sonnet" / "repeat-1"
    verify_replay_fingerprints(current, load(fallback / "manifest.json"))
    strong = load(fallback / "envelopes.json")
    routed, fallbacks = route_on_abstain(cheap, strong)
    routed_score = score_pass(cases, facts, routed)
    ledger = SpendLedger(root / "overnight.sqlite3").summary()
    timing_folder = root / "f3" / "cap-3072" / "haiku" / "latency-restart"
    timing_path = timing_folder / "score.json"
    timing = load(timing_path) if timing_path.is_file() else {"status": "PENDING"}
    if timing["status"] == "COMPLETE":
        left, right = variants["cap-3072"]["run_manifest"], load(timing_folder / "manifest.json")
        fields = ("fixture_sha256", "prompt_sha256", "schema_sha256", "config")
        if any(left[field] != right[field] for field in fields):
            raise ValueError("Replacement timing did not use the optimized configuration")
    return {
        **gate,
        "scope": f"Synthetic dev results. {gate['label_status']}.",
        "configurations": variants,
        "optimized_latency": timing,
        "routing_replay": {
            "rule": "Use recorded Sonnet repeat 1 only when cached Haiku announces abstention.",
            "status": "EXPLORATORY REPLAY", "case_count": len(routed),
            "escalated_cases": len(fallbacks),
            "weighted_errors_per_100": routed_score["weighted_error_per_100"],
            "counterfactual_batch_cost_usd": sum(
                (row["usage"] or {}).get("cost_usd", 0) for row in (*cheap, *fallbacks)
            ),
            "live_routed_latency": None,
        },
        "stage_b": "NOT FROZEN: the Stage B addendum (G5) is not committed.",
        "heldout": "NOT RUN",
        "spend_ledger": ledger,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--g4-waiver-commit", help="Full SHA of the commit that adds Amendment 1")
    args = parser.parse_args()
    result = summarize(Path(".polaris"), label_gate(load_audit_result(), args.g4_waiver_commit))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
