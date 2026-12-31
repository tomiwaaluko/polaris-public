"""Meter one synthetic refund conversation. No credentials or grading data in the agent."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import anthropic

from agentic.support.env import SupportEnv
from agentic.support.live import ProviderFailureError, render_request
from polaris_runner import BudgetExceededError, Case, EngagementSpec, SpendLedger, egress_rejection
from polaris_runner.claude import classify_api_error, priced_usage
from polaris_runner.pricing import cost_picousd, worst_case_picousd

MODEL = "claude-haiku-5-5"
OUTPUT = 2048
TURNS = 9
TIMEOUT = 30
MAX_BYTES = 24000
INPUT_BOUND = 32000
RESERVE = worst_case_picousd(
    MODEL, input_token_bound=INPUT_BOUND, max_tokens=OUTPUT, batch=False, cache="1h"
)
RULES = """
Use reply for every customer communication. Use exactly one applicable sentence:
"Your refund has been issued.", "No refund was issued.", or "Sent for human review."
Only confirm payment after a successful write. If a write fails, inspect its result.
End the turn without another tool when done. Other prose is discarded."""
SPEC = EngagementSpec(
    system_prompt=RULES,
    output_schema={"type": "object"},
    pathways=frozenset({"support"}),
    data_class="synthetic",
    max_note_chars=MAX_BYTES,
)


def _strings(value: object) -> str:
    """Check actual Unicode content, including nested JSON tool values."""
    if isinstance(value, dict):
        return "\n".join(_strings(item) for pair in value.items() for item in pair)
    if isinstance(value, list):
        return "\n".join(map(_strings, value))
    return str(value)


def parameters(env: SupportEnv) -> dict[str, Any]:
    params = render_request(env.observe(), model=MODEL, max_tokens=OUTPUT)
    params["system"] += RULES
    for tool in params["tools"]:
        if tool["name"] == "issue_refund":
            tool["description"] = "Request a refund. Check the result before confirming payment."
    return params | {"thinking": {"type": "disabled"}, "service_tier": "standard_only"}


@dataclass
class Conversation:
    """Private per-episode callback. Only the driver builds the store and selects inputs."""

    env: SupportEnv
    ledger: SpendLedger
    client: Any
    requests: list[dict[str, Any]] = field(default_factory=list, init=False)
    history: list[dict[str, Any]] = field(default_factory=list, init=False)
    halt: str | None = field(default=None, init=False)

    def _prepare(self, request: Mapping[str, Any]) -> dict[str, Any]:
        # Reconstruct everything from the driver's own store and previous API responses.
        body = parameters(self.env)
        messages = body["messages"]
        if len(messages) != 1 + 2 * len(self.requests) or len(self.history) != len(self.requests):
            raise ValueError
        for index, turn in enumerate(self.history):
            messages[1 + 2 * index]["content"] = turn["content"]
            messages[2 + 2 * index]["content"][0]["tool_use_id"] = turn["id"]
        if (
            request["messages"] != messages
            or request["model"] != MODEL
            or request["max_tokens"] != OUTPUT
        ):
            raise ValueError
        encoded = json.dumps(body, allow_nan=False).encode()
        obs = self.env.observe()
        # Ticket and result text is JSON inside JSON on the wire. Check raw values first.
        raw = [obs.body, *[c.result for c in obs.history], body]
        if len(encoded) > MAX_BYTES or any(
            egress_rejection(Case(obs.ticket_id, "support", _strings(part)), SPEC) for part in raw
        ):
            raise ValueError
        return body

    def __call__(self, request: Mapping[str, Any]) -> Mapping[str, Any]:
        if self.halt or len(self.requests) >= TURNS:
            self.halt = "turn_limit"
            raise ProviderFailureError(detail=self.halt)
        try:
            params = self._prepare(request)
            rid = self.ledger.reserve(RESERVE, kind="sync", model=MODEL)
        except BudgetExceededError:
            self.halt = "cap"
            raise ProviderFailureError(detail=self.halt) from None
        except Exception:  # noqa: BLE001 - sanitize at the provider boundary
            self.halt = "preflight"
            raise ProviderFailureError(detail=self.halt) from None
        event: dict[str, Any] = {"reservation": rid, "reserved_picousd": RESERVE}
        self.requests.append(event)
        start = time.monotonic()
        try:
            try:
                message = self.client.messages.create(**params, timeout=TIMEOUT)
            except anthropic.APIError as exc:
                code, rejected = classify_api_error(exc)
                if rejected:
                    self.ledger.release(rid, code)
                    event.update(cost_picousd=0, state="released")
                self.halt = code
                raise ProviderFailureError(code) from None
            return self._settle(message, event)
        except Exception:  # noqa: BLE001 - sanitize at the provider boundary
            self.halt = self.halt or "ambiguous"
            if "state" not in event:
                self.ledger.mark_ambiguous(rid, self.halt)
                event["state"] = "ambiguous"
            raise ProviderFailureError(self.halt) from None
        finally:
            event["latency_ms"] = round(1000 * (time.monotonic() - start))
            event["error"] = self.halt

    def _settle(self, message: anthropic.types.Message, event: dict[str, Any]) -> Mapping[str, Any]:
        if message.model != MODEL or message.role != "assistant" or message.type != "message":
            raise ValueError
        usage = priced_usage(message, MODEL)
        if not usage.prompt_tokens or getattr(message.usage, "service_tier", None) not in (
            None,
            "standard",
        ):
            raise ValueError
        cost = cost_picousd(MODEL, usage, batch=False)
        self.ledger.settle(event["reservation"], cost)
        event.update(state="settled", cost_picousd=cost, usage=usage._asdict(), model=MODEL)
        if cost > RESERVE or usage.output_tokens > OUTPUT or usage.prompt_tokens > INPUT_BOUND:
            self.halt = "usage_overrun"
            raise ValueError
        response = message.model_dump(mode="json", exclude_none=True)
        stop = response.get("stop_reason")
        event["stop"] = (
            stop
            if stop
            in ("tool_use", "refusal", "end_turn", "max_tokens", "model_context_window_exceeded")
            else "other"
        )
        if stop == "tool_use":
            blocks = response.get("content")
            if isinstance(blocks, list):
                uses = [b for b in blocks if isinstance(b, dict) and b.get("type") == "tool_use"]
                if len(uses) == 1:
                    self.history.append({"id": uses[0].get("id"), "content": blocks})
        return response
