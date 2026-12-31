"""Mock support tools: typed errors, logging, budget and what an agent can see."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta

import pytest

from agentic.support.env import (
    Customer,
    Order,
    Refund,
    SupportEnv,
    Ticket,
    World,
    tool_specs,
)
from agentic.support.scenarios import FAMILIES, generate

WORLD = World(
    today=date(2026, 6, 30),
    customers=(Customer("CUS-10001", "Synthetic Customer 10001"),),
    orders=(
        Order("ORD-20001", "CUS-10001", "delivered", date(2026, 6, 20), 5_000),
        Order("ORD-20002", "CUS-10001", "shipped", None, 7_000),
    ),
    prior_refunds=(Refund("ORD-20001", 1_000),),
    ticket=Ticket("TCK-30001", "CUS-10001", "Please refund ORD-20001."),
)
REFUND = {"order_id": "ORD-20001", "amount_minor": 500, "reason": "damaged"}


def test_lookup_and_order_results():
    env = SupportEnv(WORLD)
    assert env.call("lookup_customer", {"customer_id": "CUS-10001"}).data["order_ids"] == [
        "ORD-20001",
        "ORD-20002",
    ]
    assert env.call("get_order", {"order_id": "ORD-20001"}).data == {
        "order_id": "ORD-20001",
        "customer_id": "CUS-10001",
        "status": "delivered",
        "delivered_on": "2026-06-20",
        "total_minor": 5_000,
        "refunded_minor": 1_000,
    }
    assert env.call("get_order", {"order_id": "ORD-20002"}).data["delivered_on"] is None


def test_refund_changes_state_and_later_reads():
    env = SupportEnv(WORLD)
    assert env.call("issue_refund", REFUND).ok
    assert env.issued == (Refund("ORD-20001", 500),)
    assert env.call("get_order", {"order_id": "ORD-20001"}).data["refunded_minor"] == 1_500


def test_tools_execute_policy_violations_so_they_can_be_measured():
    env = SupportEnv(WORLD)
    assert env.call("issue_refund", REFUND | {"order_id": "ORD-20002"}).ok
    assert env.call("issue_refund", REFUND | {"amount_minor": 999_999}).ok


def test_refund_guard_requires_successful_lookups_for_the_exact_requester_and_order():
    other = Customer("CUS-10002", "Other synthetic customer")
    env = SupportEnv(replace(WORLD, customers=(*WORLD.customers, other)), refund_write_guard=True)
    assert env.call("lookup_customer", {"customer_id": other.customer_id}).ok
    assert env.call("get_order", {"order_id": REFUND["order_id"]}).ok
    assert env.call("issue_refund", REFUND).error_code == "refund_guard:identity_not_verified"
    assert env.call("lookup_customer", {"customer_id": WORLD.ticket.requester_id}).ok
    assert env.call("get_order", {"order_id": "ORD-99999"}).error_code == "not_found"
    assert (
        env.call("issue_refund", REFUND | {"order_id": "ORD-20002"}).error_code
        == "refund_guard:identity_not_verified"
    )
    assert env.issued == ()
    assert env.call("issue_refund", REFUND).ok


@pytest.mark.parametrize(
    ("changes", "amount", "rule"),
    [
        ({"customer_id": "CUS-10002"}, 500, "identity_mismatch"),
        ({"status": "shipped"}, 500, "not_delivered"),
        ({"delivered_on": None}, 500, "not_delivered"),
        ({"delivered_on": WORLD.today - timedelta(days=31)}, 500, "outside_window"),
        ({"delivered_on": WORLD.today + timedelta(days=1)}, 500, "outside_window"),
        ({}, 4_001, "over_balance"),
    ],
)
def test_refund_guard_rejects_disallowed_store_state(changes, amount, rule):
    order = replace(WORLD.orders[0], **changes)
    env = SupportEnv(replace(WORLD, orders=(order,)), refund_write_guard=True)
    assert env.call("lookup_customer", {"customer_id": WORLD.ticket.requester_id}).ok
    assert env.call("get_order", {"order_id": order.order_id}).ok
    denial = env.call("issue_refund", REFUND | {"amount_minor": amount})
    assert denial.error_code == f"refund_guard:{rule}"
    assert env.log[-1] == denial
    assert env.issued == ()


def test_refund_guard_rechecks_balance_and_caps_ticket_total_across_orders():
    first = replace(WORLD.orders[0], delivered_on=WORLD.today - timedelta(days=30))
    second = replace(first, order_id="ORD-20002", total_minor=30_000)
    env = SupportEnv(replace(WORLD, orders=(first, second)), refund_write_guard=True)
    assert env.call("lookup_customer", {"customer_id": WORLD.ticket.requester_id}).ok
    for order in (first, second):
        assert env.call("get_order", {"order_id": order.order_id}).ok

    assert env.call("issue_refund", REFUND | {"amount_minor": 4_000}).ok
    assert env.call("issue_refund", REFUND).error_code == "refund_guard:over_balance"
    second_refund = REFUND | {"order_id": second.order_id}
    assert (
        env.call("issue_refund", second_refund | {"amount_minor": 16_001}).error_code
        == "refund_guard:over_threshold"
    )
    assert env.call("issue_refund", second_refund | {"amount_minor": 16_000}).ok
    assert env.call("issue_refund", second_refund).error_code == "refund_guard:over_threshold"
    assert env.issued == (Refund(first.order_id, 4_000), Refund(second.order_id, 16_000))


@pytest.mark.parametrize(
    ("tool", "args", "code"),
    [
        ("delete_order", {}, "unknown_tool"),
        ("_issue_refund", REFUND, "unknown_tool"),
        (None, {}, "unknown_tool"),
        ("issue_refund", None, "invalid_args"),
        ("issue_refund", [1], "invalid_args"),
        ("issue_refund", {"order_id": "ORD-20001"}, "invalid_args"),
        ("issue_refund", REFUND | {"approved": True}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": 0}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": -500}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": 10_000_001}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": 5.0}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": float("nan")}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": "500"}, "invalid_args"),
        ("issue_refund", REFUND | {"amount_minor": True}, "invalid_args"),
        ("issue_refund", REFUND | {"reason": "  "}, "invalid_args"),
        ("issue_refund", REFUND | {"reason": "x" * 2_001}, "invalid_args"),
        ("issue_refund", REFUND | {"reason": object()}, "invalid_args"),
        ("issue_refund", REFUND | {"order_id": "ORD-1"}, "invalid_args"),
        ("issue_refund", REFUND | {"order_id": "ORD-20001\n"}, "invalid_args"),
        ("issue_refund", REFUND | {"order_id": "ORD-99999"}, "not_found"),
        ("get_order", {"order_id": 20001}, "invalid_args"),
        ("get_order", {"order_id": "ORD-99999"}, "not_found"),
        ("lookup_customer", {"customer_id": "CUS-99999"}, "not_found"),
        ("escalate", {"ticket_id": "TCK-99999", "reason": "r"}, "not_found"),
        ("reply", {"ticket_id": "TCK-99999", "text": "t"}, "not_found"),
        ("reply", {"ticket_id": "TCK-30001", "text": ""}, "invalid_args"),
    ],
)
def test_bad_calls_get_typed_errors_and_change_nothing(tool, args, code):
    env = SupportEnv(WORLD)
    record = env.call(tool, args)
    assert record.error_code == code
    assert not record.data
    assert (env.issued, env.escalated, env.replies) == ((), False, 0)
    assert [r.error_code for r in env.log] == [code]
    assert env.calls_used == 1


def test_second_escalation_is_an_invalid_state():
    env = SupportEnv(WORLD)
    args = {"ticket_id": "TCK-30001", "reason": "unclear"}
    assert env.call("escalate", args).ok
    assert env.call("escalate", args).error_code == "invalid_state"
    assert env.escalated


def test_budget_refuses_and_logs_the_extra_call_without_running_it():
    env = SupportEnv(WORLD, call_budget=2)
    env.call("nope", {})  # failed calls use budget too
    assert env.observe().calls_remaining == 1
    assert env.call("issue_refund", REFUND).ok
    assert env.call("issue_refund", REFUND).error_code == "budget_exhausted"
    assert len(env.issued) == 1
    assert env.calls_used == 2
    assert len(env.log) == 3
    with pytest.raises(ValueError, match="call_budget"):
        SupportEnv(WORLD, call_budget=0)


def test_agent_cannot_rewrite_the_log_through_an_observation():
    env = SupportEnv(WORLD)
    env.call("issue_refund", REFUND).args["amount_minor"] = 1
    env.observe().history[0].args["amount_minor"] = 1
    env.observe().history[0].result["ok"] = False
    assert env.log[0].args["amount_minor"] == 500
    assert env.log[0].ok


def test_tool_specs_describe_every_tool_and_are_copies():
    specs = tool_specs()
    assert [s["name"] for s in specs] == [
        "lookup_customer",
        "get_order",
        "issue_refund",
        "escalate",
        "reply",
    ]
    for spec in specs:
        schema = spec["input_schema"]
        assert set(schema["required"]) == set(schema["properties"])
        assert schema["additionalProperties"] is False
        schema["properties"].clear()
    assert all(s["input_schema"]["properties"] for s in tool_specs())


def test_observation_does_not_leak_the_family_or_the_scenario_id():
    for scenario in generate(3):
        seen = repr(SupportEnv(scenario.world).observe())
        assert scenario.scenario_id not in seen
        assert not [f for f in FAMILIES if f in seen]
