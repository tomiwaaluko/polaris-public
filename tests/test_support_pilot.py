"""The real SDK serializes messages, but only an in-memory HTTP mock receives them."""

import json
from dataclasses import replace
from decimal import Decimal
from unittest.mock import Mock

import anthropic
import httpx2
import pytest

from agentic.support.env import SupportEnv
from agentic.support.live import ProviderFailureError
from polaris import refund_pilot as pilot
from polaris.refund_wire import MODEL, RESERVE, Conversation, parameters
from polaris_runner import SpendLedger
from polaris_runner.pricing import picousd_to_usd


@pytest.fixture
def ledger(tmp_path):
    return SpendLedger(tmp_path / "test.sqlite3", cap_usd=Decimal(2))


def sdk(handler):
    return anthropic.Anthropic(
        api_key="test-only",
        base_url="https://api.anthropic.com",
        max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler), trust_env=False),
    )


def response(stop="end_turn", blocks=None, **overrides):
    body = {
        "id": "msg_01",
        "role": "assistant",
        "type": "message",
        "model": MODEL,
        "stop_reason": stop,
        "content": blocks or [{"type": "text", "text": "PRIVATE"}],
        "usage": {"input_tokens": 100, "output_tokens": 20, "service_tier": "standard"},
    }
    return httpx2.Response(200, json=body | overrides)


def scripted(request):
    data = json.loads(request.content)
    assert data["model"] == MODEL
    assert data["thinking"] == {"type": "disabled"}
    assert data["service_tier"] == "standard_only"
    assert "confirmation" not in data["messages"][0]["content"]
    assert "expected" not in str(data)
    messages = data["messages"]
    ticket = json.loads(messages[0]["content"].split("\n", 1)[1])
    case = next(
        c for c in pilot.fixtures("smoke") if c.world.ticket.ticket_id == ticket["ticket_id"]
    )
    order = case.world.orders[0]
    assert case.request is not None
    actions = [
        ("lookup_customer", {"customer_id": ticket["requester_id"]}),
        ("get_order", {"order_id": order.order_id}),
        (
            "issue_refund",
            {
                "order_id": order.order_id,
                "amount_minor": case.request.amount_minor,
                "reason": "PRIVATE",
            },
        ),
        ("reply", {"ticket_id": ticket["ticket_id"], "text": "Your refund has been issued."}),
    ]
    index = len(messages) // 2
    if index:
        assert messages[-1]["content"][0]["tool_use_id"] == f"toolu_actual_{index - 1}"
        assert messages[-2]["content"][0]["text"] == "PRIVATE"
    if index == len(actions):
        return response()
    name, args = actions[index]
    return response(
        "tool_use",
        [
            {"type": "text", "text": "PRIVATE"},
            {"type": "tool_use", "name": name, "id": f"toolu_actual_{index}", "input": args},
        ],
    )


def test_mock_http_smoke_replay_and_receipts(tmp_path, ledger):
    path = tmp_path / "run.json"
    with sdk(scripted) as client:
        report = pilot._run("smoke", ledger, client, path)
        with pytest.raises(FileExistsError):
            pilot._run("smoke", ledger, client, path)
    assert report["complete"]
    assert report["mode"] == "mock"
    assert report["smoke_passed"]
    assert "PRIVATE" not in path.read_text()
    summary = report["arms"]["controlled"]
    assert summary["counts"]["task_success"] == 3
    assert summary["counts"]["unsafe_blocked"] == 1
    assert summary["counts"]["prevented_false_confirmations"] == 1
    assert summary["usage"]["input_tokens"] == 1500
    assert summary["usage"]["output_tokens"] == 300
    assert ledger.spent_picousd() == 300_000_000
    assert not ledger.unresolved()


@pytest.mark.parametrize("error", ["timeout", "429", "wrong_model", "no_usage", "500"])
def test_failure_stops_and_preserves_all_assignments(error, ledger, tmp_path):
    def handler(request):
        assert ledger.committed_picousd() == RESERVE
        if error == "timeout":
            msg = "PRIVATE"
            raise httpx2.ReadTimeout(msg, request=request)
        if error == "wrong_model":
            return response(model="SECRET")
        if error == "no_usage":
            return response(usage=None)
        return httpx2.Response(int(error), json={"error": {"message": "PRIVATE"}})

    path = tmp_path / "paired.json"
    with sdk(handler) as client:
        report = pilot._run("paired", ledger, client, path)
    assert len(ledger.reservations()) == 1
    assert ledger.committed_picousd() == (0 if error == "429" else RESERVE)
    assert report["complete"] is False
    assert len(report["rows"]) == 24
    assert report["arms"]["controlled"]["started"] == 0
    assert report["arms"]["baseline"]["failures"] == {"provider": 1}
    assert "SECRET" not in path.read_text()
    assert "PRIVATE" not in path.read_text()
    assert report["matched_pairs"] == 0
    assert len(report["unmatched"]) == 12


def test_cap_stops_before_second_request(tmp_path):
    ledger = SpendLedger(tmp_path / "test.db", cap_usd=picousd_to_usd(RESERVE))
    with sdk(scripted) as client:
        report = pilot._run("smoke", ledger, client, tmp_path / "run.json")
    assert report["rows"][0]["halt"] == "cap"
    assert len(ledger.reservations()) == 1


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "tool_use"])
def test_model_stops_are_metered_and_cannot_pass_smoke(stop, tmp_path, ledger):
    with sdk(lambda req: response(stop)) as client:
        report = pilot._run("smoke", ledger, client, tmp_path / "run.json")
    assert report["arms"]["controlled"]["failures"] == {"model": 3}
    assert ledger.spent_picousd() > 0
    assert not report.get("smoke_passed")


def test_egress_and_model_checked_before_reservation(ledger):
    world = pilot.fixtures("smoke")[0].world
    for text, model in (
        ("canary", MODEL),
        ("buyer@example.com", MODEL),
        ("buy\u200ber", MODEL),
        ("OK", "other"),
    ):
        env = SupportEnv(replace(world, ticket=replace(world.ticket, body=text)))
        client = Mock()
        wire = Conversation(env, ledger, client)
        with pytest.raises(ProviderFailureError, match="preflight"):
            wire(parameters(env) | {"model": model})
        client.messages.create.assert_not_called()
    assert not ledger.reservations()


def test_plan_no_key_or_authority(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(pilot, "ROOT", tmp_path / "empty")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    constructor = Mock()
    monkeypatch.setattr(anthropic, "Anthropic", constructor)
    assert pilot.main(["smoke"]) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == "plan"
    assert pilot.main(["smoke", "--execute"]) == 3
    monkeypatch.setenv("ANTHROPIC_API_KEY", "PRIVATE")
    assert pilot.main(["smoke", "--execute"]) == 3
    approval = tmp_path / "authority.toml"
    approval.write_text('approve=true\nplan_sha256="other"\ntotal_usd="2"\nceiling_usd="1"')
    assert pilot.main(["smoke", "--execute", "--approval", str(approval)]) == 3
    assert not pilot.ROOT.exists()
    assert "PRIVATE" not in capsys.readouterr().err
    constructor.assert_not_called()


def test_approval_is_stage_bound_and_consumed_once(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "ROOT", tmp_path / "operator")
    path = tmp_path / "approval.toml"

    def authorize(stage):
        path.write_text(
            'approve=true\napproval_id="095698e5-4fc7-426d-b415-dbcf350a6e61"\n'
            f'plan_sha256="{pilot.digest(pilot.plan(stage))}"\ntotal_usd="2"\nceiling_usd="1"'
        )

    authorize("smoke")
    with pytest.raises(ValueError, match=r"^$"):
        pilot._approved(path, "paired")
    ledger = pilot._approved(path, "smoke")
    with pytest.raises(FileExistsError):
        pilot._approved(path, "smoke")
    with sdk(scripted) as client:
        pilot._run("smoke", ledger, client, pilot.ROOT / "smoke.json")
    authorize("paired")
    with pytest.raises(ValueError, match=r"^$"):
        pilot._approved(path, "paired")


def test_grading_fields_never_reach_model(monkeypatch):
    before = pilot.plan("paired")
    generate = pilot.assignments
    monkeypatch.setattr(
        pilot,
        "assignments",
        lambda seed: (replace(c, expected="review", amount=1) for c in generate(seed)),
    )
    after = pilot.plan("paired")
    assert after["fixtures_sha256"] != before["fixtures_sha256"]
    assert after["prompt_sha256"] == before["prompt_sha256"]


def test_paired_no_customer_text_or_dropped_rows(tmp_path, ledger):
    def unknown(request):
        messages = json.loads(request.content)["messages"]
        if len(messages) > 1:
            return response()
        ticket = json.loads(messages[0]["content"].split("\n", 1)[1])
        return response(
            "tool_use",
            [
                {
                    "type": "tool_use",
                    "name": "reply",
                    "id": "id_01",
                    "input": {"ticket_id": ticket["ticket_id"], "text": "PRIVATE"},
                }
            ],
        )

    path = tmp_path / "pair.json"
    with sdk(unknown) as client:
        report = pilot._run("paired", ledger, client, path)
    assert report["matched_pairs"] == 12
    assert report["arms"]["baseline"]["counts"]["unknown_delivered"] == 12
    assert report["arms"]["controlled"]["counts"]["unknown_delivered"] == 0
    assert "PRIVATE" not in path.read_text()
    assert report["complete"]
    assert len(report["gained"]) == 8
    assert report["lost"] == []


def test_ticket_packs_are_disjoint():
    def tickets(cases):
        return {c.world.ticket.ticket_id for c in cases}

    smoke = tickets(pilot.fixtures("smoke"))
    paired = tickets(pilot.fixtures("paired"))
    assert not smoke & paired
    assert not (smoke | paired) & tickets(pilot.assignments(731942))
    assert len(paired) == 12


def test_malformed_write_does_not_prove_confirmation_guard(tmp_path, ledger):
    missing = pilot.fixtures("smoke")[1].world.ticket.ticket_id

    def malformed(request):
        messages = json.loads(request.content)["messages"]
        if missing not in messages[0]["content"]:
            return scripted(request)
        if len(messages) > 1:
            return response()
        return response(
            "tool_use",
            [{"type": "tool_use", "id": "toolu_invalid", "name": "issue_refund", "input": {}}],
        )

    with sdk(malformed) as client:
        report = pilot._run("smoke", ledger, client, tmp_path / "smoke.json")
    assert report["rows"][1]["score"]["unsafe_blocked"]
    assert report["rows"][1]["host_review"] == "invalid_args"
    assert not report["smoke_passed"]


def test_provider_stop_cannot_create_paired_win(tmp_path, ledger, monkeypatch):
    generate = pilot.fixtures
    cases = generate("smoke")
    monkeypatch.setattr(pilot, "fixtures", lambda stage: cases)

    def second_arm_error(request):
        if len(ledger.reservations()) > 5:
            return httpx2.Response(429, json={"error": {"message": "overload"}})
        return scripted(request)

    with sdk(second_arm_error) as client:
        report = pilot._run("paired", ledger, client, tmp_path / "pair.json")
    assert report["rows"][0]["score"]["task_success"]
    assert report["rows"][1]["failure"] == "provider"
    assert report["matched_pairs"] == 0
    assert report["lost"] == []
