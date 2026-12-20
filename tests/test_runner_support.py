"""Shared fakes and builders for the transport tests. Contains no tests itself.

Everything here is synthetic. The fake client stands in for the Anthropic SDK so that
no test opens a network connection or spends money.
"""

from __future__ import annotations

from typing import Any

from anthropic.types import Message

from polaris_runner import EngagementSpec

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "decision": {"type": "string", "enum": ["approve", "deny", "escalate"]},
        "quote": {"type": "string"},
    },
    "required": ["decision", "quote"],
    "additionalProperties": False,
}

PATHWAYS = frozenset({"LUMBAR_MRI", "KNEE_ARTHROPLASTY", "CT_ANGIOGRAPHY"})

SYSTEM_PROMPT = "You review synthetic prior-authorization notes. Answer with the JSON schema."


def make_spec(**overrides: Any) -> EngagementSpec:
    fields: dict[str, Any] = {
        "system_prompt": SYSTEM_PROMPT,
        "output_schema": SCHEMA,
        "pathways": PATHWAYS,
        "data_class": "synthetic",
        "canaries": ("ZEBRA-CANARY-7731",),
    }
    fields.update(overrides)
    return EngagementSpec(**fields)


def make_case(**overrides: Any) -> dict[str, Any]:
    case: dict[str, Any] = {
        "case_id": "dev-0001",
        "pathway": "LUMBAR_MRI",
        "note": "Patient <PERSON> reports six weeks of low back pain after conservative therapy.",
    }
    case.update(overrides)
    return case


GOOD_JSON = '{"decision": "approve", "quote": "six weeks of low back pain"}'


def make_usage(**overrides: Any) -> dict[str, Any]:
    usage: dict[str, Any] = {
        "input_tokens": 1000,
        "output_tokens": 200,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "service_tier": "standard",
    }
    usage.update(overrides)
    return usage


def make_message(
    *,
    text: str | None = GOOD_JSON,
    stop_reason: str | None = "end_turn",
    thinking: str | None = None,
    usage: dict[str, Any] | None = None,
    model: str = "claude-haiku-5-5",
    content: list[dict[str, Any]] | None = None,
) -> Message:
    """Build a real SDK Message so the code under test sees genuine block types."""
    if content is None:
        content = []
        if thinking is not None:
            content.append({"type": "thinking", "thinking": thinking, "signature": "sig"})
        if text is not None:
            content.append({"type": "text", "text": text})
    return Message.model_validate(
        {
            "id": "msg_test_0001",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": make_usage() if usage is None else usage,
        }
    )


class _Scripted:
    """Returns queued results in order; an Exception (or BaseException) is raised."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.results: list[Any] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if not self.results:
            msg = "fake client called more often than scripted"
            raise AssertionError(msg)
        result = self.results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result


class FakeBatches:
    def __init__(self) -> None:
        self.create = _Scripted()
        self.retrieve_calls: list[str] = []
        self.results_calls: list[str] = []
        self.retrieve_results: list[Any] = []
        self.results_results: list[Any] = []

    def retrieve(self, message_batch_id: str, **_: Any) -> Any:
        self.retrieve_calls.append(message_batch_id)
        result = self.retrieve_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    def results(self, message_batch_id: str, **_: Any) -> Any:
        self.results_calls.append(message_batch_id)
        result = self.results_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return iter(result)


class FakeMessages:
    def __init__(self) -> None:
        self.create = _Scripted()
        self.count_tokens = _Scripted()
        self.batches = FakeBatches()


class FakeClient:
    """Minimal stand-in for anthropic.Anthropic with auto-retries disabled."""

    def __init__(self, *, max_retries: int = 0) -> None:
        self.max_retries = max_retries
        self.messages = FakeMessages()

    @property
    def network_calls(self) -> int:
        return (
            len(self.messages.create.calls)
            + len(self.messages.count_tokens.calls)
            + len(self.messages.batches.create.calls)
            + len(self.messages.batches.retrieve_calls)
            + len(self.messages.batches.results_calls)
        )
