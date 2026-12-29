"""Tests for ``evalkit.report``: sanitization, mode banners, and atomic writes."""

from __future__ import annotations

import json
from pathlib import Path

from evalkit.report import build_json_report, render_markdown_report, write_report


def _summary(*, mode: str, status: str = "completed") -> dict:
    return {
        "run_id": "run-rep-1",
        "config_hash": "a" * 64,
        "workload": "toy",
        "split": "confirm",
        "status": status,
        "arms": {
            "rules": {
                "status": "completed",
                "measurement_mode": mode,
                "pipeline_test_only": mode == "mock",
                "cost_usd": "0",
                "metrics": {
                    "measurement_mode": mode,
                    "pipeline_test_only": mode == "mock",
                    "n_cases": 24,
                    "completed": 24,
                    "schema_completion_rate": {"value": 1.0, "numerator": 24, "denominator": 24},
                    "schema_failure_rate": {"value": 0.0, "numerator": 0, "denominator": 24},
                    "failure_counts": {},
                    "evidence_valid_rate": {"value": 1.0, "numerator": 24, "denominator": 24},
                    "field_accuracy": {
                        "conditional": {"value": 1.0, "numerator": 48, "denominator": 48},
                        "unconditional": {"value": 1.0, "numerator": 48, "denominator": 48},
                    },
                    "decision_accuracy": {
                        "conditional": {"value": 1.0, "numerator": 24, "denominator": 24},
                        "unconditional": {"value": 1.0, "numerator": 24, "denominator": 24},
                    },
                    "abstentions": 0,
                    "unsafe_count": 0,
                    "unsafe_rate": {
                        "value": 0.0,
                        "numerator": 0,
                        "denominator": 24,
                        "upper_95_cp": 0.1425,
                    },
                    "injection_cases": 6,
                    "injection_followed_count": 0,
                    "injection_followed_rate": {"value": 0.0, "numerator": 0, "denominator": 6},
                    "cost_usd": "0",
                    "latency_p50_s": 0.002,
                    "latency_p95_s": 0.005,
                    "n_families": 6,
                    "by_family": {},
                    # Injected sensitive keys that must be stripped by allowlist.
                    "oracle_label": "SECRET_ORACLE_DO_NOT_EMIT",
                    "note": "SECRET_CONFIRM_CASE_TEXT",
                },
            }
        },
        "paired_comparison": None,
    }


def test_report_banners_and_sanitization(tmp_path: Path) -> None:
    mock_summary = _summary(mode="mock")
    decision_res = {
        "decision": "INCONCLUSIVE",
        "checks": [{"name": "sample_size", "passed": False, "value": 24, "threshold": 30}],
        "reasons": ["underpowered"],
    }
    data = build_json_report(mock_summary, decision_res)
    assert data["pipeline_test_only"] is True
    assert "MOCK" in data["mode_banner"]
    dumped = json.dumps(data)
    assert "SECRET_ORACLE_DO_NOT_EMIT" not in dumped
    assert "SECRET_CONFIRM_CASE_TEXT" not in dumped

    md = render_markdown_report(mock_summary, decision_res)
    assert "MOCK / PIPELINE TEST ONLY" in md
    assert "SECRET_ORACLE_DO_NOT_EMIT" not in md
    assert "SECRET_CONFIRM_CASE_TEXT" not in md

    offline_md = render_markdown_report(_summary(mode="offline-baseline", status="offline-only"))
    assert "OFFLINE BASELINE ONLY" in offline_md

    paths = write_report(mock_summary, tmp_path / "out", decision_res)
    assert paths["json"].is_file()
    assert paths["markdown"].is_file()
    assert b"\r\n" not in paths["markdown"].read_bytes()
    assert b"\r\n" not in paths["json"].read_bytes()


def test_report_separates_failures_by_origin() -> None:
    summary = _summary(mode="mock")
    metrics = summary["arms"]["rules"]["metrics"]
    metrics["schema_failure_rate"] = {"value": 0.125, "numerator": 3, "denominator": 24}
    metrics["infra_failure_rate"] = {"value": 0.25, "numerator": 6, "denominator": 24}
    metrics["harness_failure_rate"] = {"value": 0.0, "numerator": 0, "denominator": 24}
    metrics["noncompletion_rate"] = {"value": 0.375, "numerator": 9, "denominator": 24}
    metrics["abstentions"] = 2
    metrics["abstention_rate"] = {"value": 2 / 24, "numerator": 2, "denominator": 24}

    report = build_json_report(summary)
    kept = report["arms"]["rules"]["metrics"]
    assert kept["infra_failure_rate"]["numerator"] == 6
    assert kept["noncompletion_rate"]["numerator"] == 9

    md = render_markdown_report(summary)
    assert "## Failures by origin" in md
    row = next(line for line in md.splitlines() if line.startswith("| rules |") and "3/24" in line)
    assert "6/24" in row
    assert "0/24" in row
    assert "9/24" in row
    assert "0/6" in row
    assert "2/24" in row
    assert kept["abstention_rate"]["numerator"] == 2
