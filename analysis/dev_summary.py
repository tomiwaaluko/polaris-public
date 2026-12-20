"""Summarize completed F2 artifacts, keeping incomplete arms out of comparisons."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from statistics import fmean
from typing import Any

from analysis.confirmatory import label_gate, load_audit_result
from analysis.memo import render
from analysis.paired import compare
from polaris_runner import SpendLedger
from polaris_runner.pricing import PICO_PER_USD, UsageCounts, cost_picousd

ARMS = {"regex": 1, "local": 3, "haiku": 3, "sonnet": 3, "opus": 3}
RUN_FIELDS = ("fixture_sha256", "prompt_sha256", "schema_sha256", "config")
# The recorded bootstrap seed value is withheld from this release; see the
# manifest's public_release note.
SEED: int | None = None


def load_if_present(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def cost_at_standard_price(rows: list[dict], model: str) -> float | None:
    if not rows or any(not row["usage"] or not row["usage"].get("model") for row in rows):
        return None
    total = 0
    for row in rows:
        use = row["usage"]
        counts = UsageCounts(
            input_tokens=use["input_tokens"], output_tokens=use["output_tokens"],
            cache_write_5m_tokens=use["cache_creation_5m_input_tokens"],
            cache_write_1h_tokens=use["cache_creation_1h_input_tokens"],
            cache_read_tokens=use["cache_read_input_tokens"],
            us_inference=use["inference_geo"] == "us",
        )
        total += cost_picousd(model, counts, batch=False)
    return 1000 * total / (PICO_PER_USD * len(rows))


def summarize(root: Path, gate: dict[str, Any]) -> dict[str, Any]:
    pass_map: dict[str, list[dict]] = {}
    artifacts = {}
    cohort = None
    for arm, required in ARMS.items():
        passes, timing = [], load_if_present(root / arm / "latency" / "score.json")
        rows, manifests = [], []
        for repeat in range(1, required + 1):
            folder = root / arm / f"repeat-{repeat}"
            score = load_if_present(folder / "score.json")
            if score.get("status") != "COMPLETE":
                continue
            manifest = load_if_present(folder / "manifest.json")
            identity = (manifest["fixture_sha256"], manifest["prompt_sha256"], manifest["schema_sha256"])
            if cohort is None:
                cohort = identity
            elif cohort != identity:
                raise ValueError("F2 includes mismatched fixture, prompt, or schema fingerprints")
            if manifests and manifests[0]["config"] != manifest["config"]:
                raise ValueError(f"{arm} repeats used inconsistent configurations")
            manifests.append(manifest)
            passes.append(score)
            rows.extend(score["grades"])
        pass_map[arm] = passes
        failures = Counter(row["failure_type"] for row in rows if row["failure_type"])
        matrix: dict[str, dict[str, int]] = {}
        for row in rows:
            predicted, expected = row["predicted_decision"], row["expected_decision"]
            matrix.setdefault(predicted, Counter())[expected] += 1
        by_case: dict[str, set[str]] = {}
        for row in rows:
            by_case.setdefault(row["case_id"], set()).add(row["predicted_decision"])
        complete = len(passes) == required
        if timing:
            timing_manifest = load_if_present(root / arm / "latency" / "manifest.json")
            if not manifests or any(timing_manifest.get(key) != manifests[0][key] for key in RUN_FIELDS):
                timing = {"status": "CANNOT-MEASURE", "reason": "Latency manifest does not match scored configuration"}
            elif timing.get("status") != "COMPLETE":
                timing = {"status": "CANNOT-MEASURE", "reason": "Latency sample lacks complete timing",
                          "api_cost_usd": timing.get("api_cost_usd")}
        standard = (
            cost_at_standard_price(rows, manifests[0]["config"]["model"])
            if complete and arm not in ("regex", "local") else None
        )
        artifacts[arm] = {
            "complete_repeats": len(passes), "required_repeats": required,
            "status": "COMPLETE" if complete else "PENDING OR INCOMPLETE",
            "case_count": len(by_case),
            "weighted_errors_per_100": fmean(p["weighted_error_per_100"] for p in passes) if complete else None,
            "decision_accuracy": fmean(row["decision_correct"] for row in rows) if complete else None,
            "cases_with_repeat_disagreement": sum(len(labels) > 1 for labels in by_case.values()) if complete else None,
            "failure_counts": dict(failures), "confusion_matrix_counts_across_repeats": matrix,
            "batch_api_cost_usd": sum(p["api_cost_usd"] for p in passes),
            "standard_cost_per_1000": standard,
            "latency": timing or None,
        }
    paired_to_local = {}
    if len(pass_map["local"]) == ARMS["local"]:
        for arm, passes in pass_map.items():
            if arm != "local" and len(passes) == ARMS[arm]:
                paired_to_local[arm] = compare(pass_map["local"], passes, seed=SEED)
    return {
        **gate,
        "heldout_status": "NOT RUN",
        "reason": f"The held-out pass has not run. {gate['label_status']}.",
        "stage_a_commit": "cc67a2d",
        "fixture_sha256": cohort[0] if cohort else None,
        "dev_measurements": {"arms": artifacts, "paired_to_local": paired_to_local},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(".polaris/f2"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--g4-waiver-commit", help="Full SHA of the commit that adds Amendment 1")
    args = parser.parse_args()
    summary = summarize(args.root, label_gate(load_audit_result(), args.g4_waiver_commit))
    ledger_path = args.root.parent / "overnight.sqlite3"
    if ledger_path.is_file():
        summary["dev_measurements"]["spend_ledger"] = SpendLedger(ledger_path).summary()
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "f2.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    md, page = render(summary)
    (args.out / "memo.md").write_text(md, encoding="utf-8")
    (args.out / "memo.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
