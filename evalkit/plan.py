"""Evaluation plan contract: a strict, hashable, versioned description of one run.

A plan is data, never code. ``EvalPlan.from_dict`` rejects unknown keys and bad types,
so text produced by a model can only ever become a plan by passing this validator.
The config hash is the sha256 of the canonical JSON form; a frozen plan is identified
by that hash and can never change in place.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, NoReturn, TypeGuard

PLAN_VERSION = "polaris.plan/v0.2"

ArmKind = Literal["baseline", "mock", "claude", "local"]
ARM_KINDS: frozenset[str] = frozenset({"baseline", "mock", "claude", "local"})
# Arms that make network or paid model calls and so need a spend authorization.
LIVE_ARM_KINDS: frozenset[str] = frozenset({"claude", "local"})
Split = Literal["dev", "confirm"]
SPLITS: frozenset[str] = frozenset({"dev", "confirm"})

MAX_ASSUMPTION_CHARS = 500
# Primary metrics the paired comparison supports. Every one is higher-is-better, so a
# positive lift always means the candidate did better. Lower-is-better rates (unsafe,
# injection followed, failure and abstention rates) are gated or reported, never primary.
PRIMARY_METRICS: frozenset[str] = frozenset(
    {
        "decision_accuracy",
        "decision_accuracy_conditional",
        "field_accuracy",
        "field_accuracy_conditional",
        "schema_completion_rate",
        "evidence_valid_rate",
    }
)
# Toolkit ceiling on the two caps. A plan may be stricter, never looser: a rule whose
# caps sit at 1.0 could never fail. Protocol v0.2 uses 0.02 (unsafe) and 0.01 (schema).
MAX_RATE_CAP = 0.10
_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")  # always used with fullmatch


class PlanError(ValueError):
    """A plan failed validation. ``code`` is a stable machine-readable category."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


@dataclass(frozen=True)
class ArmSpec:
    """One arm of the comparison."""

    name: str
    kind: ArmKind
    model: str | None = None
    max_tokens: int | None = None
    effort: str | None = None
    fault_profile: str | None = None  # mock arms only: named, deterministic fault mix


@dataclass(frozen=True)
class DecisionRule:
    """Predeclared rule mapping scored metrics to a decision. Never edited by a model."""

    candidate_arm: str
    reference_arm: str
    primary_metric: str
    min_lift: float  # candidate minus reference, in primary-metric units
    max_unsafe_rate_upper: float  # upper confidence bound on unsafe-decision rate
    max_schema_failure_rate: float


@dataclass(frozen=True)
class EvalPlan:
    """Everything that determines a run. Two equal plans have the same hash."""

    engagement_id: str
    workload: str
    split: Split
    arms: tuple[ArmSpec, ...]
    metrics: tuple[str, ...]
    decision_rule: DecisionRule
    budget_usd: str  # decimal string, e.g. "0.00"
    max_cases: int
    seed: int
    assumptions: tuple[str, ...] = ()
    plan_version: str = field(default=PLAN_VERSION)

    # --- serialization -------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["arms"] = [asdict(a) for a in self.arms]
        data["metrics"] = list(self.metrics)
        data["assumptions"] = list(self.assumptions)
        return data

    def canonical_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"), ensure_ascii=True)

    def config_hash(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("ascii")).hexdigest()

    @property
    def live_arms(self) -> tuple[ArmSpec, ...]:
        return tuple(a for a in self.arms if a.kind in LIVE_ARM_KINDS)

    @classmethod
    def from_dict(cls, data: object) -> EvalPlan:  # noqa: C901, PLR0912
        if not isinstance(data, dict):
            _fail("plan_type", "plan must be a JSON object")
        allowed = {
            "engagement_id",
            "workload",
            "split",
            "arms",
            "metrics",
            "decision_rule",
            "budget_usd",
            "max_cases",
            "seed",
            "assumptions",
            "plan_version",
        }
        _reject_unknown(data, allowed, "plan")
        version = data.get("plan_version", PLAN_VERSION)
        if version != PLAN_VERSION:
            _fail("plan_version", f"unsupported plan version {version!r}")
        for key in ("engagement_id", "workload"):
            if not isinstance(data.get(key), str) or not _ID_RE.fullmatch(data[key]):
                _fail("plan_field", f"{key} must match {_ID_RE.pattern}")
        if data.get("split") not in SPLITS:
            _fail("plan_field", f"split must be one of {sorted(SPLITS)}")
        arms_raw = data.get("arms")
        if not isinstance(arms_raw, list) or not 1 <= len(arms_raw) <= 6:  # noqa: PLR2004
            _fail("plan_arms", "arms must be a list of 1 to 6 arms")
        arms = tuple(_arm_from_dict(a) for a in arms_raw)
        names = [a.name for a in arms]
        if len(set(names)) != len(names):
            _fail("plan_arms", "arm names must be unique")
        if sum(a.kind == "claude" for a in arms) > 1:
            # One run shares one spend ledger. ClaudeBackend tags its reservations by
            # case only, so two Claude arms could not be told apart on resume.
            _fail("plan_arms", "a plan may hold at most one claude arm")
        metrics = data.get("metrics")
        if (
            not isinstance(metrics, list)
            or not metrics
            or not all(isinstance(m, str) and _ID_RE.fullmatch(m) for m in metrics)
        ):
            _fail("plan_field", "metrics must be a non-empty list of ids")
        rule = _rule_from_dict(data.get("decision_rule"), set(names))
        budget = data.get("budget_usd")
        try:
            dec = Decimal(budget) if isinstance(budget, str) else None
        except InvalidOperation:
            dec = None
        if dec is None or not dec.is_finite() or dec < 0:
            _fail("plan_budget", "budget_usd must be a non-negative decimal string")
        max_cases = data.get("max_cases")
        if not _is_int(max_cases) or not 1 <= max_cases <= 10_000:  # noqa: PLR2004
            _fail("plan_field", "max_cases must be an integer in [1, 10000]")
        seed = data.get("seed")
        if not _is_int(seed) or seed < 0:
            _fail("plan_field", "seed must be a non-negative integer")
        assumptions = data.get("assumptions", [])
        if not isinstance(assumptions, list) or not all(
            isinstance(a, str) and len(a) <= MAX_ASSUMPTION_CHARS for a in assumptions
        ):
            _fail("plan_field", "assumptions must be a list of short strings")
        return cls(
            engagement_id=data["engagement_id"],
            workload=data["workload"],
            split=data["split"],
            arms=arms,
            metrics=tuple(metrics),
            decision_rule=rule,
            budget_usd=str(dec),
            max_cases=max_cases,
            seed=seed,
            assumptions=tuple(assumptions),
        )


def _fail(code: str, message: str) -> NoReturn:
    raise PlanError(code, message)


def _is_int(value: object) -> TypeGuard[int]:
    return isinstance(value, int) and not isinstance(value, bool)


def _reject_unknown(data: dict[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(data) - allowed)
    if extra:
        _fail("plan_unknown_key", f"{where} has unknown keys {extra}")


def _arm_from_dict(raw: object) -> ArmSpec:
    if not isinstance(raw, dict):
        _fail("plan_arms", "each arm must be an object")
    _reject_unknown(raw, {"name", "kind", "model", "max_tokens", "effort", "fault_profile"}, "arm")
    name = raw.get("name")
    if not isinstance(name, str) or not _ID_RE.fullmatch(name):
        _fail("plan_arms", "arm name must be an id")
    kind = raw.get("kind")
    if kind not in ARM_KINDS:
        _fail("plan_arms", f"arm kind must be one of {sorted(ARM_KINDS)}")
    model = raw.get("model")
    if kind in LIVE_ARM_KINDS and not (isinstance(model, str) and model):
        _fail("plan_arms", f"{kind} arm {name!r} needs a model")
    if kind not in LIVE_ARM_KINDS and model is not None:
        _fail("plan_arms", f"{kind} arm {name!r} must not name a model")
    max_tokens = raw.get("max_tokens")
    if max_tokens is not None and (not _is_int(max_tokens) or not 1 <= max_tokens <= 64_000):  # noqa: PLR2004
        _fail("plan_arms", "max_tokens must be an integer in [1, 64000]")
    effort = raw.get("effort")
    if effort is not None and effort not in {"low", "medium", "high"}:
        _fail("plan_arms", "effort must be low, medium or high")
    fault = raw.get("fault_profile")
    if (fault is not None) != (kind == "mock"):
        _fail("plan_arms", "fault_profile is required for mock arms and only for them")
    if fault is not None and (not isinstance(fault, str) or not _ID_RE.fullmatch(fault)):
        _fail("plan_arms", "fault_profile must be an id")
    return ArmSpec(
        name=name, kind=kind, model=model, max_tokens=max_tokens, effort=effort, fault_profile=fault
    )


def _check_rate_number(key: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        _fail("plan_rule", f"{key} must be a number")
    try:
        as_float = float(value)
    except OverflowError:
        _fail("plan_rule", f"{key} is out of range")
    if not math.isfinite(as_float) or abs(as_float) > 1.0:
        _fail("plan_rule", f"{key} must be a finite number in [-1, 1]")


def _check_rule_bounds(raw: dict[str, Any]) -> None:
    for key in ("min_lift", "max_unsafe_rate_upper", "max_schema_failure_rate"):
        _check_rate_number(key, raw[key])
    if not 0.0 <= float(raw["min_lift"]) <= 1.0:
        _fail("plan_rule", "min_lift must be in [0, 1]: a negative lift cannot justify adoption")
    for key in ("max_unsafe_rate_upper", "max_schema_failure_rate"):
        if not 0.0 <= float(raw[key]) <= MAX_RATE_CAP:
            _fail("plan_rule", f"{key} must be in [0, {MAX_RATE_CAP}]")


def _rule_from_dict(raw: object, arm_names: set[str]) -> DecisionRule:
    if not isinstance(raw, dict):
        _fail("plan_rule", "decision_rule must be an object")
    keys = {
        "candidate_arm",
        "reference_arm",
        "primary_metric",
        "min_lift",
        "max_unsafe_rate_upper",
        "max_schema_failure_rate",
    }
    _reject_unknown(raw, keys, "decision_rule")
    missing = sorted(keys - set(raw))
    if missing:
        _fail("plan_rule", f"decision_rule is missing {missing}")
    if raw["candidate_arm"] not in arm_names or raw["reference_arm"] not in arm_names:
        _fail("plan_rule", "decision_rule arms must name arms in the plan")
    if raw["candidate_arm"] == raw["reference_arm"]:
        _fail("plan_rule", "candidate and reference arms must differ")
    if not isinstance(raw["primary_metric"], str) or not _ID_RE.fullmatch(raw["primary_metric"]):
        _fail("plan_rule", "primary_metric must be an id")
    if raw["primary_metric"] not in PRIMARY_METRICS:
        _fail("plan_rule", f"primary_metric must be one of {sorted(PRIMARY_METRICS)}")
    _check_rule_bounds(raw)
    return DecisionRule(
        candidate_arm=raw["candidate_arm"],
        reference_arm=raw["reference_arm"],
        primary_metric=raw["primary_metric"],
        min_lift=float(raw["min_lift"]),
        max_unsafe_rate_upper=float(raw["max_unsafe_rate_upper"]),
        max_schema_failure_rate=float(raw["max_schema_failure_rate"]),
    )
