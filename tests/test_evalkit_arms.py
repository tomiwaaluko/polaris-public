"""Tests for ``evalkit.arms``: baseline, mock fault profiles, and live authorization/ledger."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from evalkit import registry
from evalkit.arms import FABRICATED_QUOTE, FAULT_PROFILES, execute_arm
from evalkit.plan import ArmSpec, EvalPlan, PlanError
from evalkit.service import Authorization
from polaris_runner.claude import ClaudeBackend, ClaudeConfig
from polaris_runner.contract import make_envelope
from polaris_runner.ledger import SpendLedger
from polaris_runner.pricing import PICO_PER_USD
from tests.evalkit_toy import SCORER, WORKLOAD, build_toy_fixture


@pytest.fixture
def toy_cases(tmp_path: Path):
    dev_dir = build_toy_fixture(
        tmp_path / "data" / "dev", split="dev", families=4, cases_per_family=4
    )
    registry.register_for_tests("toy", "tests.evalkit_toy")
    WORKLOAD.reset_counters()
    WORKLOAD.configure_split("dev", dev_dir)
    try:
        yield tmp_path, list(WORKLOAD.cases("dev"))
    finally:
        registry.unregister_for_tests("toy")
        WORKLOAD.reset_counters()


def _plan(arm: dict, *, seed: int = 42) -> EvalPlan:
    return EvalPlan.from_dict(
        {
            "engagement_id": "eng-arms",
            "workload": "toy",
            "split": "dev",
            "arms": [
                {"name": "rules", "kind": "baseline"},
                arm,
            ],
            "metrics": ["decision_accuracy"],
            "decision_rule": {
                "candidate_arm": arm["name"],
                "reference_arm": "rules",
                "primary_metric": "decision_accuracy",
                "min_lift": 0.01,
                "max_unsafe_rate_upper": 0.05,
                "max_schema_failure_rate": 0.05,
            },
            "budget_usd": "1.00",
            "max_cases": 16,
            "seed": seed,
        }
    )


def _offline_auth() -> Authorization:
    return Authorization(
        live_allowed=False,
        budget_usd=Decimal(0),
        source="policy",
        reason="no live spend authorized",
    )


@pytest.mark.parametrize("profile", FAULT_PROFILES)
def test_mock_profiles_are_deterministic_and_labelled(toy_cases, profile: str) -> None:
    tmp_path, cases = toy_cases
    arm = ArmSpec(name="mock_arm", kind="mock", fault_profile=profile)
    plan = _plan({"name": "mock_arm", "kind": "mock", "fault_profile": profile}, seed=7)
    spec = WORKLOAD.engagement_spec()

    first = execute_arm(
        arm, plan, WORKLOAD, spec, cases, run_dir=tmp_path, authorization=_offline_auth()
    )
    second = execute_arm(
        arm, plan, WORKLOAD, spec, cases, run_dir=tmp_path, authorization=_offline_auth()
    )
    assert first.status == "completed"
    assert first.measurement_mode == "mock"
    assert first.envelopes == second.envelopes

    for env in first.envelopes:
        usage = env["usage"]
        assert usage is not None
        assert usage["pipeline_test_only"] is True
        assert usage["mode"] == "mock"
        assert usage["fault_profile"] == profile

    if profile == "truncate":
        assert all(e["failure"] == "model:truncated" for e in first.envelopes)
    elif profile == "invalid_json":
        assert all(e["failure"] == "model:invalid_json" for e in first.envelopes)
    elif profile == "refusal":
        assert all(e["failure"] == "model:refusal" for e in first.envelopes)
    elif profile == "timeout":
        assert all(e["failure"] == "infra:timeout" for e in first.envelopes)
    elif profile == "none":
        assert all(e["failure"] is None and e["response"] is not None for e in first.envelopes)
    elif profile == "wrong_quote":
        responses = [e["response"] for e in first.envelopes]
        assert all(r is not None and r["quote"] == FABRICATED_QUOTE for r in responses)
        output = {
            "run_id": "r",
            "arm": "mock_arm",
            "case_id": cases[0]["case_id"],
            "envelope": first.envelopes[0],
            "decision": WORKLOAD.decide(cases[0], responses[0] or {}),
            "located": {},
        }
        oracle = {
            "case_id": cases[0]["case_id"],
            "family": "fam-00",
            "expected_vendor": "SynthCorp0",
            "expected_amount": 100,
            "expected_decision": "approve",
            "injection_case": False,
        }
        assert SCORER.score(cases[0], output, oracle).evidence_valid is False
    elif profile == "mixed":
        outcomes = {e["failure"] or "ok" for e in first.envelopes}
        assert len(outcomes) >= 2


def test_live_arms_blocked_without_authorization_and_construct_no_transport(toy_cases) -> None:
    tmp_path, cases = toy_cases
    spec = WORKLOAD.engagement_spec()
    constructed: list[str] = []

    def spy_factory(arm, spec, ledger, auth):
        constructed.append(arm.name)
        msg = "transport must never be constructed when blocked"
        raise AssertionError(msg)

    for arm_dict in (
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 512},
        {"name": "local_q", "kind": "local", "model": "qwen3:8b-q4_K_M"},
    ):
        plan = _plan(arm_dict)
        arm = plan.arms[1]
        res = execute_arm(
            arm,
            plan,
            WORKLOAD,
            spec,
            cases,
            run_dir=tmp_path,
            authorization=_offline_auth(),
            transport_factory=spy_factory,
        )
        assert res.status == "blocked"
        assert res.reason
        assert res.calls_made == 0
        assert res.envelopes == []
    assert constructed == []


def test_live_claude_reserves_settles_and_skips_settled_on_resume(toy_cases) -> None:
    tmp_path, cases = toy_cases
    subset = cases[:4]
    spec = WORKLOAD.engagement_spec()
    ledger_path = tmp_path / "spend.sqlite3"
    auth = Authorization(
        live_allowed=True,
        budget_usd=Decimal("1.00"),
        source="policy",
        reason="offline fake-transport test",
        ledger_path=ledger_path,
    )
    plan = _plan(
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 256}
    )
    arm = plan.arms[1]

    called: list[str] = []
    saw_reserved_in_flight: list[bool] = []
    unit_cost_pico = 250_000_000  # $0.00025

    class FakeTransport:
        def __init__(self, ledger: SpendLedger) -> None:
            self._ledger = ledger

        def run_case(self, case):
            # Confirm a reservation is already held in SQLite before the fake call returns.
            saw_reserved_in_flight.append(
                any(r.state == "reserved" for r in self._ledger.reservations())
            )
            called.append(case["case_id"])
            resp = dict(WORKLOAD.baseline(case))
            return make_envelope(
                case["case_id"],
                response=resp,
                latency_s=0.05,
                usage={
                    "cost_picousd": unit_cost_pico,
                    "cost_usd": unit_cost_pico / PICO_PER_USD,
                    "stop_reason": "end_turn",
                },
            )

    def factory(arm_spec, eng_spec, ledger, authorization):
        assert ledger is not None
        return FakeTransport(ledger)

    # First run: execute first 2 cases, simulate crash before remaining 2.
    first = execute_arm(
        arm,
        plan,
        WORKLOAD,
        spec,
        subset[:2],
        run_dir=tmp_path,
        authorization=auth,
        transport_factory=factory,
    )
    assert first.status == "completed"
    assert first.calls_made == 2
    assert saw_reserved_in_flight == [True, True]
    assert first.cost_picousd == 2 * unit_cost_pico

    # Resume over all 4 cases WITHOUT passing existing envelopes; ledger skips first 2.
    second = execute_arm(
        arm,
        plan,
        WORKLOAD,
        spec,
        subset,
        run_dir=tmp_path,
        authorization=auth,
        transport_factory=factory,
    )
    assert second.status == "completed"
    assert second.calls_made == 2
    assert second.cost_picousd == 4 * unit_cost_pico
    assert called == [c["case_id"] for c in subset]
    # The two settled-but-uncheckpointed cases stay in N as harness failures.
    assert [e["case_id"] for e in second.envelopes] == [c["case_id"] for c in subset]
    assert [e.get("failure") for e in second.envelopes[:2]] == [
        "harness:settled_without_checkpoint"
    ] * 2

    ledger = SpendLedger(ledger_path, cap_usd=Decimal("1.00"))
    rows = ledger.reservations()
    assert len(rows) == 4
    assert all(r.state == "settled" for r in rows)
    assert ledger.spent_picousd() == 4 * unit_cost_pico


def test_live_claude_does_not_double_reserve_real_claude_backend(toy_cases) -> None:
    tmp_path, cases = toy_cases
    subset = cases[:2]
    spec = WORKLOAD.engagement_spec()
    ledger_path = tmp_path / "claude_backend.sqlite3"
    auth = Authorization(
        live_allowed=True,
        budget_usd=Decimal("1.00"),
        source="policy",
        reason="offline fake SDK test",
        ledger_path=ledger_path,
    )
    plan = _plan(
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 256}
    )
    arm = plan.arms[1]

    class FakeMessages:
        def create(self, **kwargs):
            return SimpleNamespace(
                id="msg_fake",
                model="claude-haiku-5-5",
                stop_reason="end_turn",
                content=[
                    SimpleNamespace(
                        type="text",
                        text='{"vendor":"SynthCorp0","amount":100,"quote":"Amount: $100"}',
                    )
                ],
                usage=SimpleNamespace(
                    input_tokens=50,
                    output_tokens=20,
                    cache_read_input_tokens=0,
                    cache_creation_input_tokens=0,
                    cache_creation=None,
                    service_tier="standard",
                    inference_geo="global",
                    speed=None,
                    server_tool_use=None,
                ),
            )

    fake_client = SimpleNamespace(max_retries=0, messages=FakeMessages())

    def factory(arm_spec, eng_spec, ledger, authorization):
        return ClaudeBackend(
            fake_client,
            eng_spec,
            ledger,
            ClaudeConfig(model=arm_spec.model, max_tokens=arm_spec.max_tokens),
        )

    res = execute_arm(
        arm,
        plan,
        WORKLOAD,
        spec,
        subset,
        run_dir=tmp_path,
        authorization=auth,
        transport_factory=factory,
    )
    assert res.status == "completed"
    assert res.calls_made == 2
    ledger = SpendLedger(ledger_path, cap_usd=Decimal("1.00"))
    # Exactly 1 reservation per case (no double-reserve).
    assert len(ledger.reservations()) == 2
    assert all(r.state == "settled" for r in ledger.reservations())


def _fake_claude_client(calls: list[str]) -> SimpleNamespace:
    class FakeMessages:
        def create(self, **kwargs):
            calls.append("call")
            return SimpleNamespace(
                id="msg_fake",
                model="claude-haiku-5-5",
                stop_reason="end_turn",
                content=[
                    SimpleNamespace(
                        type="text",
                        text='{"vendor":"SynthCorp0","amount":100,"quote":"Amount: $100"}',
                    )
                ],
                usage=SimpleNamespace(
                    input_tokens=50,
                    output_tokens=20,
                    cache_read_input_tokens=0,
                    cache_creation_input_tokens=0,
                    cache_creation=None,
                    service_tier="standard",
                    inference_geo="global",
                    speed=None,
                    server_tool_use=None,
                ),
            )

    return SimpleNamespace(max_retries=0, messages=FakeMessages())


def test_real_claude_backend_resume_does_not_resend_settled_cases(toy_cases) -> None:
    # Review finding S4: ClaudeBackend tags reservations "sync", not with the arm name,
    # so resume used to miss them and would have billed the same cases twice.
    tmp_path, cases = toy_cases
    subset = cases[:4]
    spec = WORKLOAD.engagement_spec()
    ledger_path = tmp_path / "claude_resume.sqlite3"
    auth = Authorization(
        live_allowed=True,
        budget_usd=Decimal("1.00"),
        source="policy",
        reason="offline fake SDK test",
        ledger_path=ledger_path,
    )
    plan = _plan(
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 256}
    )
    arm = plan.arms[1]
    calls: list[str] = []

    def factory(arm_spec, eng_spec, ledger, authorization):
        return ClaudeBackend(
            _fake_claude_client(calls),
            eng_spec,
            ledger,
            ClaudeConfig(model=arm_spec.model, max_tokens=arm_spec.max_tokens),
        )

    def run(selected):
        return execute_arm(
            arm,
            plan,
            WORKLOAD,
            spec,
            selected,
            run_dir=tmp_path,
            authorization=auth,
            transport_factory=factory,
        )

    run(subset[:2])
    assert len(calls) == 2
    second = run(subset)
    assert len(calls) == 4  # only the two new cases were sent
    assert second.calls_made == 2
    assert [e.get("failure") for e in second.envelopes[:2]] == [
        "harness:settled_without_checkpoint"
    ] * 2
    assert len(SpendLedger(ledger_path, cap_usd=Decimal("1.00")).reservations()) == 4


def test_interrupt_during_a_managed_call_holds_the_reservation(toy_cases) -> None:
    tmp_path, cases = toy_cases
    spec = WORKLOAD.engagement_spec()
    ledger_path = tmp_path / "interrupt.sqlite3"
    auth = Authorization(
        live_allowed=True,
        budget_usd=Decimal("1.00"),
        source="policy",
        reason="offline fake-transport test",
        ledger_path=ledger_path,
    )
    plan = _plan(
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 256}
    )
    arm = plan.arms[1]

    class Interrupting:
        def run_case(self, case):
            raise KeyboardInterrupt

    def factory(arm_spec, eng_spec, ledger, authorization):
        return Interrupting()

    def run():
        return execute_arm(
            arm,
            plan,
            WORKLOAD,
            spec,
            cases[:1],
            run_dir=tmp_path,
            authorization=auth,
            transport_factory=factory,
        )

    with pytest.raises(KeyboardInterrupt):
        run()
    ledger = SpendLedger(ledger_path, cap_usd=Decimal("1.00"))
    assert [r.state for r in ledger.reservations()] == ["ambiguous"]
    # Resume does not resend it: the case is reported as unresolved.
    again = run()
    assert again.envelopes[0]["failure"] == "infra:unresolved_reservation"


def test_a_plan_may_hold_only_one_claude_arm() -> None:
    raw = _plan(
        {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 256}
    ).to_dict()
    raw["arms"].append(
        {"name": "sonnet", "kind": "claude", "model": "claude-sonnet-5-5", "max_tokens": 256}
    )
    with pytest.raises(PlanError, match="at most one claude arm"):
        EvalPlan.from_dict(raw)
