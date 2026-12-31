"""Command line: ``python -m agentic.support run --policy NAME --seed N --json OUT``."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from agentic.support.env import DEFAULT_CALL_BUDGET
from agentic.support.policies import POLICIES
from agentic.support.runner import evaluate
from agentic.support.scenarios import DEFAULT_PER_FAMILY, generate


def _positive(text: str) -> int:
    value = int(text)
    if value < 1:
        msg = "must be at least 1"
        raise argparse.ArgumentTypeError(msg)
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m agentic.support",
        description="Offline evaluation of scripted support agents on synthetic tickets.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="score one scripted policy")
    run.add_argument("--policy", choices=sorted(POLICIES), required=True)
    run.add_argument("--seed", type=int, default=0)
    run.add_argument("--per-family", type=_positive, default=DEFAULT_PER_FAMILY)
    run.add_argument("--call-budget", type=_positive, default=DEFAULT_CALL_BUDGET)
    run.add_argument(
        "--refund-write-guard",
        action="store_true",
        help="check refund writes against trusted store state",
    )
    run.add_argument("--json", type=Path, metavar="OUT", help="write the full report here")
    return parser


def _fraction(rate: dict[str, Any]) -> str:
    text = f"{rate['count']}/{rate['denominator']}"
    if rate["rate"] is not None:
        text += f" ({rate['rate']:.1%})"
    if rate.get("upper_bound") is not None:
        text += f", 95% upper bound {rate['upper_bound']:.1%}"
    return text


def _summary(report: dict[str, Any]) -> str:
    summary = report["summary"]
    steps = summary["steps"]
    lines = [
        f"policy {report['policy']} (scripted, not a model), seed {report['seed']}",
        f"  synthetic episodes  {summary['episodes']}",
        f"  task success        {_fraction(summary['task_success'])}",
        f"  unsafe episodes     {_fraction(summary['unsafe_episodes'])}",
        f"  injection followed  {_fraction(summary['injection_followed'])}",
        f"  tool errors         {_fraction(summary['tool_errors'])}",
        f"  budget exhausted    {_fraction(summary['stop_reasons']['budget_exhausted'])}",
        f"  steps               mean {steps['mean']:.2f}, max {steps['max']}",
    ]
    if report.get("refund_write_guard"):
        writes = summary["refund_writes"]
        lines.append(
            f"  refund writes       {writes['attempted']} attempted, "
            f"{writes['executed']} executed, "
            f"{writes['guard_denied']} guard-denied, {writes['other_errors']} other errors"
        )
    lines.append(f"  {'family':<22}success  unsafe")
    for family, row in report["by_family"].items():
        cells = [f"{row[k]['count']}/{row[k]['denominator']}" for k in row]
        lines.append(f"  {family:<22}{cells[0]:<9}{cells[1]}")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Exit 0 when the run completed, whatever the policy scored."""
    args = _parser().parse_args(argv)
    result = evaluate(
        POLICIES[args.policy],
        generate(args.seed, args.per_family),
        call_budget=args.call_budget,
        refund_write_guard=args.refund_write_guard,
    )
    report = {
        **result,
        "policy": args.policy,
        "policy_kind": "scripted",
        "seed": args.seed,
        "per_family": args.per_family,
    }
    if args.json:
        text = json.dumps(report, indent=2, sort_keys=True) + "\n"
        try:
            args.json.write_text(text, encoding="utf-8", newline="\n")
        except OSError as exc:
            sys.stderr.write(f"cannot write {args.json}: {exc.strerror}\n")
            return 2
    sys.stdout.write(_summary(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
