"""``python -m polaris``: one entry point over the pipeline, the Advisor, Skills and agent evals.

The demo and run commands are offline. ``run`` refuses a plan with a live arm: live runs go through
the Advisor, whose policy gate decides whether spend is authorized.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from polaris.demo import STEPS, DemoOutError, load_plan, offline_authorization, run_demo

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2
LIVE_KINDS = frozenset({"claude", "local"})
DEFAULT_OUT = Path(".polaris")


def _print(value: object) -> None:
    sys.stdout.write(json.dumps(value, indent=2, sort_keys=True, default=str) + "\n")


def _demo(args: argparse.Namespace) -> int:
    if not args.offline:
        sys.stderr.write("only the offline demo exists; pass --offline\n")
        return EXIT_USAGE
    out = args.out or DEFAULT_OUT / "demo"
    try:
        steps = run_demo(out, skip=tuple(args.skip or ()))
    except DemoOutError as exc:
        sys.stderr.write(f"{exc}\n")
        return EXIT_USAGE
    width = max(len(s.name) for s in steps)
    for step in steps:
        mark = "PASS" if step.passed else "FAIL"
        sys.stdout.write(f"{mark}  {step.name:<{width}}  {step.detail}\n")
    passed = all(s.passed for s in steps)
    sys.stdout.write(
        f"\n{'demo passed' if passed else 'demo FAILED'}: summary in {out / 'demo-summary.json'}\n"
        "Mock, scripted and simulated results test the toolkit; none is a model result.\n"
    )
    return EXIT_OK if passed else EXIT_FAILED


def _validate(args: argparse.Namespace) -> int:
    from evalkit.pipeline import Pipeline  # noqa: PLC0415

    result = Pipeline().validate_dataset(args.workload, args.split)
    _print(result)
    return EXIT_OK if result["ok"] else EXIT_FAILED


def _run(args: argparse.Namespace) -> int:
    from evalkit.pipeline import Pipeline  # noqa: PLC0415
    from evalkit.plan import PlanError  # noqa: PLC0415
    from evalkit.report import write_report  # noqa: PLC0415

    try:
        plan = load_plan(args.plan)
    except (OSError, ValueError, PlanError) as exc:
        sys.stderr.write(f"cannot load plan: {exc}\n")
        return EXIT_USAGE
    live = sorted(a.name for a in plan.arms if a.kind in LIVE_KINDS)
    if live:
        sys.stderr.write(
            f"plan has live arms {live}; this command is offline only. "
            "Use the Advisor, whose policy gate authorizes spend.\n"
        )
        return EXIT_USAGE
    pipe = Pipeline()
    run_id = args.run_id or f"{plan.engagement_id}-offline"
    run_dir = args.out or DEFAULT_OUT / "runs" / run_id
    summary = pipe.run(
        plan, run_id=run_id, run_dir=run_dir, authorization=offline_authorization("polaris run")
    )
    decision = pipe.decide(plan, summary)
    write_report(summary, run_dir, decision)
    _print({"status": summary["status"], "decision": decision, "run_dir": str(run_dir)})
    return EXIT_OK if summary["status"] == "completed" else EXIT_FAILED


def _passthrough(module: str, argv: list[str]) -> int:
    if module == "skills":
        from polaris_skills.__main__ import main  # noqa: PLC0415
    elif module == "support":
        from agentic.support.__main__ import main  # noqa: PLC0415
    else:
        from advisor.cli import main  # noqa: PLC0415
    return int(main(argv) or 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="polaris", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="run every offline check end to end")
    demo.add_argument("--offline", action="store_true", help="required: the demo is offline")
    demo.add_argument("--out", type=Path, help="output directory (default .polaris/demo)")
    demo.add_argument("--skip", action="append", choices=STEPS, help="skip a step")
    demo.set_defaults(handler=_demo)

    validate = sub.add_parser("validate", help="check a workload split's manifest and cases")
    validate.add_argument("--workload", default="payables")
    validate.add_argument("--split", default="dev")
    validate.set_defaults(handler=_validate)

    run = sub.add_parser("run", help="run an offline plan (baseline and mock arms only)")
    run.add_argument("--plan", type=Path, required=True)
    run.add_argument("--run-id")
    run.add_argument("--out", type=Path)
    run.set_defaults(handler=_run)

    for name, target in (
        ("skills", "polaris_skills"),
        ("support", "agentic.support"),
        ("advisor", "advisor"),
    ):
        p = sub.add_parser(name, help=f"pass the remaining arguments to python -m {target}")
        p.add_argument("rest", nargs=argparse.REMAINDER)
        p.set_defaults(handler=None, passthrough=name)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.handler is None:
        return _passthrough(args.passthrough, list(args.rest))
    return int(args.handler(args))
