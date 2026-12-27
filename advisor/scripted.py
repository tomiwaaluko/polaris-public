"""Offline drivers: a fixed script, or a recorded model transcript. No model is called.

Both go through ``Advisor.dispatch``, exactly like the live SDK adapter, so everything
the dispatcher refuses in live mode is refused here too.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from advisor.state import TOOL_NAMES
from advisor.tools import Advisor, call_digest

MCP_SERVER_NAME = "polaris"
MCP_PREFIX = f"mcp__{MCP_SERVER_NAME}__"
MCP_TOOL_NAMES: tuple[str, ...] = tuple(MCP_PREFIX + name for name in TOOL_NAMES)
MAX_STEPS = 200
_STEP_KEYS = {"tool", "arguments", "expect_error"}


class ScriptError(ValueError):
    """The script or transcript is malformed, or does not belong to this engagement."""


@dataclass(frozen=True)
class Step:
    tool: str
    arguments: dict[str, Any]
    expect_error: str | None = None  # the step is meant to be refused with this code

    def met_by(self, result: Mapping[str, Any]) -> bool:
        if self.expect_error is None:
            return result["ok"] is True
        return result["ok"] is False and result["error"]["code"] == self.expect_error


def parse_script(data: object) -> list[Step]:
    """Validate ``[{"tool", "arguments", "expect_error"?}, ...]``."""
    if not isinstance(data, list) or not 1 <= len(data) <= MAX_STEPS:
        msg = f"a script is a JSON list of 1 to {MAX_STEPS} steps"
        raise ScriptError(msg)
    steps = []
    for index, raw in enumerate(data):
        if (
            not isinstance(raw, dict)
            or not set(raw) <= _STEP_KEYS
            or not isinstance(raw.get("tool"), str)
            or not isinstance(raw.get("arguments", {}), dict)
            or not isinstance(raw.get("expect_error"), str | None)
        ):
            msg = f"step {index} must be an object with tool, arguments and expect_error"
            raise ScriptError(msg)
        steps.append(Step(raw["tool"], raw.get("arguments", {}), raw.get("expect_error")))
    return steps


def read_json(path: Path) -> Any:  # noqa: ANN401 - any JSON value
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        msg = f"cannot read {path.name}: {type(exc).__name__}"
        raise ScriptError(msg) from exc


def _resume_index(steps: list[Step], settled: tuple[str, ...]) -> int:
    """First step after the last settled one. Earlier refused steps are not retried."""
    pending = list(settled)
    start = 0
    for index, step in enumerate(steps):
        if pending and call_digest(step.tool, step.arguments) == pending[0]:
            pending.pop(0)
            start = index + 1
    if pending:
        msg = "this engagement has completed calls that are not in the script"
        raise ScriptError(msg)
    return start


def run_script(advisor: Advisor, steps: list[Step]) -> list[dict[str, Any]]:
    """Execute the steps in order, stopping at the first one that does not go as declared.

    Calling this again on the same engagement directory resumes after the last settled
    step, so a crash never makes a settled call run twice.
    """
    results = []
    for step in steps[_resume_index(steps, advisor.store.load().settled) :]:
        result = advisor.dispatch(step.tool, step.arguments)
        met = step.met_by(result)
        results.append({"tool": step.tool, "as_expected": met, **result})
        if not met:
            break
    return results


def dispatch_mcp(advisor: Advisor, name: object, arguments: object) -> dict[str, Any]:
    """Dispatch a model's tool call by its full MCP name. Any other name is refused."""
    if name not in MCP_TOOL_NAMES:
        return advisor.refuse_unknown_tool(name)
    return advisor.dispatch(str(name).removeprefix(MCP_PREFIX), arguments)


def replay_messages(advisor: Advisor, messages: Iterable[object]) -> list[dict[str, Any]]:
    """Feed recorded SDK-style messages (stream-json dicts) through the dispatcher.

    Only ``tool_use`` blocks of assistant messages act. Text, thinking, user, system and
    result messages are ignored, whatever they claim. Returns one ``tool_result`` block
    per tool call, in the shape the model would have received.
    """
    out = []
    for message in messages:
        if not isinstance(message, dict) or message.get("type") != "assistant":
            continue
        body = message.get("message")
        content = body.get("content") if isinstance(body, dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            result = dispatch_mcp(advisor, block.get("name"), block.get("input"))
            out.append(
                {
                    "type": "tool_result",
                    "tool_use_id": block.get("id"),
                    "is_error": not result["ok"],
                    "content": json.dumps(result),
                }
            )
    return out
