"""The real Anthropic SDK over a mock HTTP transport.

These tests exercise the pinned SDK itself (request serialization, default headers,
retry behavior, response parsing) without any network: every request is answered by an
in-process handler. They prove the pin sends API version 2026-10-21 and that one call
is one HTTP attempt.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic import DefaultHttpxClient
from test_runner_support import GOOD_JSON, SCHEMA, SYSTEM_PROMPT, make_case, make_spec

from polaris_runner import ClaudeBackend, ClaudeConfig, SpendLedger
from polaris_runner.claude import AmbiguousSubmissionError

API_VERSION = "2026-10-21"

MESSAGE_JSON: dict[str, Any] = {
    "id": "msg_wire_1",
    "type": "message",
    "role": "assistant",
    "model": "claude-haiku-5-5",
    "content": [
        {"type": "thinking", "thinking": "", "signature": "sig"},
        {"type": "text", "text": GOOD_JSON},
    ],
    "stop_reason": "end_turn",
    "stop_sequence": None,
    "usage": {
        "input_tokens": 400,
        "output_tokens": 60,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "service_tier": "standard",
        "output_tokens_details": {"thinking_tokens": 25},
    },
}


class Wire:
    def __init__(self, tmp_path: Path, handler, config: ClaudeConfig | None = None):
        self.requests: list[httpx2.Request] = []

        def record(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return handler(request)

        self.client = anthropic.Anthropic(
            api_key="test-key-not-a-secret",
            base_url="http://transport.test",
            max_retries=0,
            http_client=DefaultHttpxClient(transport=httpx2.MockTransport(record)),
        )
        self.ledger = SpendLedger(tmp_path / "spend.sqlite3")
        self.backend = ClaudeBackend(self.client, make_spec(), self.ledger, config)

    def body(self, index: int = 0) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def ok(_: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(200, json=MESSAGE_JSON)


def test_pinned_sdk_is_a_2_x_release():
    assert anthropic.__version__.split(".")[0] == "2"


def test_sync_call_goes_out_once_with_api_version_2026_10_21(tmp_path: Path):
    wire = Wire(tmp_path, ok, ClaudeConfig(effort="low", thinking="adaptive", cache="1h"))
    env = wire.backend.run_case(make_case())
    (request,) = wire.requests
    assert request.method == "POST"
    assert request.url.path == "/v1/messages"
    assert request.headers["anthropic-version"] == API_VERSION
    assert request.headers["x-stainless-retry-count"] == "0"
    body = wire.body()
    assert body["model"] == "claude-haiku-5-5"
    assert body["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA},
        "effort": "low",
    }
    assert body["thinking"] == {"type": "adaptive"}
    assert body["system"] == [
        {
            "type": "text",
            "text": SYSTEM_PROMPT,
            "cache_control": {"type": "ephemeral", "ttl": "1h"},
        }
    ]
    assert not {"temperature", "top_p", "top_k", "stream", "fallbacks", "timeout"} & set(body)
    assert env["response"] == {"decision": "approve", "quote": "six weeks of low back pain"}
    assert env["usage"]["content_blocks"] == {"thinking": 1, "text": 1}
    assert env["usage"]["thinking_tokens"] == 25
    assert env["usage"]["cost_picousd"] == 400 * 100_000 + 60 * 500_000
    assert wire.ledger.spent_picousd() == env["usage"]["cost_picousd"]


@pytest.mark.parametrize(
    ("status", "error_type", "failure", "state"),
    [
        (500, "api_error", "infra:api_error:500", "ambiguous"),
        (529, "overloaded_error", "infra:api_error:529", "ambiguous"),
        (429, "rate_limit_error", "infra:rate_limited", "released"),
        (400, "invalid_request_error", "harness:request_rejected:400", "released"),
    ],
)
def test_error_statuses_are_never_retried_by_the_sdk(
    tmp_path: Path, status: int, error_type: str, failure: str, state: str
):
    def handler(_: httpx2.Request) -> httpx2.Response:
        payload = {"type": "error", "error": {"type": error_type, "message": "nope"}}
        return httpx2.Response(status, json=payload, headers={"retry-after": "0"})

    wire = Wire(tmp_path, handler)
    env = wire.backend.run_case(make_case())
    assert env["failure"] == failure
    assert len(wire.requests) == 1
    (row,) = wire.ledger.reservations()
    assert row.state == state


def test_transport_timeout_is_one_attempt_and_keeps_the_reserve(tmp_path: Path):
    def handler(request: httpx2.Request) -> httpx2.Response:
        msg = "simulated read timeout"
        raise httpx2.ReadTimeout(msg, request=request)

    wire = Wire(tmp_path, handler)
    env = wire.backend.run_case(make_case())
    assert env["failure"] == "infra:timeout"
    assert len(wire.requests) == 1
    (row,) = wire.ledger.reservations()
    assert row.state == "ambiguous"
    assert wire.ledger.committed_picousd() == row.reserved_picousd


def test_dropped_connection_is_one_attempt_and_keeps_the_reserve(tmp_path: Path):
    def handler(request: httpx2.Request) -> httpx2.Response:
        msg = "simulated reset"
        raise httpx2.ConnectError(msg, request=request)

    wire = Wire(tmp_path, handler)
    env = wire.backend.run_case(make_case())
    assert env["failure"] == "infra:connection_error"
    assert len(wire.requests) == 1
    assert wire.ledger.reservations()[0].state == "ambiguous"


def test_unparseable_success_body_is_an_unknown_response(tmp_path: Path):
    wire = Wire(tmp_path, lambda _: httpx2.Response(200, text="<html>gateway page</html>"))
    env = wire.backend.run_case(make_case())
    assert env["failure"] == "infra:unknown_response"
    assert wire.ledger.reservations()[0].state == "ambiguous"


def test_count_tokens_uses_the_free_endpoint(tmp_path: Path):
    wire = Wire(tmp_path, lambda _: httpx2.Response(200, json={"input_tokens": 321}))
    assert wire.backend.count_tokens(make_case()) == 321
    (request,) = wire.requests
    assert request.url.path == "/v1/messages/count_tokens"
    assert request.headers["anthropic-version"] == API_VERSION
    assert "max_tokens" not in wire.body()
    assert wire.ledger.reservations() == []


def test_batch_submission_serializes_custom_ids_and_params(tmp_path: Path):
    def handler(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "id": "msgbatch_wire_1",
                "type": "message_batch",
                "processing_status": "in_progress",
                "request_counts": {
                    "processing": 2,
                    "succeeded": 0,
                    "errored": 0,
                    "canceled": 0,
                    "expired": 0,
                },
                "created_at": "2026-12-19T00:00:00Z",
                "expires_at": "2026-12-20T00:00:00Z",
                "ended_at": None,
                "archived_at": None,
                "cancel_initiated_at": None,
                "results_url": None,
            },
        )

    wire = Wire(tmp_path, handler, ClaudeConfig(effort="high"))
    submission = wire.backend.submit_batch(
        [make_case(case_id="dev-0001"), make_case(case_id="dev-0002")]
    )
    (request,) = wire.requests
    assert request.url.path == "/v1/messages/batches"
    assert request.headers["anthropic-version"] == API_VERSION
    sent = wire.body()["requests"]
    assert [r["custom_id"] for r in sent] == list(submission.custom_ids)
    assert all(r["params"]["output_config"]["effort"] == "high" for r in sent)
    assert all("temperature" not in r["params"] for r in sent)
    assert submission.batch_id == "msgbatch_wire_1"
    assert wire.ledger.get(submission.submission_id).state == "submitted"


def test_batch_submission_server_error_is_one_attempt_and_ambiguous(tmp_path: Path):
    def handler(_: httpx2.Request) -> httpx2.Response:
        payload = {"type": "error", "error": {"type": "api_error", "message": "nope"}}
        return httpx2.Response(503, json=payload)

    wire = Wire(tmp_path, handler)
    with pytest.raises(AmbiguousSubmissionError):
        wire.backend.submit_batch([make_case()])
    assert len(wire.requests) == 1
    assert wire.ledger.reservations()[0].state == "ambiguous"
