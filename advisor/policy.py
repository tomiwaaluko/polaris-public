"""Deterministic spend policy for unattended runs on synthetic data.

The only inputs are the validated plan, the pipeline's own cost estimate, operator
configuration and which environment variable *names* exist. Nothing a model writes is an
input, so no model text can raise the cap, extend the allowlist or grant approval. An
``Authorization`` from here has ``source="policy"`` and is never a human approval.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Container, Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from evalkit.plan import EvalPlan
from evalkit.service import Authorization

DEFAULT_MODEL = "claude-haiku-5-5"
ZERO = Decimal(0)


class ConfigError(ValueError):
    """The operator configuration is not usable."""


def parse_usd(value: object) -> Decimal | None:
    """A finite, non-negative amount from a decimal string, or None."""
    if not isinstance(value, str):
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


@dataclass(frozen=True)
class OperatorConfig:
    """Set by the operator through ``advisor.toml`` or CLI flags; never by a tool call.

    ``live_cap_usd`` limits one engagement: Advisor sessions plus live arms together.
    ``session_budget_usd`` is the part one live Advisor session may use. Left unset it is
    the whole cap, which leaves nothing for live arms until the operator splits it.
    """

    live_cap_usd: Decimal = ZERO
    session_budget_usd: Decimal | None = None
    model_allowlist: tuple[str, ...] = (DEFAULT_MODEL,)
    credential_env: tuple[str, ...] = ("ANTHROPIC_API_KEY",)
    ledger_path: Path | None = None

    @property
    def session_budget(self) -> Decimal:
        return self.live_cap_usd if self.session_budget_usd is None else self.session_budget_usd


def _usd_setting(name: str, value: object) -> Decimal:
    amount = parse_usd(value)
    if amount is None:
        msg = f'{name} must be a non-negative decimal string such as "0" or "2.50"'
        raise ConfigError(msg)
    return amount


def _names_setting(name: str, value: object) -> tuple[str, ...]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(v, str) and v.strip() for v in value)
    ):
        msg = f"{name} must be a non-empty list of names"
        raise ConfigError(msg)
    return tuple(value)


def _read_policy_table(path: Path) -> dict[str, Any]:
    try:
        document = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        msg = f"cannot read operator config: {type(exc).__name__}"
        raise ConfigError(msg) from exc
    table = document.pop("policy", {})
    if document or not isinstance(table, dict):
        msg = "operator config must contain only a [policy] table"
        raise ConfigError(msg)
    return table


def load_config(
    path: Path | None,
    *,
    live_cap_usd: str | None = None,
    session_budget_usd: str | None = None,
) -> OperatorConfig:
    """Read ``[policy]`` from a TOML file, then apply CLI overrides. Unknown keys fail."""
    raw = {} if path is None else _read_policy_table(path)
    if live_cap_usd is not None:
        raw["live_cap_usd"] = live_cap_usd
    if session_budget_usd is not None:
        raw["session_budget_usd"] = session_budget_usd
    config = OperatorConfig()
    for key, value in raw.items():
        if key == "live_cap_usd":
            config = replace(config, live_cap_usd=_usd_setting(key, value))
        elif key == "session_budget_usd":
            config = replace(config, session_budget_usd=_usd_setting(key, value))
        elif key == "model_allowlist":
            config = replace(config, model_allowlist=_names_setting(key, value))
        elif key == "credential_env":
            config = replace(config, credential_env=_names_setting(key, value))
        elif key == "ledger_path" and isinstance(value, str) and value:
            config = replace(config, ledger_path=Path(value))
        else:
            msg = f"unknown or invalid policy setting {key!r}"
            raise ConfigError(msg)
    return config


def _missing_credentials(config: OperatorConfig, env_names: Container[str]) -> list[str]:
    # Membership only: a Container gives no way to read a value.
    return [
        f"credential variable {n} is not set" for n in config.credential_env if n not in env_names
    ]


def _authorization(config: OperatorConfig, budget: Decimal, problems: list[str]) -> Authorization:
    return Authorization(
        live_allowed=not problems,
        budget_usd=ZERO if problems else budget,
        source="policy",
        reason="; ".join(problems) or "unattended synthetic policy: all checks passed",
        ledger_path=config.ledger_path,
    )


def authorize_plan(
    plan: EvalPlan,
    *,
    estimate: Mapping[str, Any],
    data_classes: Iterable[object],
    config: OperatorConfig,
    committed_usd: Decimal = ZERO,
    env_names: Container[str] = os.environ,
) -> Authorization:
    """Decide whether the plan's live arms may run. A plan without live arms spends nothing."""
    if not plan.live_arms:
        return Authorization(
            live_allowed=False,
            budget_usd=ZERO,
            source="policy",
            reason="offline plan: no live arms",
            ledger_path=config.ledger_path,
        )
    problems: list[str] = []
    if any(dc != "synthetic" for dc in data_classes):
        problems.append("data class is not synthetic")
    problems.extend(
        f"model of arm {arm.name} is not in the operator allowlist"
        for arm in plan.live_arms
        if arm.model not in config.model_allowlist
    )
    if config.live_cap_usd <= 0:
        problems.append("operator live cap is 0")
    limit = min(Decimal(plan.budget_usd), max(ZERO, config.live_cap_usd - committed_usd))
    upper = parse_usd(estimate.get("total_usd_upper"))
    if upper is None:
        problems.append("cost estimate has no usable upper bound")
    elif upper > limit:
        problems.append(f"estimated upper bound {upper} USD exceeds the limit of {limit} USD")
    problems.extend(_missing_credentials(config, env_names))
    return _authorization(config, limit, problems)


def authorize_session(
    model: str,
    *,
    config: OperatorConfig,
    committed_usd: Decimal = ZERO,
    env_names: Container[str] = os.environ,
) -> Authorization:
    """Decide whether one live Advisor session (the model that picks tools) may start."""
    problems: list[str] = []
    budget = config.session_budget
    if config.live_cap_usd <= 0:
        problems.append("operator live cap is 0")
    elif budget <= 0:
        problems.append("operator session budget is 0")
    elif committed_usd + budget > config.live_cap_usd:
        problems.append(
            f"session budget {budget} USD plus {committed_usd} USD already committed "
            f"exceeds the cap of {config.live_cap_usd} USD"
        )
    if model not in config.model_allowlist:
        problems.append("Advisor model is not in the operator allowlist")
    problems.extend(_missing_credentials(config, env_names))
    return _authorization(config, budget, problems)
