"""The engagement state machine. The transition table is the only authority on order."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class State(StrEnum):
    DISCOVERY = "DISCOVERY"
    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    FROZEN = "FROZEN"
    EXECUTING = "EXECUTING"
    SCORED = "SCORED"
    MEMO = "MEMO"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class Transition:
    """States a tool may be called from, and states it may leave the engagement in."""

    allowed_from: frozenset[State | None]  # None means "no engagement yet"
    moves_to: frozenset[State]


def _t(allowed_from: set[State | None], moves_to: set[State]) -> Transition:
    return Transition(frozenset(allowed_from), frozenset(moves_to))


# Mirrors "Advisor tools" in docs/v2/implementation-plan.md. Two outcomes keep the
# state: a dataset that fails validation stays DRAFT, and a partial run stays EXECUTING.
TRANSITIONS: Mapping[str, Transition] = {
    "create_engagement": _t({None, State.DISCOVERY}, {State.DISCOVERY}),
    "design_evaluation": _t({State.DISCOVERY, State.DRAFT}, {State.DRAFT}),
    "estimate_cost": _t({State.DRAFT, State.VALIDATED}, {State.DRAFT, State.VALIDATED}),
    "validate_dataset": _t({State.DRAFT}, {State.VALIDATED}),
    "freeze_evaluation": _t({State.VALIDATED}, {State.FROZEN, State.BLOCKED}),
    "run_evaluation": _t(
        {State.FROZEN, State.EXECUTING}, {State.EXECUTING, State.SCORED, State.FAILED}
    ),
    "diagnose_failures": _t({State.SCORED}, {State.SCORED}),
    "generate_memo": _t({State.SCORED}, {State.MEMO}),
}
TOOL_NAMES: tuple[str, ...] = tuple(TRANSITIONS)


def is_legal(tool: str, state: State | None) -> bool:
    return state in TRANSITIONS[tool].allowed_from


def next_tools(state: State | None) -> list[str]:
    """Tools that are legal from ``state``, in workflow order."""
    return [tool for tool in TOOL_NAMES if is_legal(tool, state)]
