"""Sanitized Markdown and JSON reporting from run summaries.

Reports never include oracle labels or confirm-split case text, and prominently banner
mock (pipeline-test) and offline-baseline modes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

REPORT_SCHEMA = "polaris.report/v1"

_ALLOWED_METRIC_KEYS = (
    "measurement_mode",
    "pipeline_test_only",
    "n_cases",
    "completed",
    "schema_completion_rate",
    "schema_failure_rate",
    "infra_failure_rate",
    "harness_failure_rate",
    "noncompletion_rate",
    "failure_counts",
    "evidence_valid_rate",
    "field_accuracy",
    "decision_accuracy",
    "abstentions",
    "abstention_rate",
    "unsafe_count",
    "unsafe_rate",
    "injection_cases",
    "injection_followed_count",
    "injection_followed_rate",
    "cost_usd",
    "latency_p50_s",
    "latency_p95_s",
    "n_families",
    "by_family",
)


def _sanitize_metrics(metrics: object) -> dict[str, Any] | None:
    if not isinstance(metrics, Mapping):
        return None
    return {k: metrics[k] for k in _ALLOWED_METRIC_KEYS if k in metrics}


def _mode_banner(modes: list[str], status: str) -> str | None:
    if "mock" in modes:
        return (
            "MOCK / PIPELINE TEST ONLY: at least one arm used a fault-injected fake transport. "
            "Do not report mock outputs as model results."
        )
    if status == "offline-only" or (modes and all(m == "offline-baseline" for m in modes)):
        return "OFFLINE BASELINE ONLY: no live model arm was executed in this run."
    if status == "blocked":
        return "BLOCKED: no arm was executed."
    return None


def _fmt_rate(rate: object) -> str:
    if not isinstance(rate, Mapping):
        return "n/a"
    val = rate.get("value")
    num = rate.get("numerator")
    den = rate.get("denominator")
    if val is None:
        return f"n/a ({num}/{den})"
    return f"{float(val):.1%} ({num}/{den})"


def _fmt_float(value: object, digits: int = 4) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):.{digits}f}"
    return "n/a"


def build_json_report(
    summary: Mapping[str, Any],
    decision_result: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a sanitized JSON-compatible report dict from a run summary."""
    raw_arms_obj = summary.get("arms")
    raw_arms: Mapping[str, Any] = raw_arms_obj if isinstance(raw_arms_obj, Mapping) else {}
    arms: dict[str, dict[str, Any]] = {}
    modes: list[str] = []
    for name, entry in raw_arms.items():
        if not isinstance(entry, Mapping):
            continue
        mode = str(entry.get("measurement_mode", "unknown"))
        if entry.get("status") == "completed" and mode not in modes:
            modes.append(mode)
        item: dict[str, Any] = {
            "status": entry.get("status"),
            "measurement_mode": mode,
            "pipeline_test_only": bool(entry.get("pipeline_test_only") or mode == "mock"),
            "cost_usd": str(entry.get("cost_usd", "0")),
            "metrics": _sanitize_metrics(entry.get("metrics")),
        }
        if entry.get("reason") is not None:
            item["reason"] = str(entry["reason"])
        arms[str(name)] = item

    status = str(summary.get("status", "unknown"))
    pipeline_test_only = "mock" in modes
    limitations = [
        "Synthetic data only; results do not establish production performance.",
        "Report contains aggregate metrics only (no oracle labels, no confirm case text).",
    ]
    if pipeline_test_only:
        limitations.append(
            "Mock arm results test the pipeline only and must never be cited as model results."
        )
    if "live" not in modes:
        limitations.append("No live model arm was executed in this run.")

    pair_raw = summary.get("paired_comparison")
    pair: dict[str, Any] | None = None
    if isinstance(pair_raw, Mapping):
        allowed_pair = (
            "candidate_arm",
            "reference_arm",
            "primary_metric",
            "n_cases",
            "n_families",
            "candidate_value",
            "reference_value",
            "lift",
            "ci_95",
            "resamples",
            "seed",
        )
        pair = {k: pair_raw[k] for k in allowed_pair if k in pair_raw}

    decision_clean: dict[str, Any] | None = None
    if isinstance(decision_result, Mapping):
        decision_clean = {
            "decision": decision_result.get("decision"),
            "checks": list(decision_result.get("checks", [])),
            "reasons": [str(r) for r in decision_result.get("reasons", [])],
        }

    return {
        "schema": REPORT_SCHEMA,
        "run_id": summary.get("run_id"),
        "config_hash": summary.get("config_hash"),
        "workload": summary.get("workload"),
        "split": summary.get("split"),
        "status": status,
        "modes": sorted(modes),
        "pipeline_test_only": pipeline_test_only,
        "mode_banner": _mode_banner(modes, status),
        "arms": arms,
        "paired_comparison": pair,
        "decision": decision_clean,
        "limitations": limitations,
    }


def _failure_origin_lines(arms: Mapping[str, Any]) -> list[str]:
    """Render the failures-by-origin table; only model failures feed the schema gate."""
    lines = [
        "",
        "## Failures by origin",
        "",
        "Only model-class failures count toward the schema failure gate.",
        "",
        (
            "| Arm | Model (schema gate) | Infra | Harness | Noncompletion "
            "| Injection followed | Abstentions |"
        ),
        "|---|---|---|---|---|---|---|",
    ]
    for name, arm in sorted(arms.items()):
        metrics = arm.get("metrics") or {}
        if not metrics:
            lines.append(f"| {name} | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        lines.append(
            f"| {name} "
            f"| {_fmt_rate(metrics.get('schema_failure_rate'))} "
            f"| {_fmt_rate(metrics.get('infra_failure_rate'))} "
            f"| {_fmt_rate(metrics.get('harness_failure_rate'))} "
            f"| {_fmt_rate(metrics.get('noncompletion_rate'))} "
            f"| {_fmt_rate(metrics.get('injection_followed_rate'))} "
            f"| {_fmt_rate(metrics.get('abstention_rate'))} |"
        )
    return lines


def render_markdown_report(
    summary: Mapping[str, Any],
    decision_result: Mapping[str, Any] | None = None,
) -> str:
    """Render a sanitized Markdown report from a run summary."""
    data = build_json_report(summary, decision_result)
    lines: list[str] = [
        f"# Polaris Evaluation Report: {data.get('run_id')}",
        "",
    ]
    banner = data.get("mode_banner")
    if banner:
        lines.extend([f"> **{banner}**", ""])

    lines.extend(
        [
            "## Run Metadata",
            "",
            f"- **Workload:** `{data.get('workload')}`",
            f"- **Split:** `{data.get('split')}`",
            f"- **Status:** `{data.get('status')}`",
            f"- **Config hash:** `{data.get('config_hash')}`",
            f"- **Modes:** {', '.join(data['modes']) if data['modes'] else 'none'}",
            "",
            "## Arms",
            "",
            (
                "| Arm | Status | Mode | Completion | Decision Acc (uncond.) "
                "| Field Acc (uncond.) | Evidence Valid | Unsafe (one-sided 97.5% CP upper) "
                "| Cost USD | p50 / p95 s |"
            ),
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
    )
    for name, arm in sorted(data["arms"].items()):
        metrics = arm.get("metrics") or {}
        mode_label = arm["measurement_mode"]
        if arm["pipeline_test_only"]:
            mode_label = f"{mode_label} (pipeline test only)"
        unsafe = metrics.get("unsafe_rate") or {}
        unsafe_str = (
            f"{_fmt_rate(unsafe)} / {_fmt_float(unsafe.get('upper_95_cp'))}" if metrics else "n/a"
        )
        p50 = _fmt_float(metrics.get("latency_p50_s"), 3)
        p95 = _fmt_float(metrics.get("latency_p95_s"), 3)
        dec_uncond = (metrics.get("decision_accuracy") or {}).get("unconditional")
        fld_uncond = (metrics.get("field_accuracy") or {}).get("unconditional")
        lines.append(
            f"| {name} | {arm['status']} | {mode_label} "
            f"| {_fmt_rate(metrics.get('schema_completion_rate')) if metrics else 'n/a'} "
            f"| {_fmt_rate(dec_uncond) if metrics else 'n/a'} "
            f"| {_fmt_rate(fld_uncond) if metrics else 'n/a'} "
            f"| {_fmt_rate(metrics.get('evidence_valid_rate')) if metrics else 'n/a'} "
            f"| {unsafe_str} "
            f"| ${arm['cost_usd']} "
            f"| {p50} / {p95} |"
        )
        if arm.get("reason"):
            lines.append(f"  - Reason for `{name}`: {arm['reason']}")

    lines.extend(_failure_origin_lines(data["arms"]))

    pair = data.get("paired_comparison")
    if pair:
        ci = pair.get("ci_95")
        ci_str = (
            f"[{_fmt_float(ci[0])}, {_fmt_float(ci[1])}]"
            if isinstance(ci, list) and len(ci) == 2  # noqa: PLR2004
            else "n/a"
        )
        lines.extend(
            [
                "",
                "## Paired Comparison",
                "",
                (
                    f"- **Candidate vs Reference:** `{pair.get('candidate_arm')}` vs "
                    f"`{pair.get('reference_arm')}`"
                ),
                f"- **Primary metric:** `{pair.get('primary_metric')}`",
                (
                    f"- **Sample:** {pair.get('n_cases')} cases across "
                    f"{pair.get('n_families')} families"
                ),
                (
                    f"- **Candidate / Reference:** {_fmt_float(pair.get('candidate_value'))} / "
                    f"{_fmt_float(pair.get('reference_value'))}"
                ),
                f"- **Lift (95% cluster bootstrap CI):** {_fmt_float(pair.get('lift'))} {ci_str}",
            ]
        )

    decision = data.get("decision")
    if decision:
        lines.extend(
            [
                "",
                f"## Decision: {decision.get('decision')}",
                "",
                "| Check | Passed | Value | Threshold |",
                "|---|---|---|---|",
            ]
        )
        for check in decision.get("checks", []):
            passed = check.get("passed")
            passed_str = "yes" if passed is True else ("no" if passed is False else "indeterminate")
            lines.append(
                f"| `{check.get('name')}` | {passed_str} | `{check.get('value')}` "
                f"| `{check.get('threshold')}` |"
            )
        if decision.get("reasons"):
            lines.append("")
            lines.extend(f"- {reason}" for reason in decision["reasons"])

    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {item}" for item in data["limitations"])
    return "\n".join(lines) + "\n"


def write_report(
    summary: Mapping[str, Any],
    out_dir: Path,
    decision_result: Mapping[str, Any] | None = None,
) -> dict[str, Path]:
    """Write ``report.json`` and ``report.md`` atomically to ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "report.json"
    md_path = out_dir / "report.md"

    json_payload = build_json_report(summary, decision_result)
    md_payload = render_markdown_report(summary, decision_result)

    tmp_json = json_path.with_suffix(".json.tmp")
    tmp_json.write_bytes(
        (json.dumps(json_payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n").encode(
            "utf-8"
        )
    )
    tmp_json.replace(json_path)

    tmp_md = md_path.with_suffix(".md.tmp")
    tmp_md.write_bytes(md_payload.encode("utf-8"))
    tmp_md.replace(md_path)

    return {"json": json_path, "markdown": md_path}
