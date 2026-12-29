"""Arm execution producing ``polaris_runner`` Envelopes.

Arm kinds:
* ``baseline``: deterministic, model-free extraction via ``workload.baseline(case)``.
* ``mock``: deterministic fault-injected fake transport for pipeline testing only.
  Mock results are explicitly flagged and must never be reported as model results.
* ``claude`` / ``local``: live transports through ``polaris_runner``. Constructed ONLY
  when ``authorization.live_allowed`` is True; otherwise blocked with zero transport
  construction.
"""

from __future__ import annotations

import hashlib
import json
import random
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from evalkit.plan import ArmSpec, EvalPlan
from evalkit.service import Authorization
from evalkit.workload import Workload
from polaris_runner.contract import (
    Backend,
    EngagementSpec,
    Envelope,
    make_envelope,
    render_user_message,
    validate_case,
)
from polaris_runner.egress import egress_rejection
from polaris_runner.ledger import (
    HARD_CAP_USD,
    BudgetExceededError,
    SpendLedger,
)
from polaris_runner.pricing import PICO_PER_USD, PRICES, worst_case_picousd

FAULT_PROFILES = (
    "none",
    "truncate",
    "invalid_json",
    "wrong_quote",
    "refusal",
    "timeout",
    "mixed",
)
_MIXED_FAULTS = (
    ("none", 0.50),
    ("truncate", 0.10),
    ("invalid_json", 0.10),
    ("wrong_quote", 0.10),
    ("refusal", 0.10),
    ("timeout", 0.10),
)
FABRICATED_QUOTE = "FABRICATED_QUOTE_PIPELINE_TEST"
DEFAULT_CLAUDE_MAX_TOKENS = 2048
FRAMING_OVERHEAD_TOKENS = 2048

TransportFactory = Callable[
    [ArmSpec, EngagementSpec, SpendLedger | None, Authorization],
    Backend,
]


def measurement_mode(kind: str) -> str:
    """Map an ``ArmSpec.kind`` to its reporting measurement mode."""
    if kind == "baseline":
        return "offline-baseline"
    if kind == "mock":
        return "mock"
    if kind in ("claude", "local"):
        return "live"
    msg = f"unknown arm kind {kind!r}"
    raise ValueError(msg)


def _deterministic_rng(seed: int, case_id: str, fault_profile: str) -> random.Random:
    material = f"{seed}:{case_id}:{fault_profile}".encode()
    digest = hashlib.sha256(material).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311 - deterministic test RNG


def _choose_fault(profile: str, rng: random.Random) -> str:
    if profile != "mixed":
        return profile
    draw = rng.random()
    cumulative = 0.0
    for name, weight in _MIXED_FAULTS:
        cumulative += weight
        if draw < cumulative:
            return name
    return _MIXED_FAULTS[-1][0]


def _corrupt_quotes(obj: object) -> tuple[object, bool]:
    """Replace quote strings inside a baseline response with a fabricated non-match."""
    changed = False
    if isinstance(obj, Mapping):
        out: dict[str, Any] = {}
        for key, value in obj.items():
            if isinstance(value, str) and (key == "quote" or key.endswith("_quote")):
                out[key] = FABRICATED_QUOTE
                changed = True
            else:
                new_val, sub_changed = _corrupt_quotes(value)
                out[key] = new_val
                changed = changed or sub_changed
        return out, changed
    if isinstance(obj, list):
        out_list: list[Any] = []
        for item in obj:
            new_item, sub_changed = _corrupt_quotes(item)
            out_list.append(new_item)
            changed = changed or sub_changed
        return out_list, changed
    return obj, False


def _format_picousd(amount_picousd: int) -> str:
    if amount_picousd == 0:
        return "0"
    return format((Decimal(amount_picousd) / PICO_PER_USD).normalize(), "f")


def _envelope_cost_picousd(envelope: Mapping[str, Any]) -> int:
    usage = envelope.get("usage")
    if not isinstance(usage, Mapping):
        return 0
    pico = usage.get("cost_picousd")
    if isinstance(pico, int) and not isinstance(pico, bool) and pico >= 0:
        return pico
    usd = usage.get("cost_usd")
    if isinstance(usd, (int, float, str)) and not isinstance(usd, bool):
        return int(Decimal(str(usd)) * PICO_PER_USD)
    return 0


def _input_token_bound(spec: EngagementSpec, case_mapping: Mapping[str, Any]) -> int:
    checked = validate_case(case_mapping)
    return (
        len(spec.system_prompt.encode("utf-8"))
        + len(render_user_message(checked).encode("utf-8"))
        + len(json.dumps(spec.output_schema).encode("utf-8"))
        + FRAMING_OVERHEAD_TOKENS
    )


class MockFaultTransport:
    """Deterministic fault-injected fake transport for pipeline tests only."""

    def __init__(
        self,
        workload: Workload,
        spec: EngagementSpec,
        *,
        fault_profile: str,
        seed: int,
    ) -> None:
        if fault_profile not in FAULT_PROFILES:
            msg = f"unknown fault_profile {fault_profile!r}; expected one of {FAULT_PROFILES}"
            raise ValueError(msg)
        self._workload = workload
        self._spec = spec
        self._fault_profile = fault_profile
        self._seed = seed
        self._validator = Draft202012Validator(spec.output_schema)

    def run_case(self, case: Mapping[str, object]) -> Envelope:
        checked = validate_case(case)
        rng = _deterministic_rng(self._seed, checked.case_id, self._fault_profile)
        chosen = _choose_fault(self._fault_profile, rng)
        latency_s = round(0.001 + rng.random() * 0.009, 6)
        base_usage: dict[str, Any] = {
            "cost_picousd": 0,
            "cost_usd": 0.0,
            "mode": "mock",
            "pipeline_test_only": True,
            "fault_profile": self._fault_profile,
            "injected_fault": chosen,
        }
        if chosen == "truncate":
            return make_envelope(
                checked.case_id,
                failure="model:truncated",
                latency_s=latency_s,
                usage=base_usage,
            )
        if chosen == "invalid_json":
            return make_envelope(
                checked.case_id,
                failure="model:invalid_json",
                latency_s=latency_s,
                usage=base_usage,
            )
        if chosen == "refusal":
            return make_envelope(
                checked.case_id,
                failure="model:refusal",
                latency_s=latency_s,
                usage=base_usage,
            )
        if chosen == "timeout":
            return make_envelope(
                checked.case_id,
                failure="infra:timeout",
                latency_s=latency_s,
                usage=base_usage,
            )
        baseline_resp = dict(self._workload.baseline(case))
        if chosen == "wrong_quote":
            corrupted, changed = _corrupt_quotes(baseline_resp)
            if not changed:
                base_usage["injected_fault"] = "wrong_quote_no_quote_field"
            if isinstance(corrupted, Mapping):
                baseline_resp = dict(corrupted)
        if not self._validator.is_valid(baseline_resp):
            return make_envelope(
                checked.case_id,
                failure="model:schema_violation",
                latency_s=latency_s,
                usage=base_usage,
            )
        return make_envelope(
            checked.case_id,
            response=baseline_resp,
            latency_s=latency_s,
            usage=base_usage,
        )


@dataclass(frozen=True)
class ArmResult:
    """Outcome of executing one arm across a sequence of cases."""

    arm: str
    status: str  # "completed" | "blocked" | "failed"
    measurement_mode: str
    envelopes: list[Envelope]
    cost_picousd: int
    reason: str | None = None
    calls_made: int = 0

    @property
    def cost_usd(self) -> str:
        return _format_picousd(self.cost_picousd)


def _run_baseline_arm(
    arm: ArmSpec,
    workload: Workload,
    spec: EngagementSpec,
    cases: Sequence[Mapping[str, Any]],
    *,
    existing: Mapping[str, Envelope],
    on_envelope: Callable[[Mapping[str, Any], Envelope], None] | None,
) -> ArmResult:
    validator = Draft202012Validator(spec.output_schema)
    envelopes: list[Envelope] = []
    calls_made = 0
    for case in cases:
        case_id = str(case["case_id"])
        if case_id in existing:
            envelopes.append(existing[case_id])
            continue
        start = time.perf_counter()
        try:
            raw = workload.baseline(case)
            elapsed = time.perf_counter() - start
            response = dict(raw)
            if not validator.is_valid(response):
                env = make_envelope(
                    case_id,
                    failure="harness:baseline_schema_violation",
                    latency_s=elapsed,
                    usage={"cost_picousd": 0, "cost_usd": 0.0, "mode": "offline-baseline"},
                )
            else:
                env = make_envelope(
                    case_id,
                    response=response,
                    latency_s=elapsed,
                    usage={"cost_picousd": 0, "cost_usd": 0.0, "mode": "offline-baseline"},
                )
        except Exception as exc:  # noqa: BLE001 - capture baseline failure per case
            elapsed = time.perf_counter() - start
            env = make_envelope(
                case_id,
                failure=f"harness:baseline_error:{type(exc).__name__}",
                latency_s=elapsed,
                usage={"cost_picousd": 0, "cost_usd": 0.0, "mode": "offline-baseline"},
            )
        calls_made += 1
        envelopes.append(env)
        if on_envelope is not None:
            on_envelope(case, env)
    return ArmResult(
        arm=arm.name,
        status="completed",
        measurement_mode="offline-baseline",
        envelopes=envelopes,
        cost_picousd=0,
        calls_made=calls_made,
    )


def _run_mock_arm(
    arm: ArmSpec,
    plan: EvalPlan,
    workload: Workload,
    spec: EngagementSpec,
    cases: Sequence[Mapping[str, Any]],
    *,
    existing: Mapping[str, Envelope],
    on_envelope: Callable[[Mapping[str, Any], Envelope], None] | None,
) -> ArmResult:
    if arm.fault_profile is None:
        msg = f"mock arm {arm.name!r} requires a fault_profile"
        raise ValueError(msg)
    transport = MockFaultTransport(
        workload,
        spec,
        fault_profile=arm.fault_profile,
        seed=plan.seed,
    )
    envelopes: list[Envelope] = []
    calls_made = 0
    for case in cases:
        case_id = str(case["case_id"])
        if case_id in existing:
            envelopes.append(existing[case_id])
            continue
        env = transport.run_case(case)
        calls_made += 1
        envelopes.append(env)
        if on_envelope is not None:
            on_envelope(case, env)
    return ArmResult(
        arm=arm.name,
        status="completed",
        measurement_mode="mock",
        envelopes=envelopes,
        cost_picousd=0,
        calls_made=calls_made,
    )


# ClaudeBackend (polaris_runner, unchanged for F4/F5) reserves each sync call with
# custom_id "sync"; evalkit's managed wrapper uses the arm name. A plan holds at most one
# claude arm, so within one run's ledger the "sync" rows belong to that arm.
CLAUDE_BACKEND_LEDGER_TAG = "sync"


def _ledger_tag(arm: ArmSpec, transport: object) -> str:
    return CLAUDE_BACKEND_LEDGER_TAG if _is_claude_backend(transport) else arm.name


def _settled_costs(ledger: SpendLedger, arm_name: str) -> dict[str, int]:
    """Recover actual spend for synchronous single-case calls in this run's ledger."""
    settled: dict[str, int] = {}
    for row in ledger.reservations():
        if row.state == "settled":
            for custom_id, case_id in ledger.requests(row.reservation_id):
                if custom_id == arm_name:
                    settled[case_id] = settled.get(case_id, 0) + (row.actual_picousd or 0)
    return settled


def _ambiguous_case_ids(ledger: SpendLedger, arm_name: str) -> set[str]:
    """Return case IDs with unresolved held reservations tagged ``arm_name``."""
    held: set[str] = set()
    for row in ledger.unresolved():
        for custom_id, case_id in ledger.requests(row.reservation_id):
            if custom_id == arm_name:
                held.add(case_id)
    return held


def _build_default_transport(
    arm: ArmSpec,
    spec: EngagementSpec,
    ledger: SpendLedger | None,
    *,
    local_compose_file: str | None,
) -> Backend:
    if arm.kind == "claude":
        # Lazy import so offline runs never import the SDK unless live_allowed is True.
        from polaris_runner.claude import ClaudeBackend, ClaudeConfig, make_client  # noqa: PLC0415

        if ledger is None:
            msg = "live claude arm requires a SpendLedger"
            raise ValueError(msg)
        config = ClaudeConfig(
            model=arm.model or "",
            max_tokens=arm.max_tokens or DEFAULT_CLAUDE_MAX_TOKENS,
            effort=arm.effort,
        )
        return ClaudeBackend(make_client(), spec, ledger, config)
    if arm.kind == "local":
        from polaris_runner.local import LocalConfig, LocalOllamaBackend  # noqa: PLC0415

        if not local_compose_file:
            msg = "live local arm requires local_compose_file configuration"
            raise ValueError(msg)
        config = LocalConfig(
            compose_file=local_compose_file,
            model=arm.model or "qwen3:8b-q4_K_M",
        )
        return LocalOllamaBackend(spec, config)
    msg = f"unsupported live arm kind {arm.kind!r}"
    raise ValueError(msg)


def _is_claude_backend(transport: object) -> bool:
    """Detect whether ``transport`` is a real ``ClaudeBackend`` managing its own ledger."""
    # Check module/class name without eagerly importing anthropic when unused.
    return (
        type(transport).__name__ == "ClaudeBackend"
        and type(transport).__module__ == "polaris_runner.claude"
    )


def _run_managed_claude_case(
    arm: ArmSpec,
    spec: EngagementSpec,
    transport: Backend,
    ledger: SpendLedger,
    case: Mapping[str, Any],
) -> Envelope:
    """Wrap an injected non-ClaudeBackend transport with SpendLedger reserve/settle."""
    checked = validate_case(case)
    rejection = egress_rejection(checked, spec)
    if rejection is not None:
        return make_envelope(checked.case_id, failure=f"harness:egress_rejected:{rejection}")
    model = arm.model or ""
    if model not in PRICES:
        return make_envelope(checked.case_id, failure="harness:unknown_model_price")
    max_tokens = arm.max_tokens or DEFAULT_CLAUDE_MAX_TOKENS
    reserved = worst_case_picousd(
        model,
        input_token_bound=_input_token_bound(spec, case),
        max_tokens=max_tokens,
        batch=False,
        cache="off",
    )
    try:
        reservation_id = ledger.reserve(
            reserved,
            kind="sync",
            model=model,
            requests=[(arm.name, checked.case_id)],
        )
    except BudgetExceededError:
        return make_envelope(checked.case_id, failure="harness:budget_exceeded")
    try:
        env = transport.run_case(case)
    except BaseException as exc:
        # Includes KeyboardInterrupt: the request may have been sent, so hold the reserve.
        ledger.mark_ambiguous(reservation_id, f"unexpected:{type(exc).__name__}")
        raise
    failure = env.get("failure") or ""
    if failure.startswith(("infra:timeout", "infra:connection_error", "infra:unknown_response")):
        ledger.mark_ambiguous(reservation_id, failure)
        return env
    if failure.startswith(("harness:request_rejected:", "infra:rate_limited")):
        ledger.release(reservation_id, failure)
        return env
    cost = _envelope_cost_picousd(env)
    ledger.settle(reservation_id, cost)
    usage = dict(env.get("usage") or {})
    usage.setdefault("reservation_id", reservation_id)
    usage.setdefault("reserved_picousd", reserved)
    usage.setdefault("cost_picousd", cost)
    usage.setdefault("cost_usd", cost / PICO_PER_USD)
    return make_envelope(
        checked.case_id,
        response=env.get("response"),
        failure=env.get("failure"),
        latency_s=env.get("latency_s"),
        usage=usage,
    )


def _prepare_claude_ledger(
    arm: ArmSpec,
    authorization: Authorization,
    run_dir: Path,
) -> tuple[SpendLedger | None, str | None]:
    if authorization.budget_usd <= 0:
        return None, "authorized budget_usd must be positive for live claude arm"
    if arm.model not in PRICES:
        return None, f"no documented price for model {arm.model!r}"
    ledger_path = authorization.ledger_path or (run_dir / "spend_ledger.sqlite3")
    cap = min(authorization.budget_usd, HARD_CAP_USD)
    return SpendLedger(ledger_path, cap_usd=cap), None


def _run_live_cases(
    arm: ArmSpec,
    spec: EngagementSpec,
    transport: Backend,
    cases: Sequence[Mapping[str, Any]],
    *,
    ledger: SpendLedger | None,
    existing: Mapping[str, Envelope],
    on_envelope: Callable[[Mapping[str, Any], Envelope], None] | None,
) -> ArmResult:
    tag = _ledger_tag(arm, transport)
    settled = _settled_costs(ledger, tag) if ledger is not None else {}
    ambiguous = _ambiguous_case_ids(ledger, tag) if ledger is not None else set()
    manage_ledger = ledger is not None and not _is_claude_backend(transport)

    envelopes: list[Envelope] = []
    total_pico = 0
    calls_made = 0
    for case in cases:
        case_id = str(case["case_id"])
        if case_id in existing:
            env = existing[case_id]
            envelopes.append(env)
            total_pico += _envelope_cost_picousd(env)
            continue
        if case_id in settled:
            # Already settled in the ledger without a checkpoint. Do not re-send (that
            # would bill twice), but do not drop the case either: it stays in N as a
            # harness failure so the arm still has one score per assigned case.
            env = make_envelope(
                case_id,
                failure="harness:settled_without_checkpoint",
                usage={"cost_picousd": settled[case_id]},
            )
            total_pico += settled[case_id]
            envelopes.append(env)
            if on_envelope is not None:
                on_envelope(case, env)
            continue
        if case_id in ambiguous:
            env = make_envelope(case_id, failure="infra:unresolved_reservation")
            envelopes.append(env)
            if on_envelope is not None:
                on_envelope(case, env)
            continue
        if manage_ledger and ledger is not None:
            env = _run_managed_claude_case(arm, spec, transport, ledger, case)
        else:
            env = transport.run_case(case)
        calls_made += 1
        envelopes.append(env)
        total_pico += _envelope_cost_picousd(env)
        if on_envelope is not None:
            on_envelope(case, env)
    return ArmResult(
        arm=arm.name,
        status="completed",
        measurement_mode="live",
        envelopes=envelopes,
        cost_picousd=total_pico,
        calls_made=calls_made,
    )


def _blocked_arm(arm: ArmSpec, reason: str) -> ArmResult:
    return ArmResult(
        arm=arm.name,
        status="blocked",
        measurement_mode="live",
        envelopes=[],
        cost_picousd=0,
        reason=reason,
        calls_made=0,
    )


def _run_live_arm(
    arm: ArmSpec,
    spec: EngagementSpec,
    cases: Sequence[Mapping[str, Any]],
    *,
    run_dir: Path,
    authorization: Authorization,
    existing: Mapping[str, Envelope],
    on_envelope: Callable[[Mapping[str, Any], Envelope], None] | None,
    transport_factory: TransportFactory | None,
    local_compose_file: str | None,
) -> ArmResult:
    # Gate strictly BEFORE constructing any transport, client, or ledger.
    if not authorization.live_allowed:
        return _blocked_arm(arm, authorization.reason or "live execution not authorized by policy")

    ledger: SpendLedger | None = None
    if arm.kind == "claude":
        ledger, block_reason = _prepare_claude_ledger(arm, authorization, run_dir)
        if block_reason is not None:
            return _blocked_arm(arm, block_reason)

    if transport_factory is not None:
        transport = transport_factory(arm, spec, ledger, authorization)
    elif arm.kind == "local" and not local_compose_file:
        return _blocked_arm(arm, "live local arm requires local_compose_file configuration")
    else:
        transport = _build_default_transport(
            arm, spec, ledger, local_compose_file=local_compose_file
        )

    return _run_live_cases(
        arm, spec, transport, cases, ledger=ledger, existing=existing, on_envelope=on_envelope
    )


def execute_arm(
    arm: ArmSpec,
    plan: EvalPlan,
    workload: Workload,
    spec: EngagementSpec,
    cases: Sequence[Mapping[str, Any]],
    *,
    run_dir: Path,
    authorization: Authorization,
    existing: Mapping[str, Envelope] | None = None,
    on_envelope: Callable[[Mapping[str, Any], Envelope], None] | None = None,
    transport_factory: TransportFactory | None = None,
    local_compose_file: str | None = None,
) -> ArmResult:
    """Execute one arm and return its ``ArmResult``."""
    prior = existing or {}
    if arm.kind == "baseline":
        return _run_baseline_arm(
            arm, workload, spec, cases, existing=prior, on_envelope=on_envelope
        )
    if arm.kind == "mock":
        return _run_mock_arm(
            arm, plan, workload, spec, cases, existing=prior, on_envelope=on_envelope
        )
    return _run_live_arm(
        arm,
        spec,
        cases,
        run_dir=run_dir,
        authorization=authorization,
        existing=prior,
        on_envelope=on_envelope,
        transport_factory=transport_factory,
        local_compose_file=local_compose_file,
    )
