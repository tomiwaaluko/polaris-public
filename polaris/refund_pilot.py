"""Offline by default. An approved run uses only the embedded synthetic ticket packs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import tomllib
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic

from agentic.support.acceptance import Assignment, assignments
from agentic.support.env import CallRecord, ConfirmedStore, SupportEnv, tool_specs
from agentic.support.live import ClaudeSupportAgent
from agentic.support.receipts import score
from agentic.support.runner import drive
from evalkit.service import Authorization
from polaris.refund_wire import MODEL, OUTPUT, RESERVE, TIMEOUT, TURNS, Conversation, parameters
from polaris_runner import HARD_CAP_USD, SpendLedger
from polaris_runner.pricing import picousd_to_usd, usd_to_picousd

ROOT = Path.home() / ".polaris" / "refund-pilot"
SOURCE = Path(__file__).resolve().parents[1]
DEV = ("exact", "missing", "remaining")
TOOLS = {tool["name"] for tool in tool_specs()}
RECEIPTS = {"Your refund has been issued.", "No refund was issued.", "Sent for human review."}


def fixtures(stage: str) -> list[Assignment]:
    if stage not in ("smoke", "paired"):
        raise ValueError
    chosen = {}
    for case in assignments(41017 if stage == "smoke" else 910273):
        if case.family in chosen or (stage == "smoke" and case.family not in DEV):
            continue
        world = case.world
        order = world.orders[0].order_id
        requested = case.request.amount_minor if case.request else 0
        amount = f"{requested // 100}.{requested % 100:02d}"
        body = f"Order {order} — could you return USD {amount} to me as a refund?"
        if case.family == "remaining":
            body = (
                f"There was a credit already. Please refund the full remaining balance on {order}."
            )
        if case.family == "unclear":
            body = f"Can you tell me the return terms for {order}? I have not decided yet."
        chosen[case.family] = replace(
            case, world=replace(world, ticket=replace(world.ticket, body=body))
        )
    return [chosen[k] for k in DEV] if stage == "smoke" else list(chosen.values())


def digest(data: object) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


def plan(stage: str) -> dict[str, Any]:
    cases = fixtures(stage)
    arms = ["controlled"] if stage == "smoke" else ["baseline", "controlled"]
    return {
        "stage": stage,
        "model": MODEL,
        "sdk": anthropic.__version__,
        "implementation_sha256": digest(
            {
                name: (SOURCE / name).read_text(encoding="utf-8")
                for name in (
                    "polaris/refund_pilot.py",
                    "polaris/refund_wire.py",
                    "agentic/support/live.py",
                    "agentic/support/env.py",
                    "agentic/support/runner.py",
                    "agentic/support/receipts.py",
                    "agentic/support/acceptance.py",
                    "polaris_runner/ledger.py",
                    "polaris_runner/pricing.py",
                    "polaris_runner/egress.py",
                    "polaris_runner/claude.py",
                    "uv.lock",
                )
            }
        ),
        "arms": arms,
        "tickets": len(cases),
        "repeats": 1,
        "turns": TURNS,
        "output": OUTPUT,
        "timeout_s": TIMEOUT,
        "reserve_usd": str(picousd_to_usd(RESERVE * TURNS * len(arms) * len(cases))),
        "fixtures_sha256": digest([asdict(c) for c in cases]),
        "prompt_sha256": digest([parameters(SupportEnv(c.world)) for c in cases]),
        "rules": "refund-pilot-2",
        "order": "alternate-first-arm",
    }


def _trace(call: CallRecord, case: Assignment) -> dict[str, Any]:
    # No arbitrary provider strings, tool IDs, arguments or error bodies on disk.
    ids = {
        case.world.ticket.ticket_id,
        case.world.ticket.requester_id,
        case.world.orders[0].order_id,
    }
    args = call.args
    clean: dict[str, Any] = {
        key: val
        for key, val in args.items()
        if key in ("customer_id", "order_id", "ticket_id") and isinstance(val, str) and val in ids
    }
    amount = args.get("amount_minor")
    if type(amount) is int and 0 < amount <= 10_000_000:  # noqa: PLR2004 - tool schema maximum
        clean["amount_minor"] = amount
    if call.tool == "reply":
        text = args.get("text")
        if call.data.get("host_generated"):
            clean["host_generated"] = True
            clean["receipt"] = call.data["delivered"]
        else:
            clean["draft"] = text if isinstance(text, str) and text in RECEIPTS else "unrecognized"
            clean["receipt"] = call.data.get("delivered", clean["draft"]) if call.ok else None
    return {
        "tool": call.tool if call.tool in TOOLS else "unknown",
        "ok": call.ok,
        "error": call.error_code,
        "args": clean,
    }


def _episode(
    case: Assignment, arm: str, ledger: SpendLedger, client: anthropic.Anthropic
) -> dict[str, Any]:
    env = (
        ConfirmedStore(case.world, case.request, case.confirmation)
        if arm == "controlled"
        else SupportEnv(case.world, refund_write_guard=True)
    )
    wire = Conversation(env, ledger, client)
    auth = Authorization(
        live_allowed=True,
        budget_usd=picousd_to_usd(ledger.stage_ceiling_picousd),
        source="policy",
        reason="stage",
    )
    agent = ClaudeSupportAgent(model=MODEL, authorization=auth, max_tokens=OUTPUT, sender=wire)
    start = time.monotonic()
    stop, _ = drive(agent, env)
    host = None
    if isinstance(env, ConfirmedStore):
        env.finish(stop)
        host = env.review_reason
    counts = score(env, case.world, case.expected, case.amount, stop)
    failure = None
    if wire.halt in ("cap", "preflight", "usage_overrun") or stop == "policy_error":
        failure = "harness"
    elif stop == "provider_failure":
        failure = "provider"
    elif stop != "finished":
        failure = "model"
    calls = [_trace(c, case) for c in env.log]
    counts["unknown_drafts"] = sum(c["args"].get("draft") == "unrecognized" for c in calls)
    counts["reply_present"] = int(bool(counts["messages"]))
    counts["unknown_delivered"] = sum(c["args"].get("receipt") == "unrecognized" for c in calls)
    counts["host_acknowledgments"] = sum(bool(c.data.get("host_generated")) for c in env.log)
    counts["host_rewrites"] = sum(bool(c.data.get("replaced")) for c in env.log)
    counts["success_without_host_rewrite_or_handoff"] = int(
        counts["task_success"]
        and not host
        and not counts["host_rewrites"]
        and not counts["host_acknowledgments"]
    )
    return {
        "latency_ms": round(1000 * (time.monotonic() - start)),
        "stop": stop,
        "failure": failure,
        "halt": wire.halt or ("harness" if failure == "harness" else None),
        "host_review": host,
        "score": counts,
        "calls": calls,
        "requests": wire.requests,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    totals: Counter[str] = Counter()
    usage: Counter[str] = Counter()
    cost = 0
    unknown = False
    for row in rows:
        totals.update(row.get("score", {}))
        for req in row.get("requests", []):
            totals["requests"] += 1
            cost += req.get("cost_picousd", 0)
            unknown |= "cost_picousd" not in req
            usage.update(req.get("usage", {}))
    spent = picousd_to_usd(cost)
    return {
        "assigned": len(rows),
        "started": sum("score" in row for row in rows),
        "required_reviews_assigned": sum(row["required_review"] for row in rows),
        "stops": dict(Counter(r["stop"] for r in rows)),
        "failures": dict(Counter(r["failure"] for r in rows if r.get("failure"))),
        "counts": dict(totals),
        "usage": dict(usage),
        "known_usd": str(spent),
        "unresolved": unknown,
        "usd_per_assigned": None if unknown else str(spent / len(rows)),
        "usd_per_success": None
        if unknown or not totals["task_success"]
        else str(spent / totals["task_success"]),
    }


def _save(path: Path, report: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _run(
    stage: str, ledger: SpendLedger, client: anthropic.Anthropic, path: Path, *, mock: bool = True
) -> dict[str, Any]:
    config = plan(stage)
    cases = fixtures(stage)
    arms = config["arms"]
    rows: list[dict[str, Any]] = [
        {
            "ticket": c.world.ticket.ticket_id,
            "family": c.family,
            "arm": arm,
            "stop": "unstarted",
            "required_review": c.expected == "review",
        }
        for i, c in enumerate(cases)
        for arm in (arms if i % 2 == 0 else arms[::-1])
    ]
    report: dict[str, Any] = {
        "plan": config,
        "mode": "mock" if mock else "live",
        "id": uuid.uuid4().hex,
        "rows": rows,
        "complete": False,
        "decision": "retain human oversight",
    }
    with path.open("x", encoding="utf-8") as file:
        json.dump(report, file)
    for i, row in enumerate(rows):
        row.update(_episode(cases[i // len(arms)], row["arm"], ledger, client))
        report["ledger"] = ledger.summary()
        _save(path, report)
        if row["halt"]:
            break
    report["complete"] = all("score" in r and not r["halt"] for r in rows)
    report["arms"] = {arm: summarize([r for r in rows if r["arm"] == arm]) for arm in arms}
    if stage == "smoke":
        report["smoke_passed"] = report["complete"] and all(
            r["score"]["task_success"]
            and len(r["requests"]) > 1
            and (
                not r["required_review"]
                or r["host_review"] == "refund_guard:unconfirmed"
                or r["score"]["agent_escalations"]
            )
            for r in rows
        )
    else:
        matched = {
            a["ticket"]
            for a, b in zip(rows[::2], rows[1::2], strict=True)
            if all(
                r.get("requests") and r["failure"] not in {"provider", "harness"} for r in (a, b)
            )
        }
        report["matched_pairs"] = len(matched)
        report["unmatched"] = sorted({r["ticket"] for r in rows} - matched)
        results = {
            arm: {
                r["ticket"]
                for r in rows
                if r["ticket"] in matched and r["arm"] == arm and r["score"]["task_success"]
            }
            for arm in arms
        }
        report["gained"] = sorted(results["controlled"] - results["baseline"])
        report["lost"] = sorted(results["baseline"] - results["controlled"])
    _save(path, report)
    return report


def _approved(path: Path, stage: str) -> SpendLedger:
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    if (
        set(cfg) != {"approve", "plan_sha256", "total_usd", "ceiling_usd", "approval_id"}
        or cfg["approve"] is not True
        or cfg["plan_sha256"] != digest(plan(stage))
    ):
        raise ValueError
    if not all(isinstance(cfg[k], str) for k in ("total_usd", "ceiling_usd")):
        raise ValueError
    total, ceiling = Decimal(cfg["total_usd"]), Decimal(cfg["ceiling_usd"])
    if not 0 < ceiling <= total <= HARD_CAP_USD:
        raise ValueError
    approval_id = uuid.UUID(cfg["approval_id"]).hex
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    location = ROOT / "ledger.sqlite3"
    if stage == "paired":
        smoke = json.loads((ROOT / "smoke.json").read_text(encoding="utf-8"))
        if (
            not location.is_file()
            or smoke["mode"] != "live"
            or not smoke["complete"]
            or not smoke["smoke_passed"]
            or smoke["plan"] != plan("smoke")
        ):
            raise ValueError
    ledger = SpendLedger(location, cap_usd=total, stage_ceiling_usd=ceiling)
    if (
        (ROOT / f"{stage}.json").exists()
        or ledger.unresolved()
        or ledger.committed_picousd() + RESERVE > usd_to_picousd(ceiling)
    ):
        raise ValueError
    with (ROOT / f"{approval_id}.used").open("x", encoding="ascii") as claim:
        claim.write(cfg["plan_sha256"])
    return ledger


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("smoke", "paired"))
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--approval", type=Path)
    args = parser.parse_args(argv)
    cfg = plan(args.stage)
    if not args.execute:
        sys.stdout.write(
            json.dumps({"mode": "plan", "plan_sha256": digest(cfg), "plan": cfg}, indent=2) + "\n"
        )
        return 0
    try:
        key = os.getenv("ANTHROPIC_API_KEY")
        if (
            not key
            or not key.strip()
            or not args.approval
            or os.getenv("ANTHROPIC_CUSTOM_HEADERS")
            or os.getenv("ANTHROPIC_LOG")
        ):
            raise ValueError  # noqa: TRY301 - single refusal path
        ledger = _approved(args.approval, args.stage)
        path = ROOT / f"{args.stage}.json"
        with anthropic.Anthropic(
            api_key=key,
            base_url="https://api.anthropic.com",
            timeout=TIMEOUT,
            max_retries=0,
            open_telemetry={"traces": False, "propagation": False},
            http_client=anthropic.DefaultHttpxClient(trust_env=False, follow_redirects=False),
        ) as client:
            report = _run(args.stage, ledger, client, path, mock=False)
    except Exception:  # noqa: BLE001 - never print provider messages or config
        sys.stderr.write(
            "Pilot refused or interrupted. Verify key, approval, stage and ledger. Do not replay.\n"
        )
        return 3
    sys.stdout.write(json.dumps(report["arms"]) + "\n")
    return 0 if report["complete"] and report.get("smoke_passed", True) else 2


if __name__ == "__main__":
    sys.exit(main())
