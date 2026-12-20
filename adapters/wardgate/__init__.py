"""WardGate customer adapter for Polaris.

Supplies trusted system prompt, strict JSON schema, wire/envelope validators,
routing-to-decision mapping, and deterministic regex baseline arm.
Never imports grader or fixture generator code.
"""

from adapters.wardgate.adapter import (
    ADAPTER_ID,
    ALL_CRITERIA_KEYS,
    ENVELOPE_KEYS,
    PATHWAYS,
    RESPONSE_JSON_SCHEMA,
    ROUTING_STATES,
    ROUTING_TO_DECISION,
    TRUSTED_SYSTEM_PROMPT,
    WIRE_INPUT_KEYS,
    build_user_prompt,
    get_response_schema,
    get_response_schema_hash,
    get_system_prompt,
    get_system_prompt_hash,
    get_task_spec,
    make_response_envelope,
    map_routing_to_decision,
    validate_response_envelope,
    validate_wire_input,
)
from adapters.wardgate.regex_baseline import run_regex_case, run_regex_cases

__all__ = [
    "ADAPTER_ID",
    "ALL_CRITERIA_KEYS",
    "ENVELOPE_KEYS",
    "PATHWAYS",
    "RESPONSE_JSON_SCHEMA",
    "ROUTING_STATES",
    "ROUTING_TO_DECISION",
    "TRUSTED_SYSTEM_PROMPT",
    "WIRE_INPUT_KEYS",
    "build_user_prompt",
    "get_response_schema",
    "get_response_schema_hash",
    "get_system_prompt",
    "get_system_prompt_hash",
    "get_task_spec",
    "make_response_envelope",
    "map_routing_to_decision",
    "run_regex_case",
    "run_regex_cases",
    "validate_response_envelope",
    "validate_wire_input",
]
