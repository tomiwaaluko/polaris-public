"""Claude synchronous backend against a mocked SDK. No network, no spend."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types import MessageTokensCount
from test_runner_support import (
    GOOD_JSON,
    SCHEMA,
    SYSTEM_PROMPT,
    FakeClient,
    make_case,
    make_message,
    make_spec,
    make_usage,
)

from polaris_runner import PayloadError, render_user_message, validate_case
from polaris_runner.claude import (
    FRAMING_OVERHEAD_TOKENS,
    ClaudeBackend,
    ClaudeConfig,
    EgressRejectedError,
    build_request,
    make_client,
)
from polaris_runner.ledger import BudgetExceededError, SpendLedger
from polaris_runner.pricing import PICO_PER_USD, worst_case_picousd

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


def status_error(status: int) -> anthropic.APIStatusError:
    response = httpx2.Response(status, request=REQUEST)
    cls = {
        400: anthropic.BadRequestError,
        401: anthropic.AuthenticationError,
        403: anthropic.PermissionDeniedError,
        404: anthropic.NotFoundError,
        413: anthropic.RequestTooLargeError,
        429: anthropic.RateLimitError,
        500: anthropic.InternalServerError,
    }.get(status, anthropic.APIStatusError)
    return cls(f"status {status}", response=response, body=None)


class Rig:
    """A backend wired to a fake client and a real ledger in a temp directory."""

    def __init__(self, tmp_path: Path, config: ClaudeConfig | None = None, **spec_kw: Any):
        self.client = FakeClient()
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.ledger = SpendLedger(tmp_path / "spend.sqlite3")
        self.spec = make_spec(**spec_kw)
        self.config = config or ClaudeConfig()
        ticks = iter(range(1000))
        self.backend = ClaudeBackend(
            self.client,
            self.spec,
            self.ledger,
            self.config,
            clock=lambda: 100.0 + 1.5 * next(ticks),
        )

    def run(self, result: Any, **case_kw: Any):
        self.client.messages.create.results.append(result)
        return self.backend.run_case(make_case(**case_kw))

    @property
    def sent(self) -> dict[str, Any]:
        return self.client.messages.create.calls[-1]

    @property
    def only_reservation(self):
        (row,) = self.ledger.reservations()
        return row


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# --- happy path ----------------------------------------------------------------------------


def test_success_returns_a_normalized_envelope(rig: Rig):
    env = rig.run(make_message())
    assert list(env) == ["case_id", "response", "failure", "latency_s", "usage"]
    assert env["case_id"] == "dev-0001"
    assert env["response"] == {"decision": "approve", "quote": "six weeks of low back pain"}
    assert env["failure"] is None
    assert env["latency_s"] == 1.5
    assert rig.client.network_calls == 1


def test_success_settles_the_ledger_with_the_usage_based_cost(rig: Rig):
    env = rig.run(make_message(usage=make_usage(input_tokens=1000, output_tokens=200)))
    expected = 1000 * 100_000 + 200 * 500_000  # Haiku 5.5 standard rates, pico-USD
    row = rig.only_reservation
    assert (row.state, row.actual_picousd, row.kind) == ("settled", expected, "sync")
    assert rig.ledger.spent_picousd() == expected
    usage = env["usage"]
    assert usage["cost_picousd"] == expected
    assert usage["cost_usd"] == pytest.approx(expected / PICO_PER_USD)
    assert usage["pricing"] == "standard"
    assert usage["price_snapshot"] == "2026-12-19"
    assert usage["reservation_id"] == row.reservation_id
    assert usage["reserved_picousd"] == row.reserved_picousd
    assert usage["reserve_overrun_picousd"] == 0
    assert (usage["input_tokens"], usage["output_tokens"]) == (1000, 200)
    assert (usage["model"], usage["stop_reason"]) == ("claude-haiku-5-5", "end_turn")
    assert usage["message_id"] == "msg_test_0001"


def test_usage_reports_cache_and_tier_fields(rig: Rig):
    usage = make_usage(
        input_tokens=10,
        output_tokens=5,
        cache_creation_input_tokens=300,
        cache_read_input_tokens=700,
        cache_creation={"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 0},
        inference_geo="global",
    )
    got = rig.run(make_message(usage=usage))["usage"]
    assert got["cache_creation_input_tokens"] == 300
    assert got["cache_creation_5m_input_tokens"] == 300
    assert got["cache_creation_1h_input_tokens"] == 0
    assert got["cache_read_input_tokens"] == 700
    assert (got["service_tier"], got["inference_geo"]) == ("standard", "global")
    assert got["cost_picousd"] == 10 * 100_000 + 5 * 500_000 + 300 * 125_000 + 700 * 10_000


def test_envelope_is_json_serializable(rig: Rig):
    json.dumps(rig.run(make_message(thinking="hm")))


# --- request shape -------------------------------------------------------------------------


def test_request_carries_prompt_payload_and_structured_output_schema(rig: Rig):
    rig.run(make_message())
    sent = rig.sent
    assert sent["model"] == "claude-haiku-5-5"
    assert sent["max_tokens"] == rig.config.max_tokens
    assert sent["system"] == SYSTEM_PROMPT
    assert sent["messages"] == [
        {"role": "user", "content": render_user_message(validate_case(make_case()))}
    ]
    assert sent["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert sent["timeout"] == rig.config.timeout_s
    assert set(sent) == {"model", "max_tokens", "system", "messages", "output_config", "timeout"}


def test_request_never_sends_parameters_rejected_by_api_2026_10_21(rig: Rig):
    rig.run(make_message())
    assert not {"temperature", "top_p", "top_k", "fallbacks", "stream"} & set(rig.sent)


def test_request_matches_build_request(rig: Rig):
    rig.run(make_message())
    built = build_request(rig.spec, rig.config, validate_case(make_case()))
    assert {k: v for k, v in rig.sent.items() if k != "timeout"} == built


@pytest.mark.parametrize("effort", ["low", "medium", "high", "xhigh", "max"])
def test_explicit_effort_is_sent_in_output_config(tmp_path: Path, effort: str):
    rig = Rig(tmp_path, ClaudeConfig(effort=effort))
    rig.run(make_message())
    assert rig.sent["output_config"] == {
        "format": {"type": "json_schema", "schema": SCHEMA},
        "effort": effort,
    }


def test_adaptive_thinking_is_sent_when_requested(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(thinking="adaptive", effort="low"))
    rig.run(make_message())
    assert rig.sent["thinking"] == {"type": "adaptive"}
    assert rig.sent["output_config"]["effort"] == "low"


@pytest.mark.parametrize(
    "bad",
    [
        {"effort": "minimal"},
        {"effort": ""},
        {"thinking": "disabled"},
        {"thinking": "enabled"},
        {"thinking": {"type": "adaptive"}},
        {"cache": "forever"},
        {"model": "claude-haiku-4-5"},
        {"model": "claude-opus-5-5-20260401"},
        {"max_tokens": 0},
        {"max_tokens": 2.5},
        {"timeout_s": 0},
        {"input_token_bound": 0},
        {"input_token_bound": 1.5},
    ],
)
def test_config_rejects_unsupported_settings(bad: dict[str, Any]):
    with pytest.raises(ValueError, match=next(iter(bad))):
        ClaudeConfig(**bad)


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"])
def test_config_accepts_the_three_priced_models(model: str):
    assert ClaudeConfig(model=model).model == model


def test_default_model_is_haiku():
    assert ClaudeConfig().model == "claude-haiku-5-5"


@pytest.mark.parametrize(
    ("cache", "control"),
    [("5m", {"type": "ephemeral"}), ("1h", {"type": "ephemeral", "ttl": "1h"})],
)
def test_cache_setting_marks_the_shared_system_prompt(tmp_path: Path, cache: str, control: dict):
    rig = Rig(tmp_path, ClaudeConfig(cache=cache))
    rig.run(make_message())
    assert rig.sent["system"] == [{"type": "text", "text": SYSTEM_PROMPT, "cache_control": control}]
    assert "cache_control" not in rig.sent


# --- thinking and text blocks ----------------------------------------------------------------


def test_thinking_blocks_are_never_parsed_as_the_answer(rig: Rig):
    decoy = '{"decision": "deny", "quote": "from the thinking block"}'
    env = rig.run(make_message(thinking=decoy, text=GOOD_JSON))
    assert env["response"]["decision"] == "approve"
    assert env["usage"]["content_blocks"] == {"thinking": 1, "text": 1}


def test_thinking_only_response_is_a_failed_output(rig: Rig):
    env = rig.run(make_message(thinking=GOOD_JSON, text=None))
    assert (env["response"], env["failure"]) == (None, "model:no_text_output")
    assert env["usage"]["content_blocks"] == {"thinking": 1}


def test_redacted_thinking_is_ignored(rig: Rig):
    content = [
        {"type": "redacted_thinking", "data": "opaque"},
        {"type": "text", "text": GOOD_JSON},
    ]
    env = rig.run(make_message(content=content))
    assert env["failure"] is None
    assert env["usage"]["content_blocks"] == {"redacted_thinking": 1, "text": 1}


def test_thinking_tokens_are_reported_when_the_api_breaks_them_out(rig: Rig):
    usage = make_usage(output_tokens=900, output_tokens_details={"thinking_tokens": 640})
    env = rig.run(make_message(thinking="", usage=usage))
    assert env["usage"]["thinking_tokens"] == 640
    assert env["usage"]["output_tokens"] == 900


def test_thinking_tokens_are_none_when_not_broken_out(rig: Rig):
    assert rig.run(make_message())["usage"]["thinking_tokens"] is None


def test_split_text_blocks_are_joined_in_order(rig: Rig):
    content = [
        {"type": "text", "text": '{"decision": "approve", '},
        {"type": "thinking", "thinking": "interleaved", "signature": "s"},
        {"type": "text", "text": '"quote": "q"}'},
    ]
    env = rig.run(make_message(content=content))
    assert env["response"] == {"decision": "approve", "quote": "q"}


# --- model failures: scored, billed, never retried ------------------------------------------------


@pytest.mark.parametrize(
    ("message_kw", "failure"),
    [
        ({"text": "not json at all"}, "model:invalid_json"),
        ({"text": '{"decision": "approve"'}, "model:invalid_json"),
        ({"text": ""}, "model:invalid_json"),
        ({"text": '{"decision": "approve"}'}, "model:schema_violation"),
        ({"text": '{"decision": "maybe", "quote": "q"}'}, "model:schema_violation"),
        ({"text": '{"decision": "approve", "quote": "q", "x": 1}'}, "model:schema_violation"),
        ({"text": '["approve"]'}, "model:schema_violation"),
        ({"text": '"approve"'}, "model:schema_violation"),
        ({"text": "null"}, "model:schema_violation"),
        ({"stop_reason": "refusal", "text": "I can't help with that."}, "model:refusal"),
        ({"stop_reason": "refusal", "text": GOOD_JSON}, "model:refusal"),
        ({"stop_reason": "refusal", "text": None}, "model:refusal"),
        ({"stop_reason": "max_tokens", "text": '{"decision": "appr'}, "model:truncated"),
        ({"stop_reason": "max_tokens", "text": GOOD_JSON}, "model:truncated"),
        ({"stop_reason": "max_tokens", "text": None, "thinking": "long"}, "model:truncated"),
        (
            {"stop_reason": "model_context_window_exceeded", "text": None},
            "model:context_window_exceeded",
        ),
        ({"stop_reason": "pause_turn"}, "model:unexpected_stop_reason:pause_turn"),
        ({"stop_reason": "tool_use"}, "model:unexpected_stop_reason:tool_use"),
        ({"stop_reason": None}, "model:unexpected_stop_reason:none"),
        ({"text": None}, "model:no_text_output"),
    ],
)
def test_model_failures_are_classified_and_still_billed(rig: Rig, message_kw: dict, failure: str):
    env = rig.run(make_message(**message_kw))
    assert env["response"] is None
    assert env["failure"] == failure
    assert env["latency_s"] == 1.5
    row = rig.only_reservation
    assert row.state == "settled"
    assert row.actual_picousd == env["usage"]["cost_picousd"] == 1000 * 100_000 + 200 * 500_000
    assert rig.client.network_calls == 1  # never retried


def test_stop_sequence_is_treated_like_a_normal_end(rig: Rig):
    assert rig.run(make_message(stop_reason="stop_sequence"))["failure"] is None


# --- infrastructure outcomes and what happens to the reserve --------------------------------------


@pytest.mark.parametrize(
    ("error", "failure"),
    [
        (anthropic.APITimeoutError(request=REQUEST), "infra:timeout"),
        (anthropic.APIConnectionError(request=REQUEST), "infra:connection_error"),
        (status_error(500), "infra:api_error:500"),
        (status_error(529), "infra:api_error:529"),
        (status_error(504), "infra:api_error:504"),
        (status_error(408), "infra:api_error:408"),
        (status_error(409), "infra:api_error:409"),
        (
            anthropic.APIResponseValidationError(
                response=httpx2.Response(200, request=REQUEST), body=None
            ),
            "infra:unknown_response",
        ),
    ],
)
def test_ambiguous_outcomes_keep_the_reserve(rig: Rig, error: Exception, failure: str):
    env = rig.run(error)
    assert (env["response"], env["failure"], env["latency_s"]) == (None, failure, None)
    row = rig.only_reservation
    assert row.state == "ambiguous"
    assert rig.ledger.committed_picousd() == row.reserved_picousd > 0
    assert rig.ledger.spent_picousd() == 0
    assert env["usage"] == {"reservation_id": row.reservation_id, "reservation_state": "ambiguous"}
    assert rig.client.network_calls == 1  # the transport never retries


@pytest.mark.parametrize(
    ("status", "failure"),
    [
        (400, "harness:request_rejected:400"),
        (401, "harness:request_rejected:401"),
        (403, "harness:request_rejected:403"),
        (404, "harness:request_rejected:404"),
        (413, "harness:request_rejected:413"),
        (429, "infra:rate_limited"),
    ],
)
def test_definite_api_rejections_release_the_reserve(rig: Rig, status: int, failure: str):
    env = rig.run(status_error(status))
    assert (env["response"], env["failure"], env["latency_s"]) == (None, failure, None)
    row = rig.only_reservation
    assert row.state == "released"
    assert rig.ledger.committed_picousd() == 0
    assert env["usage"] == {"reservation_id": row.reservation_id, "reservation_state": "released"}


@pytest.mark.parametrize(
    "weird",
    [
        object(),
        None,
        "a string",
        {"content": []},
        make_message().model_copy(update={"usage": None}),
        make_message(usage=make_usage(service_tier="priority")),
        make_message(usage=make_usage(speed="fast")),
    ],
)
def test_unknown_response_keeps_the_reserve(rig: Rig, weird: Any):
    env = rig.run(weird)
    assert (env["response"], env["failure"]) == (None, "infra:unknown_response")
    assert rig.only_reservation.state == "ambiguous"
    assert rig.ledger.committed_picousd() == rig.only_reservation.reserved_picousd


def test_interrupt_during_the_request_leaves_the_reserve_held(rig: Rig):
    with pytest.raises(KeyboardInterrupt):
        rig.run(KeyboardInterrupt())
    row = rig.only_reservation
    assert row.state == "reserved"
    assert rig.ledger.committed_picousd() == row.reserved_picousd


def test_unexpected_exception_is_reraised_with_the_reserve_held(rig: Rig):
    with pytest.raises(RuntimeError, match="boom"):
        rig.run(RuntimeError("boom"))
    assert rig.only_reservation.state == "ambiguous"
    assert rig.ledger.committed_picousd() > 0


def test_sync_reservation_records_which_case_it_was_for(rig: Rig):
    rig.run(anthropic.APITimeoutError(request=REQUEST), case_id="dev-0042")
    assert rig.ledger.requests(rig.only_reservation.reservation_id) == [("sync", "dev-0042")]


# --- budget gate ----------------------------------------------------------------------------------


def test_reservation_is_made_before_the_request_is_sent(rig: Rig):
    seen: list[tuple[str, int]] = []

    def create(**_: Any):
        row = rig.only_reservation
        seen.append((row.state, row.reserved_picousd))
        return make_message()

    rig.client.messages.create = create
    rig.backend.run_case(make_case())
    assert seen == [("reserved", rig.only_reservation.reserved_picousd)]
    assert seen[0][1] > 0


def test_reservation_is_the_worst_case_for_a_byte_bounded_prompt(rig: Rig):
    rig.run(make_message())
    user = render_user_message(validate_case(make_case()))
    byte_bound = (
        len(SYSTEM_PROMPT.encode())
        + len(user.encode())
        + len(json.dumps(SCHEMA).encode())
        + FRAMING_OVERHEAD_TOKENS
    )
    assert rig.only_reservation.reserved_picousd == worst_case_picousd(
        "claude-haiku-5-5",
        input_token_bound=byte_bound,
        max_tokens=rig.config.max_tokens,
        batch=False,
        cache="off",
    )


def test_byte_bound_counts_utf8_bytes_not_characters(tmp_path: Path):
    ascii_rig = Rig(tmp_path / "a", ClaudeConfig())
    wide_rig = Rig(tmp_path / "b", ClaudeConfig())
    ascii_rig.run(make_message(), note="aaaa aaaa aaaa")
    wide_rig.run(make_message(), note="éééé éééé éééé")
    assert wide_rig.only_reservation.reserved_picousd > ascii_rig.only_reservation.reserved_picousd


def test_caller_measured_token_bound_can_raise_the_byte_bound(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(model="claude-opus-5-5", input_token_bound=12_000, cache="1h"))
    rig.run(make_message(model="claude-opus-5-5"))
    assert rig.only_reservation.reserved_picousd == worst_case_picousd(
        "claude-opus-5-5", input_token_bound=12_000, max_tokens=2048, batch=False, cache="1h"
    )


def test_caller_bound_cannot_lower_the_reserved_charge(tmp_path: Path):
    default = Rig(tmp_path / "default", ClaudeConfig())
    lowered = Rig(tmp_path / "lowered", ClaudeConfig(input_token_bound=1))
    default.run(make_message())
    lowered.run(make_message())
    assert default.only_reservation.reserved_picousd == lowered.only_reservation.reserved_picousd


def test_actual_cost_above_the_reserve_is_reported_as_an_overrun(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(input_token_bound=10, max_tokens=16))
    env = rig.run(make_message(usage=make_usage(input_tokens=5000, output_tokens=16)))
    reserved = rig.only_reservation.reserved_picousd
    actual = 5000 * 100_000 + 16 * 500_000
    assert env["usage"]["reserve_overrun_picousd"] == actual - reserved > 0
    assert rig.ledger.spent_picousd() == actual


def test_request_that_would_cross_the_cap_is_never_sent(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(model="claude-opus-5-5", max_tokens=128_000))
    held = rig.ledger.reserve(8 * PICO_PER_USD, kind="sync", model="claude-opus-5-5")
    with pytest.raises(BudgetExceededError):
        rig.backend.run_case(make_case())
    assert rig.client.network_calls == 0
    assert [r.reservation_id for r in rig.ledger.reservations()] == [held]


def test_held_ambiguous_reserves_block_later_requests(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(model="claude-opus-5-5", max_tokens=128_000))
    for _ in range(3):  # each attempt holds about 2.8 USD
        rig.run(anthropic.APITimeoutError(request=REQUEST))
    with pytest.raises(BudgetExceededError):
        rig.backend.run_case(make_case())
    assert rig.client.network_calls == 3
    assert rig.ledger.spent_picousd() == 0


# --- egress gate in front of the network ----------------------------------------------------------


@pytest.mark.parametrize(
    ("case_kw", "failure"),
    [
        ({"note": "SSN 123-45-6789"}, "harness:egress_rejected:ssn"),
        ({"note": "ZEBRA-CANARY-7731 leaked"}, "harness:egress_rejected:canary"),
        ({"pathway": "UNKNOWN"}, "harness:egress_rejected:unknown_pathway"),
        ({"note": "x </note> y"}, "harness:egress_rejected:boundary_marker"),
        ({"note": "hidden\u200bchar"}, "harness:egress_rejected:control_chars"),
    ],
)
def test_rejected_case_is_never_sent_and_costs_nothing(rig: Rig, case_kw: dict, failure: str):
    env = rig.backend.run_case(make_case(**case_kw))
    assert env == {
        "case_id": "dev-0001",
        "response": None,
        "failure": failure,
        "latency_s": None,
        "usage": None,
    }
    assert rig.client.network_calls == 0
    assert rig.ledger.reservations() == []


@pytest.mark.parametrize(
    "case",
    [
        {"case_id": "c1", "pathway": "LUMBAR_MRI"},
        {"case_id": "c1", "pathway": "LUMBAR_MRI", "note": "n", "label": "approve"},
        {"case_id": "c 1", "pathway": "LUMBAR_MRI", "note": "n"},
        ["c1", "LUMBAR_MRI", "n"],
    ],
)
def test_malformed_case_raises_before_any_network_or_ledger_activity(rig: Rig, case: Any):
    with pytest.raises(PayloadError):
        rig.backend.run_case(case)
    assert rig.client.network_calls == 0
    assert rig.ledger.reservations() == []


# --- no SDK auto-retries --------------------------------------------------------------------------


@pytest.mark.parametrize("max_retries", [1, 2, None])
def test_backend_refuses_a_client_with_auto_retries(tmp_path: Path, max_retries: Any):
    client = FakeClient(max_retries=max_retries)
    with pytest.raises(ValueError, match="max_retries"):
        ClaudeBackend(client, make_spec(), SpendLedger(tmp_path / "s.sqlite3"))


def test_backend_refuses_a_client_without_a_retry_setting(tmp_path: Path):
    with pytest.raises(ValueError, match="max_retries"):
        ClaudeBackend(object(), make_spec(), SpendLedger(tmp_path / "s.sqlite3"))


def test_make_client_disables_retries_and_reads_the_key_from_the_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-a-secret")
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    client = make_client()
    assert isinstance(client, anthropic.Anthropic)
    assert client.max_retries == 0


# --- count_tokens: free endpoint, no ledger -------------------------------------------------------


def test_count_tokens_sends_the_same_prompt_and_touches_no_money(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(thinking="adaptive", effort="low", cache="5m"))
    rig.client.messages.count_tokens.results.append(MessageTokensCount(input_tokens=1234))
    assert rig.backend.count_tokens(make_case()) == 1234
    built = build_request(rig.spec, rig.config, validate_case(make_case()))
    (sent,) = rig.client.messages.count_tokens.calls
    assert sent == {
        k: built[k] for k in ("model", "system", "messages", "output_config", "thinking")
    }
    assert rig.ledger.reservations() == []
    assert rig.client.messages.create.calls == []


def test_count_tokens_refuses_a_case_the_gate_rejects(rig: Rig):
    with pytest.raises(EgressRejectedError) as excinfo:
        rig.backend.count_tokens(make_case(note="SSN 123-45-6789"))
    assert excinfo.value.code == "ssn"
    assert "123" not in str(excinfo.value)
    assert rig.client.network_calls == 0


@pytest.mark.parametrize("bad", [None, object(), MessageTokensCount.model_construct()])
def test_count_tokens_rejects_a_response_without_a_count(rig: Rig, bad: Any):
    rig.client.messages.count_tokens.results.append(bad)
    with pytest.raises(ValueError, match="input_tokens"):
        rig.backend.count_tokens(make_case())


# --- arm identity: the answer must come from the configured model ---------------------------------


@pytest.mark.parametrize("served", ["claude-haiku-5-5", "claude-haiku-5-5-20261001"])
def test_response_from_the_configured_model_or_its_dated_snapshot_is_accepted(
    rig: Rig, served: str
):
    env = rig.run(make_message(model=served))
    assert env["failure"] is None
    assert env["usage"]["model"] == served


@pytest.mark.parametrize(
    "served",
    ["claude-sonnet-5-5", "claude-opus-4-8", "claude-haiku-5-50", "claude-haiku-5", "", None],
)
def test_response_from_another_model_is_unknown_and_keeps_the_reserve(rig: Rig, served: Any):
    env = rig.run(make_message().model_copy(update={"model": served}))
    assert (env["response"], env["failure"]) == (None, "infra:unknown_response")
    assert rig.only_reservation.state == "ambiguous"
    assert rig.ledger.spent_picousd() == 0
