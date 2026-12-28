"""JSON Schemas and descriptions of the eight tools: the only surface a model can touch.

The same schemas validate offline scripts and are advertised to the live model. Every
object is closed (``additionalProperties: false``) and every string and list is bounded.
The ``plan`` object is the one exception: ``EvalPlan.from_dict`` is its validator.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MAX_TEXT = 4000
MAX_ITEMS = 20
ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
USD_PATTERN = r"^[0-9]{1,9}(\.[0-9]{1,6})?$"

TEXT: dict[str, Any] = {"type": "string", "minLength": 1, "maxLength": MAX_TEXT}
_SHORT: dict[str, Any] = {"type": "string", "minLength": 1, "maxLength": 200}
_ID: dict[str, Any] = {"type": "string", "pattern": ID_PATTERN}


def _object(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": list(properties) if required is None else required,
    }


def _nullable(kind: str, **limits: float) -> dict[str, Any]:
    return {"type": [kind, "null"], **limits}


def _list(items: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": items, "maxItems": MAX_ITEMS}


_CREATE = _object(
    {
        "schema": {"const": "polaris.discovery/v1"},
        "engagement_id": _ID,
        "customer": _object({"name": _SHORT, "synthetic": {"const": True}}),
        "workload": _object(
            {
                "summary": TEXT,
                "workload_id": {"type": ["string", "null"], "pattern": ID_PATTERN},
                "volume_per_month": _nullable("integer", minimum=0, maximum=10**12),
                "current_process": TEXT,
            },
            ["summary", "current_process"],
        ),
        "incumbent": _object(
            {
                "description": TEXT,
                "error_rate": _nullable("number", minimum=0, maximum=1),
                "cost_per_case_usd": _nullable("number", minimum=0, maximum=10**9),
            },
            ["description"],
        ),
        "constraints": _object(
            {
                "data_class": {"const": "synthetic"},
                "max_budget_usd": {"type": "string", "pattern": USD_PATTERN},
                "latency_p95_s": _nullable("number", minimum=0, maximum=10**6),
                "deployment": {"type": ["string", "null"], "maxLength": MAX_TEXT},
            },
            ["data_class", "max_budget_usd"],
        ),
        # At least one, as the customer-discovery Skill schema requires: a brief with no
        # success criterion cannot be turned into a decision rule.
        "success_criteria": {
            **_list(_object({"metric": _SHORT, "target": _SHORT, "rationale": TEXT})),
            "minItems": 1,
        },
        "unknowns": _list(_object({"question": TEXT, "assumption": TEXT, "impact": TEXT})),
        "risks": _list(TEXT),
        "simulated": {"const": True},
    },
    ["engagement_id", "customer", "workload", "incumbent", "constraints", "success_criteria"],
)

_DESIGN = _object(
    {
        "plan": {
            "type": "object",
            "description": (
                "Keys: engagement_id, workload, split (dev|confirm), arms, metrics, "
                "decision_rule, budget_usd (decimal string), max_cases, seed, assumptions. "
                "Each arm: name, kind (baseline|mock|claude|local), and model for live kinds "
                "or fault_profile for mock. decision_rule: candidate_arm, reference_arm, "
                "primary_metric, min_lift, max_unsafe_rate_upper, max_schema_failure_rate."
            ),
        },
        "families": {
            "type": "integer",
            "minimum": 1,
            "maximum": 10_000,
            "description": "Independent case families expected in the sample, if known.",
        },
        "metric_definitions": _list(_object({"id": _ID, "definition": TEXT, "denominator": TEXT})),
        "sizing_reasoning": TEXT,
        "assumptions": _list(TEXT),
    },
    ["plan"],
)

_NO_ARGUMENTS = _object({})

INPUT_SCHEMAS: Mapping[str, dict[str, Any]] = {
    "create_engagement": _CREATE,
    "design_evaluation": _DESIGN,
    "estimate_cost": _NO_ARGUMENTS,
    "validate_dataset": _NO_ARGUMENTS,
    "freeze_evaluation": _NO_ARGUMENTS,
    "run_evaluation": _object(
        {
            "accept_partial": {
                "type": "boolean",
                "description": "Score a run that cannot be completed instead of resuming it.",
            }
        },
        [],
    ),
    "diagnose_failures": _NO_ARGUMENTS,
    "generate_memo": _object({"explanation": TEXT}, []),
}

DESCRIPTIONS: Mapping[str, str] = {
    "create_engagement": "Record the discovery brief of a simulated customer engagement.",
    "design_evaluation": "Validate a draft evaluation plan and compute its config hash preview.",
    "estimate_cost": "Upper-bound cost of the current plan and what the spend policy would say.",
    "validate_dataset": "Check the dataset of the drafted plan. Never returns labels.",
    "freeze_evaluation": "Freeze the validated plan for good and apply the spend policy to it.",
    "run_evaluation": "Execute the frozen plan, or resume it. Takes no plan.",
    "diagnose_failures": "Aggregate failure analysis of the scored run.",
    "generate_memo": "Apply the frozen decision rule. Text you pass is labelled as narrative.",
}

# Arguments that would restate part of a plan. Once a plan is frozen they are refused as
# tampering rather than as a typo.
PLAN_ARGUMENTS = frozenset(
    {
        "plan",
        "decision_rule",
        "threshold",
        "thresholds",
        "budget",
        "budget_usd",
        "arms",
        "metrics",
        "seed",
        "max_cases",
        "split",
        "workload",
        "primary_metric",
        "min_lift",
        "max_unsafe_rate_upper",
        "max_schema_failure_rate",
        "candidate_arm",
        "reference_arm",
    }
)
