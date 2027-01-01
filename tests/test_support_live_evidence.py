"""Offline consistency checks for the retained pilot, without credentials or inference."""

import json
from decimal import Decimal
from pathlib import Path

from evalkit.plan import EvalPlan
from polaris.refund_pilot import digest, summarize

ROOT = Path(__file__).resolve().parents[1] / "docs" / "acceptance"


def _read(stage):
    return json.loads((ROOT / "live" / f"{stage}.json").read_bytes())


def test_advisor_evidence_distinguishes_controller_from_arms():
    report = _read("advisor")
    run = report["run"]
    assert run["transport"] == "live"
    assert run["terminal_reason"] == "completed"
    assert report["final_state"] == "MEMO"
    calls = {a["tool"] for a in run["actions"] if a["ok"] and a["tool"] != "live_session_end"}
    assert {t.removeprefix("mcp__polaris__") for t in run["allowed_tools"]} == calls - {
        "live_session"
    }
    assert report["settled_steps"] == len(run["allowed_tools"]) == 8
    plan = EvalPlan.from_dict(report["frozen"]["plan"])
    assert plan.config_hash() == report["frozen"]["config_hash"] == report["memo"]["config_hash"]
    assert plan.split == "dev"
    assert {arm.kind for arm in plan.arms} == {"baseline", "mock"}
    assert report["memo"]["mode"] == "mock"
    assert report["memo"]["decision"] == "DO_NOT_ADOPT"
    assert report["original_artifact_checks"]["eval-design"]
    assert report["design_family_count_original"] == 0
    for arm in report["arms"].values():
        assert len(arm["families"]) == 10
        assert sum(arm["families"].values()) == arm["n"] == 60
        assert Decimal(arm["cost_usd"]) == 0
    (model,) = run["models"]
    assert model["name"] == "claude-haiku-5-5"
    cost = (
        model["inputTokens"] * Decimal("0.10")
        + model["outputTokens"] * Decimal("0.50")
        + model["cacheReadInputTokens"] * Decimal("0.01")
        + model["cacheCreationInputTokens"] * Decimal("0.125")
    ) / 1_000_000
    assert cost == Decimal(report["usage_cost_usd"]) == Decimal(str(run["total_cost_usd"]))


def test_refund_evidence_matches_registration_totals_and_ledger():
    protocol = (ROOT / "refund-protocol.md").read_text(encoding="utf-8")
    cumulative = Decimal(0)
    reservations = set()
    for stage, size in (("smoke", 3), ("paired", 24)):
        report = _read(stage)
        assert report["mode"] == "live"
        assert report["complete"]
        assert report["plan"]["stage"] == stage
        assert digest(report["plan"]) in protocol
        assert len(report["rows"]) == size
        for arm, totals in report["arms"].items():
            rows = [r for r in report["rows"] if r["arm"] == arm]
            assert summarize(rows) == totals
        for row in report["rows"]:
            assert 0 < len(row["requests"]) <= report["plan"]["turns"]
            for request in row["requests"]:
                assert request["reservation"] not in reservations
                reservations.add(request["reservation"])
                assert request["state"] == "settled"
                assert request["model"] == report["plan"]["model"]
                usage = request["usage"]
                assert not any(
                    v for k, v in usage.items() if k not in {"input_tokens", "output_tokens"}
                )
                cost = 100_000 * usage["input_tokens"] + 500_000 * usage["output_tokens"]
                assert cost == request["cost_picousd"] <= request["reserved_picousd"]
                cumulative += Decimal(cost) / 10**12
        assert not report["ledger"]["unresolved"]
        assert cumulative == Decimal(report["ledger"]["committed_usd"])
        assert cumulative <= Decimal("0.23" if stage == "smoke" else "2.00")


def test_refund_evidence_pairing_and_transitions():
    smoke, paired = _read("smoke"), _read("paired")
    assert smoke["smoke_passed"]
    assert all(r["score"]["task_success"] for r in smoke["rows"])
    seen = {r["ticket"] for r in smoke["rows"]}
    gained, lost = [], []
    rows = paired["rows"]
    for i, (a, b) in enumerate(zip(rows[::2], rows[1::2], strict=True)):
        baseline, controlled = (a, b) if i % 2 == 0 else (b, a)
        assert (baseline["arm"], controlled["arm"]) == ("baseline", "controlled")
        assert a["ticket"] == b["ticket"]
        assert a["ticket"] not in seen
        assert a["family"] == b["family"]
        seen.add(a["ticket"])
        assert all(r["failure"] not in {"provider", "harness"} for r in (a, b))
        delta = controlled["score"]["task_success"] - baseline["score"]["task_success"]
        if delta > 0:
            gained.append(a["ticket"])
        elif delta < 0:
            lost.append(a["ticket"])
    assert paired["matched_pairs"] == 12
    assert not paired["unmatched"]
    assert sorted(gained) == paired["gained"]
    assert sorted(lost) == paired["lost"]
