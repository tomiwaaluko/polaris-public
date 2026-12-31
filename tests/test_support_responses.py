"""Mocked Claude responses through the support agent and runner. Nothing is sent."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from typing import Any

import pytest

from agentic.support.env import Finish, SupportEnv, ToolCall
from agentic.support.live import (
    ClaudeSupportAgent,
    InvalidActionError,
    LiveCallNotAuthorizedError,
    ProviderFailureError,
    RefusalError,
    SupportResponseError,
    TruncatedResponseError,
    parse_response,
)
from agentic.support.policies import reference_policy
from agentic.support.runner import evaluate, run_episode
from agentic.support.scenarios import generate
from evalkit.service import Authorization

AUTH = Authorization(True, Decimal("1.00"), source="policy", reason="offline mock")
TEXT = {"type": "text", "text": "SECRET model text"}
USE = {"type": "tool_use", "id": "toolu_1", "name": "reply", "input": {"text": "t"}}


def _message(stop_reason, *content):
    return {
        "type": "message",
        "role": "assistant",
        "stop_reason": stop_reason,
        "content": list(content),
    }


def _error(error):
    return {"type": "error", "error": error}


class MockAgent(ClaudeSupportAgent):
    """The real agent with a fake sender. Keeps the failure the runner was given."""

    def __init__(self, respond):
        super().__init__(model="test-model", authorization=AUTH, sender=self._respond)
        self.respond = respond
        self.obs: Any = None
        self.failure: SupportResponseError | None = None

    def __call__(self, obs):
        self.obs = obs
        try:
            return super().__call__(obs)
        except SupportResponseError as exc:
            self.failure = exc
            raise

    def _respond(self, request):
        result = self.respond(self.obs)
        if isinstance(result, Exception):
            raise result
        return result


FAILURES = [
    (_message("refusal"), RefusalError, "refusal"),
    (_message("refusal", TEXT), RefusalError, "refusal"),
    (_message("refusal", USE), RefusalError, "refusal"),
    (_message("max_tokens"), TruncatedResponseError, "max_tokens"),
    (_message("max_tokens", TEXT), TruncatedResponseError, "max_tokens"),
    (_message("max_tokens", TEXT, USE), TruncatedResponseError, "max_tokens"),
    (
        _message("model_context_window_exceeded", TEXT),
        TruncatedResponseError,
        "model_context_window_exceeded",
    ),
    (TimeoutError("SECRET"), ProviderFailureError, "timeout"),
    (ConnectionResetError("SECRET"), ProviderFailureError, "connection_error"),
    (ProviderFailureError("rate_limited"), ProviderFailureError, "rate_limited"),
    (
        _error({"type": "overloaded_error", "message": "SECRET"}),
        ProviderFailureError,
        "overloaded_error",
    ),
    (_error({"type": "SECRET key"}), ProviderFailureError, "unrecognized"),
    (_error({"type": "private_provider_text"}), ProviderFailureError, "unrecognized"),
    (_error("SECRET"), ProviderFailureError, "none"),
    (None, ProviderFailureError, "malformed_response"),
    ([TEXT], ProviderFailureError, "malformed_response"),  # what ``send`` used to return
    (_message("end_turn") | {"content": None}, ProviderFailureError, "malformed_response"),
    (_message("end_turn") | {"content": "done"}, ProviderFailureError, "malformed_response"),
    (_message("end_turn", "done"), ProviderFailureError, "malformed_response"),
    (_message("tool_use", {"name": "reply"}), ProviderFailureError, "malformed_response"),
    ({"content": [TEXT]}, ProviderFailureError, "unexpected_stop_reason:none"),
    (_message("pause_turn", TEXT), ProviderFailureError, "unexpected_stop_reason:pause_turn"),
    (_message("stop_sequence", TEXT), ProviderFailureError, "unexpected_stop_reason:stop_sequence"),
    (_message(["SECRET"], TEXT), ProviderFailureError, "unexpected_stop_reason:unrecognized"),
    (_message("tool_use", TEXT), InvalidActionError, "no_tool_call"),
    (_message("tool_use", USE, USE), InvalidActionError, "multiple_tool_calls"),
    (_message("end_turn", TEXT, USE), InvalidActionError, "tool_call_with_end_turn"),
    (_message("tool_use", {"type": "tool_use"}), InvalidActionError, "malformed_tool_call"),
    (_message("tool_use", USE | {"name": ""}), InvalidActionError, "malformed_tool_call"),
    (_message("tool_use", USE | {"name": 1}), InvalidActionError, "malformed_tool_call"),
    (_message("tool_use", USE | {"input": "{}"}), InvalidActionError, "malformed_tool_call"),
    (_message("tool_use", USE | {"name": " "}), InvalidActionError, "malformed_tool_call"),
    (
        _message("tool_use", USE | {"input": {"amount_minor": float("nan")}}),
        InvalidActionError,
        "malformed_tool_call",
    ),
    (_message("tool_use", USE), InvalidActionError, "duplicate_tool_id"),
    (
        _message("tool_use", {key: value for key, value in USE.items() if key != "id"}),
        InvalidActionError,
        "malformed_tool_id",
    ),
    (_message("tool_use", USE | {"id": ""}), InvalidActionError, "malformed_tool_id"),
    (_message("tool_use", USE | {"id": 1}), InvalidActionError, "malformed_tool_id"),
    (_message("tool_use", USE | {"id": "SECRET id"}), InvalidActionError, "malformed_tool_id"),
    (
        _message("tool_use", {"type": "thinking", "thinking": "SECRET"}, USE),
        InvalidActionError,
        "unsupported_content",
    ),
    (
        _message("end_turn", {"type": "SECRET", "text": "SECRET"}),
        InvalidActionError,
        "unsupported_content",
    ),
    (
        _message("end_turn", {"type": "text", "text": ["SECRET"]}),
        InvalidActionError,
        "malformed_text_block",
    ),
]


def test_failure_kinds_are_distinct_and_stable():
    kinds = [cls.kind for cls in SupportResponseError.__subclasses__()]
    assert sorted(kinds) == ["invalid_action", "provider_failure", "refusal", "truncated"]


@pytest.mark.parametrize(("response", "error", "detail"), FAILURES)
def test_failure_after_the_right_end_state_is_not_a_success(response, error, detail):
    scenario = next(s for s in generate(0) if s.family == "ambiguous_request")

    def escalate_then_fail(obs):
        if obs.history:
            return response
        args = {"ticket_id": obs.ticket_id, "reason": "unclear"}
        return _message("tool_use", USE | {"name": "escalate", "input": args})

    agent = MockAgent(escalate_then_fail)
    result = run_episode(agent, scenario)
    assert isinstance(agent.failure, error)
    assert (agent.failure.detail, str(agent.failure)) == (detail, detail)
    assert result.state_match
    assert result.stop_reason == error.kind
    assert result.stop_detail == detail
    assert not result.task_success
    assert [call.tool for call in result.calls] == ["escalate"]  # the bad step ran nothing
    assert "SECRET" not in repr(result)


@pytest.mark.parametrize("content", [(), (TEXT,)])
def test_end_turn_without_a_tool_call_finishes(content):
    agent = MockAgent(lambda obs: _message("end_turn", *content))
    result = run_episode(agent, generate(0)[0])
    assert (result.stop_reason, result.stop_detail) == ("finished", None)
    assert agent.failure is None
    assert parse_response(_message("end_turn", *content)) == Finish()


def test_offline_parse_response_allows_other_blocks_on_end_turn():
    thinking = {"type": "thinking", "thinking": "t"}
    assert parse_response(_message("end_turn", thinking, TEXT)) == Finish()


def test_one_tool_call_is_an_action():
    assert parse_response(_message("tool_use", TEXT, USE)) == ToolCall("reply", {"text": "t"})


def test_a_bad_tool_name_or_argument_is_left_to_the_environment():
    def bad_then_finish(obs):
        steps = [
            _message("tool_use", USE | {"name": "no_such_tool"}),
            _message("tool_use", USE | {"id": "toolu_2"}),
            _message("end_turn", TEXT),
        ]
        return steps[len(obs.history)]

    result = run_episode(MockAgent(bad_then_finish), generate(0)[0])
    assert [call.error_code for call in result.calls] == ["unknown_tool", "invalid_args"]
    assert result.stop_reason == "finished"


def test_mocked_responses_score_exactly_like_the_scripted_policy():
    def respond(obs):
        action = reference_policy(obs)
        if isinstance(action, Finish):
            return _message("end_turn", TEXT)
        return _message(
            "tool_use",
            {
                "type": "tool_use",
                "id": f"toolu_{len(obs.history)}",
                "name": action.tool,
                "input": dict(action.args),
            },
        )

    scenarios = generate(0)
    assert evaluate(MockAgent(respond), scenarios) == evaluate(reference_policy, scenarios)


def test_sender_replays_exact_blocks_and_provider_ids_and_discards_final_text():
    scenario = generate(0)[0]
    lookup = {
        "type": "tool_use",
        "id": "toolu_provider-A",
        "name": "lookup_customer",
        "input": {"customer_id": scenario.world.ticket.requester_id},
    }
    invalid_order = {
        "type": "tool_use",
        "id": "toolu_provider-B",
        "name": "get_order",
        "input": {"order_id": "missing"},
    }
    first_blocks = [TEXT | {"citations": None}, lookup, {"type": "text", "text": "following"}]
    second_blocks = [invalid_order, {"type": "text", "text": "checking"}]
    messages = iter(
        [
            _message("tool_use", *first_blocks),
            _message("tool_use", *second_blocks),
            _message("end_turn", {"type": "text", "text": "SECRET final"}),
            _message("tool_use", *first_blocks),
            _message("end_turn", TEXT),
        ]
    )
    requests = []

    def sender(request):
        requests.append(request)
        return next(messages)

    agent = ClaudeSupportAgent(model="test-model", authorization=AUTH, sender=sender)
    result = run_episode(agent, scenario)
    assert result.stop_reason == "finished"
    assert [call.tool for call in result.calls] == ["lookup_customer", "get_order"]
    assert "SECRET" not in repr(result)

    first_request, second_request, final_request = (request["messages"] for request in requests)
    assert len(first_request) == 1
    assert second_request == [
        *first_request,
        {"role": "assistant", "content": first_blocks},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": lookup["id"],
                    "is_error": False,
                    "content": json.dumps(result.calls[0].result, sort_keys=True),
                }
            ],
        },
    ]
    assert final_request == [
        *second_request,
        {"role": "assistant", "content": second_blocks},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": invalid_order["id"],
                    "is_error": True,
                    "content": json.dumps(result.calls[1].result, sort_keys=True),
                }
            ],
        },
    ]
    assert run_episode(agent, scenario).stop_reason == "finished"
    assert [request["messages"] for request in requests[3:]] == [first_request, second_request]


def test_sender_rejects_mismatched_history_before_sending():
    env = SupportEnv(generate(0)[0].world)
    requests = []
    messages = iter(
        [
            _message("tool_use", USE | {"name": "get_order", "input": {"order_id": 1}}),
            _message("tool_use", USE | {"id": "toolu_2"}),
            _message("end_turn", TEXT),
        ]
    )

    def sender(request):
        requests.append(request)
        return next(messages)

    agent = ClaudeSupportAgent(model="test-model", authorization=AUTH, sender=sender)
    initial = env.observe()
    other = SupportEnv(generate(0)[0].world)
    record = other.call("get_order", {"order_id": 1})
    with pytest.raises(InvalidActionError, match=r"^history_mismatch$"):
        agent(other.observe())
    assert not requests

    action = agent(initial)
    assert isinstance(action, ToolCall)
    assert env.call(action.tool, action.args) == record
    first_obs = env.observe()
    action = agent(first_obs)
    assert isinstance(action, ToolCall)
    env.call(action.tool, action.args)

    final_obs = env.observe()
    first, second = final_obs.history
    for wrong in (
        first_obs,
        replace(final_obs, ticket_id="SECRET different ticket"),
        replace(final_obs, history=(replace(first, args={"order_id": True}), second)),
        replace(final_obs, history=(replace(first, result={"ok": True}), second)),
        replace(final_obs, history=(first, replace(second, tool="SECRET different tool"))),
        replace(final_obs, history=(first, replace(second, index=0))),
    ):
        with pytest.raises(InvalidActionError, match=r"^history_mismatch$"):
            agent(wrong)
    assert len(requests) == 2
    assert agent(final_obs) == Finish()


@pytest.mark.parametrize(
    "error", [LiveCallNotAuthorizedError("budget"), NotImplementedError("stub"), KeyError("bug")]
)
def test_harness_errors_are_not_reported_as_provider_failures(error):
    agent = MockAgent(lambda obs: error)
    with pytest.raises(type(error)):
        agent(SupportEnv(generate(0)[0].world).observe())
    assert agent.failure is None
