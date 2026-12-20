"""Render a decision memo from evaluated summaries and explicit run gates."""

from __future__ import annotations

import argparse
import html
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from analysis.confirmatory import G4_WAIVED_LABEL, verify_amendment_commit

Verifier = Callable[[object], bool]


def _finite(summary: dict[str, Any], key: str) -> float:
    value = summary.get(key)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Missing or invalid measured value: {key}")
    return float(value)


def label_gate(summary: dict[str, Any], verify_commit: Verifier = verify_amendment_commit) -> str:
    """Return PASSED, WAIVED or NOT MET, refusing any summary that misstates the audit."""
    gate, passed = summary.get("label_gate"), summary.get("human_audit_passed")
    if gate == "WAIVED":
        if passed is not False or summary.get("label_status") != G4_WAIVED_LABEL:
            raise ValueError("A G4 waiver must record the failed audit and carry the exact waiver label")
        if not verify_commit(summary.get("g4_waiver_commit")):
            raise ValueError("A G4 waiver requires its recorded and verified amendment commit")
        return "WAIVED"
    if gate not in (None, "PASSED", "NOT MET"):
        raise ValueError(f"Unknown label gate {gate!r}")
    if (gate == "PASSED" and passed is not True) or (gate == "NOT MET" and passed is True):
        raise ValueError("The label gate contradicts the recorded human audit")
    return "PASSED" if passed is True else "NOT MET"


def decision(
    summary: dict[str, Any], verify_commit: Verifier = verify_amendment_commit,
) -> tuple[str, str, list[str]]:
    return _decide(summary, label_gate(summary, verify_commit))


def _decide(summary: dict[str, Any], gate: str) -> tuple[str, str, list[str]]:
    status = summary["heldout_status"]
    if status == "NOT RUN":
        return status, "No recommendation. Development results are development-only.", [summary["reason"]]
    if status == "CANNOT-MEASURE":
        return status, "No recommendation. Repeat the invalid pass after correcting the cause.", [summary["reason"]]
    if status != "COMPLETE":
        raise ValueError(f"Unknown held-out status {status!r}")
    if gate == "NOT MET" or not summary.get("stage_b_commit"):
        raise ValueError(
            "A confirmatory memo requires a passing independent human audit or a verified "
            "G4 waiver, and a Stage B commit"
        )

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
    recommendation = (
        "The synthetic evidence supports a supervised pilot of the candidate under a new pre-registration."
    )
    if gate == "WAIVED":
        recommendation += " This rests on labels that did not pass a human audit."
    return "ALL CONDITIONS HOLD", recommendation, misses


def _review_sections(review: dict[str, Any] | None) -> list[tuple[str, str | None, list[str]]]:
    """Owner recommendation, exploratory checks and open human steps, kept apart from the frozen outcome."""
    if not review:
        return []
    owner, checks = review["owner_recommendation"], review["exploratory_checks"]
    if not owner.get("by") or not owner.get("points"):
        raise ValueError("An owner recommendation needs its author and its points")
    if not checks["label"].startswith("Exploratory"):
        raise ValueError("Checks noticed after the results must be labeled exploratory")
    return [
        (f"Recommendation in {owner['by']}'s own words", owner["note"], owner["points"]),
        ("Exploratory checks (not frozen scores)", checks["label"], checks["findings"]),
        ("Open human steps", None, review["open_human_steps"]),
    ]


def render(
    summary: dict[str, Any], verify_commit: Verifier = verify_amendment_commit,
    review: dict[str, Any] | None = None,
) -> tuple[str, str]:
    title = "Polaris decision memo · Synthetic WardGate evaluation"
    gate = label_gate(summary, verify_commit)
    outcome, recommendation, notes = _decide(summary, gate)
    sections = _review_sections(review)
    complete = summary["heldout_status"] == "COMPLETE"
    banner = G4_WAIVED_LABEL if gate == "WAIVED" else None
    details = {
        "Label gate (G4)": (
            f"WAIVED, not passed (amendment {summary['g4_waiver_commit']})" if gate == "WAIVED" else gate
        ),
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
        "The cases are synthetic. The local 8B is a reconstruction of WardGate's constrained-decoding design. "
        "This evidence cannot establish production parity or authorize autonomous deployment. "
        "Do not use the cloud option where the air gap or data-handling rules forbid it."
    )
    markdown = [f"# {title}", "", *([f"> **{banner}**", ""] if banner else [])]
    markdown.extend([f"## {outcome}", "", recommendation, ""])
    markdown.extend(f"- {item}" for item in notes)
    for heading, note, points in sections:
        markdown.extend(["", f"## {heading}", "", *([f"> {note}", ""] if note else [])])
        markdown.extend(f"- {point}" for point in points)
    markdown.extend(["", "## Run record", ""])
    markdown.extend(f"- **{key}:** {value if value is not None else 'Pending'}" for key, value in details.items())
    markdown.extend(["", f"## {measure_heading}", "", "```json", measurement, "```", "", "## Scope", "", limits])
    escape = html.escape
    html_notes = "".join(f"<li>{escape(str(item))}</li>" for item in notes)
    html_sections = "".join(
        f"<h2>{escape(heading)}</h2>"
        + (f"<p><em>{escape(note)}</em></p>" if note else "")
        + "<ul>" + "".join(f"<li>{escape(point)}</li>" for point in points) + "</ul>"
        for heading, note, points in sections
    )
    html_details = "".join(
        f"<dt>{escape(key)}</dt><dd>{escape(str(value)) if value is not None else 'Pending'}</dd>"
        for key, value in details.items()
    )
    page = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        f"<title>{escape(title)}</title><main><h1>{escape(title)}</h1>"
        f"{f'<p><strong>{escape(banner)}</strong></p>' if banner else ''}"
        f"<h2>{escape(outcome)}</h2><p>{escape(recommendation)}</p>"
        f"{f'<ul>{html_notes}</ul>' if html_notes else ''}"
        f"{html_sections}"
        f"<h2>Run record</h2><dl>{html_details}</dl>"
        f"<h2>{measure_heading}</h2><pre>{escape(measurement)}</pre>"
        f"<h2>Scope</h2><p>{escape(limits)}</p></main></html>"
    )
    return "\n".join(markdown) + "\n", page + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--review", type=Path, help="Owner recommendation and exploratory checks (JSON)")
    args = parser.parse_args()
    review = json.loads(args.review.read_text(encoding="utf-8")) if args.review else None
    markdown, page = render(json.loads(args.summary.read_text(encoding="utf-8")), review=review)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "memo.md").write_text(markdown, encoding="utf-8")
    (args.output_dir / "memo.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
