"""Render a decision memo from evaluated summaries and explicit run gates."""

from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path
from typing import Any


def _finite(summary: dict[str, Any], key: str) -> float:
    value = summary.get(key)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Missing or invalid measured value: {key}")
    return float(value)


def decision(summary: dict[str, Any]) -> tuple[str, str, list[str]]:
    status = summary["heldout_status"]
    if status == "NOT RUN":
        return status, "No recommendation. Development results are development-only.", [summary["reason"]]
    if status == "CANNOT-MEASURE":
        return status, "No recommendation. Repeat the invalid pass after correcting the cause.", [summary["reason"]]
    if status != "COMPLETE":
        raise ValueError(f"Unknown held-out status {status!r}")
    if summary.get("human_audit_passed") is not True or not summary.get("stage_b_commit"):
        raise ValueError("A confirmatory memo requires a passing independent human audit and Stage B commit")

    pair = summary["primary_comparison"]
    lower, upper = pair["lift_interval_per_100"]
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (lower, upper)) or lower > upper:
        raise ValueError("Invalid paired lift interval")
    lift = _finite(pair, "lift_per_100")
    minimum = _finite(summary, "minimum_lift_per_100")
    bound = _finite(pair, "false_approval_upper")
    cost = _finite(summary, "standard_cost_per_1000")
    p95 = _finite(summary, "p95_seconds")
    if minimum < 0 or not 0 <= bound <= 1 or cost < 0 or p95 < 0:
        raise ValueError("Decision values outside the measurement domain")
    misses = [
        reason for failed, reason in (
            (lower <= 0 or lift < minimum or minimum == 0, "Weighted lift condition failed."),
            (bound >= 0.02, f"False-approval upper bound {bound:.2%} reached the 2% margin."),
            (cost > 50, f"Standard API cost ${cost:.2f} per 1,000 exceeded $50."),
            (p95 > 60, f"Synchronous p95 {p95:.2f}s exceeded 60s."),
        ) if failed
    ]
    if minimum == 0:
        return "NO ROOM FOR LIFT", "Do not use the cloud model for this workload. The local reconstruction made no weighted errors on dev.", misses
    if upper < 0:
        return "LOCAL BETTER", "Do not use the cloud model for this workload. The local reconstruction did better on this data.", misses
    if lower <= 0:
        return "LIFT NOT ESTABLISHED", "Do not use the cloud model for this workload. There is no evidence it beats the local reconstruction.", misses
    if lift < minimum:
        return "LIFT BELOW MINIMUM", "Do not adopt. The cloud option did better on this data, but by less than the minimum worth paying for.", misses
    if bound >= 0.02:
        if pair["candidate_templates_with_false_approval"] == 0 and pair["false_approval_bootstrap_upper"] < 0.02:
            return "BACKSTOP NOT ESTABLISHED", "Do not pilot on this evidence alone. The study was too small to show the 2-point margin.", misses
        return "BACKSTOP FAILED", "Do not pilot. The lift may come with more false approvals than the margin allows.", misses
    if cost > 50 or p95 > 60:
        return "COST OR LATENCY FAILED", "Do not adopt at today's price or speed.", misses
    return "ALL CONDITIONS HOLD", (
        "The synthetic evidence supports a supervised pilot of the candidate under a new pre-registration."
    ), misses


def render(summary: dict[str, Any]) -> tuple[str, str]:
    title = "Polaris decision memo · Synthetic WardGate evaluation"
    outcome, recommendation, notes = decision(summary)
    complete = summary["heldout_status"] == "COMPLETE"
    details = {
        "Stage A": summary.get("stage_a_commit"),
        "Stage B": summary.get("stage_b_commit"),
        "Fixture": summary.get("fixture_sha256"),
        "Cloud candidate": summary.get("candidate"),
        "Held-out status": summary["heldout_status"],
        "Minimum detectable lift per 100": summary.get("minimum_detectable_lift_per_100") if complete else None,
        "Standard API cost per 1,000": summary.get("standard_cost_per_1000") if complete else None,
        "Synchronous p95 seconds": summary.get("p95_seconds") if complete else None,
    }
    measurement = json.dumps(
        summary.get("measurements" if complete else "dev_measurements", {}),
        indent=2, sort_keys=True, allow_nan=False,
    )
    measure_heading = "Measurements" if complete else "Development-only measurements"
    limits = (
        "The cases are synthetic. The local 8B is a reconstruction of WardGate ADR 0003. "
        "This evidence cannot establish production parity or authorize autonomous deployment. "
        "Do not use the cloud option where the air gap or data-handling rules forbid it."
    )
    markdown = [f"# {title}", "", f"## {outcome}", "", recommendation, ""]
    markdown.extend(f"- {item}" for item in notes)
    markdown.extend(["", "## Run record", ""])
    markdown.extend(f"- **{key}:** {value if value is not None else 'Pending'}" for key, value in details.items())
    markdown.extend(["", f"## {measure_heading}", "", "```json", measurement, "```", "", "## Scope", "", limits])
    escape = html.escape
    html_notes = "".join(f"<li>{escape(str(item))}</li>" for item in notes)
    html_details = "".join(
        f"<dt>{escape(key)}</dt><dd>{escape(str(value)) if value is not None else 'Pending'}</dd>"
        for key, value in details.items()
    )
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        f"<title>{escape(title)}</title><main><h1>{escape(title)}</h1>"
        f"<h2>{escape(outcome)}</h2><p>{escape(recommendation)}</p>"
        f"{f'<ul>{html_notes}</ul>' if html_notes else ''}"
        f"<h2>Run record</h2><dl>{html_details}</dl>"
        f"<h2>{measure_heading}</h2><pre>{escape(measurement)}</pre>"
        f"<h2>Scope</h2><p>{escape(limits)}</p></main></html>"
    )
    return "\n".join(markdown) + "\n", page + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    markdown, page = render(json.loads(args.summary.read_text(encoding="utf-8")))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "memo.md").write_text(markdown, encoding="utf-8")
    (args.output_dir / "memo.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
