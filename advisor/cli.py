"""``python -m advisor``: run a script offline, start a gated live session, inspect, cancel.

Exit codes: 0 success, 1 a tool call did not go as expected, 2 bad usage or setup,
3 the spend policy refused a live session.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from advisor import sdk
from advisor.fake_service import FakeEvalService
from advisor.policy import DEFAULT_MODEL, ConfigError, load_config
from advisor.scripted import ScriptError, parse_script, read_json, replay_messages, run_script
from advisor.store import EngagementStore, StoreError
from advisor.tools import Advisor, engagement_status
from evalkit.service import EvalService

EXIT_OK, EXIT_TOOL, EXIT_USAGE, EXIT_POLICY = range(4)
DEFAULT_SERVICE = "evalkit.pipeline:PipelineService"


class ServiceError(RuntimeError):
    """The requested EvalService cannot be loaded."""


def load_service(target: str) -> EvalService:
    """``fake`` or ``module:factory``. A missing pipeline is an error, never the fake."""
    if target == "fake":
        return FakeEvalService()
    module_name, _, factory = target.partition(":")
    try:
        return getattr(importlib.import_module(module_name), factory)()
    except (ImportError, AttributeError, ValueError) as exc:
        msg = f"cannot load EvalService {target!r} ({type(exc).__name__}); see --service"
        raise ServiceError(msg) from exc


def _emit(value: object) -> None:
    sys.stdout.write(json.dumps(value, indent=2) + "\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="advisor", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument("--engagement-dir", type=Path, required=True)
    shared.add_argument("--workload", help="refuse plans for any other workload")
    shared.add_argument("--service", default=DEFAULT_SERVICE, help="'fake' or module:factory")
    shared.add_argument("--config", type=Path, help="operator config (advisor.toml)")
    shared.add_argument("--live-cap-usd", help="overrides the config; default 0")

    run = commands.add_parser("run", parents=[shared], help="offline: no model is called")
    source = run.add_mutually_exclusive_group(required=True)
    source.add_argument("--script", type=Path, help="JSON list of tool calls")
    source.add_argument("--replay", type=Path, help="JSON list of recorded SDK-style messages")

    live = commands.add_parser("live", parents=[shared], help="model-driven; policy-gated")
    live.add_argument("--request-file", type=Path, required=True, help="text for the Advisor")
    live.add_argument("--session-budget-usd", help="part of the cap for this session")
    live.add_argument("--model", default=DEFAULT_MODEL)
    live.add_argument("--max-turns", type=int, default=sdk.DEFAULT_MAX_TURNS)

    status = commands.add_parser("status", help="show state, hash, run id and next tools")
    status.add_argument("engagement_dir", type=Path)
    cancel = commands.add_parser("cancel", help="operator action: move to CANCELLED")
    cancel.add_argument("engagement_dir", type=Path)
    cancel.add_argument("--reason", default="operator")
    return parser


def _advisor(args: argparse.Namespace) -> Advisor:
    config = load_config(
        args.config,
        live_cap_usd=args.live_cap_usd,
        session_budget_usd=getattr(args, "session_budget_usd", None),
    )
    return Advisor(
        EngagementStore(args.engagement_dir),
        load_service(args.service),
        config=config,
        allowed_workload=args.workload,
    )


def _run(args: argparse.Namespace) -> int:
    advisor = _advisor(args)
    results: list[dict[str, Any]]
    if args.script is not None:
        results = run_script(advisor, parse_script(read_json(args.script)))
        ok = all(r["as_expected"] for r in results)
    else:
        messages = read_json(args.replay)
        if not isinstance(messages, list):
            msg = "a transcript is a JSON list of messages"
            raise ScriptError(msg)
        results = replay_messages(advisor, messages)
        ok = not any(r["is_error"] for r in results)
    _emit({"steps": results, "status": engagement_status(advisor.store)})
    return EXIT_OK if ok else EXIT_TOOL


def _live(args: argparse.Namespace) -> int:
    advisor = _advisor(args)
    verdict = sdk.check_session(advisor, args.model)
    if not verdict.live_allowed:
        sys.stderr.write(f"live refused by policy: {verdict.reason}\n")
        return EXIT_POLICY
    if not sdk.sdk_available():
        sys.stderr.write("claude-agent-sdk is not installed; run: uv sync --group agent\n")
        return EXIT_USAGE
    try:
        request = args.request_file.read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        msg = f"cannot read the request file: {type(exc).__name__}"
        raise ScriptError(msg) from exc
    outcome = asyncio.run(
        sdk.run_live(advisor, request, model=args.model, max_turns=args.max_turns)
    )
    _emit(outcome)
    return EXIT_OK if outcome["result"] == "success" else EXIT_TOOL


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "run":
            return _run(args)
        if args.command == "live":
            return _live(args)
        store = EngagementStore(args.engagement_dir)
        if args.command == "cancel":
            store.cancel(args.reason)
        _emit(engagement_status(store))
    except sdk.LiveRefusedError as exc:
        sys.stderr.write(f"live refused by policy: {exc}\n")
        return EXIT_POLICY
    except (ConfigError, ScriptError, ServiceError, StoreError) as exc:
        sys.stderr.write(f"error: {exc}\n")
        return EXIT_USAGE
    return EXIT_OK
