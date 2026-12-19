"""Payload boundary: case shape, engagement spec, user-message rendering, envelopes."""

from __future__ import annotations

from collections import OrderedDict
from typing import Any

import pytest
from test_runner_support import SCHEMA, make_case, make_spec

from polaris_runner import (
    ENVELOPE_KEYS,
    EngagementSpec,
    PayloadError,
    failure_class,
    make_envelope,
    render_user_message,
    validate_case,
)

# --- case shape -------------------------------------------------------------------------


def test_valid_case_is_accepted_and_returned_as_plain_strings():
    case = validate_case(make_case())
    assert (case.case_id, case.pathway) == ("dev-0001", "LUMBAR_MRI")
    assert case.note.startswith("Patient <PERSON>")


def test_any_mapping_type_is_accepted():
    assert validate_case(OrderedDict(make_case())).case_id == "dev-0001"


@pytest.mark.parametrize("missing", ["case_id", "pathway", "note"])
def test_missing_key_is_rejected(missing: str):
    case = make_case()
    del case[missing]
    with pytest.raises(PayloadError, match="keys"):
        validate_case(case)


@pytest.mark.parametrize("extra", ["label", "expected", "generating_unit_id", "stratum", "x"])
def test_extra_key_is_rejected_so_labels_cannot_ride_along(extra: str):
    with pytest.raises(PayloadError, match="keys"):
        validate_case(make_case(**{extra: "approve"}))


@pytest.mark.parametrize("bad", [None, 7, b"bytes", ["a"], {"nested": "x"}])
@pytest.mark.parametrize("field", ["case_id", "pathway", "note"])
def test_non_string_values_are_rejected(field: str, bad: Any):
    with pytest.raises(PayloadError, match=field):
        validate_case(make_case(**{field: bad}))


def test_str_subclass_is_rejected():
    class Sneaky(str):
        __slots__ = ()

    with pytest.raises(PayloadError, match="note"):
        validate_case(make_case(note=Sneaky("hello")))


@pytest.mark.parametrize("bad", ["a list", ("t",), None, 3, "string"])
def test_non_mapping_case_is_rejected(bad: Any):
    with pytest.raises(PayloadError, match="mapping"):
        validate_case(bad)


@pytest.mark.parametrize(
    "case_id",
    ["", " ", "has space", "a/b", "../x", "a\nb", "x" * 65, "-leading", "ünï", "a;b"],
)
def test_malformed_case_id_is_rejected(case_id: str):
    with pytest.raises(PayloadError, match="case_id"):
        validate_case(make_case(case_id=case_id))


@pytest.mark.parametrize("case_id", ["a", "dev-0001", "heldout_12.v2", "X" * 64])
def test_wellformed_case_id_is_accepted(case_id: str):
    assert validate_case(make_case(case_id=case_id)).case_id == case_id


@pytest.mark.parametrize("field", ["pathway", "note"])
def test_blank_values_are_rejected(field: str):
    with pytest.raises(PayloadError, match=field):
        validate_case(make_case(**{field: "  \n "}))


# --- engagement spec --------------------------------------------------------------------


def test_spec_requires_synthetic_attestation():
    with pytest.raises(ValueError, match="synthetic"):
        make_spec(data_class="real")


@pytest.mark.parametrize("prompt", ["", "   ", None, 5])
def test_spec_requires_non_empty_prompt(prompt: Any):
    with pytest.raises(ValueError, match="system_prompt"):
        make_spec(system_prompt=prompt)


@pytest.mark.parametrize(
    "schema",
    [None, "x", [], {}, {"type": "array"}, {"type": "object", "properties": {"a": {"type": 7}}}],
)
def test_spec_requires_a_valid_object_schema(schema: Any):
    with pytest.raises(ValueError, match="output_schema"):
        make_spec(output_schema=schema)


@pytest.mark.parametrize("pathways", [frozenset(), {"LUMBAR_MRI"}, frozenset({""}), frozenset({1})])
def test_spec_requires_a_frozenset_of_pathway_names(pathways: Any):
    with pytest.raises(ValueError, match="pathways"):
        make_spec(pathways=pathways)


@pytest.mark.parametrize("canaries", [("",), ("ab",), ["x"], ("ok-canary", 5)])
def test_spec_rejects_unusable_canaries(canaries: Any):
    with pytest.raises(ValueError, match="canaries"):
        make_spec(canaries=canaries)


def test_spec_copies_the_schema_so_later_mutation_cannot_change_requests():
    schema = {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "required": ["a"],
        "additionalProperties": False,
    }
    spec = make_spec(output_schema=schema)
    before = spec.schema_sha256
    schema["properties"]["b"] = {"type": "string"}
    assert "b" not in spec.output_schema["properties"]
    assert spec.schema_sha256 == before


def test_spec_hashes_are_stable_and_distinguish_content():
    a, b = make_spec(), make_spec()
    assert a.prompt_sha256 == b.prompt_sha256
    assert a.schema_sha256 == b.schema_sha256
    assert len(a.prompt_sha256) == 64
    assert make_spec(system_prompt="other prompt").prompt_sha256 != a.prompt_sha256
    assert isinstance(a, EngagementSpec)
    assert a.output_schema == SCHEMA


# --- user message rendering --------------------------------------------------------------


def test_user_message_contains_the_note_verbatim_inside_the_boundary():
    note = 'Line one.\nLine "two" with {braces} and \\ backslash.'
    text = render_user_message(validate_case(make_case(note=note)))
    assert text == (
        "case_id: dev-0001\n"
        "pathway: LUMBAR_MRI\n"
        "<note>"
        'Line one.\nLine "two" with {braces} and \\ backslash.'
        "</note>"
    )


def test_rendering_is_deterministic():
    case = validate_case(make_case())
    assert render_user_message(case) == render_user_message(case)


# --- envelopes ---------------------------------------------------------------------------


def test_envelope_has_exactly_the_public_keys():
    env = make_envelope("c1", response={"a": 1}, latency_s=0.5, usage={"input_tokens": 1})
    assert tuple(env) == ENVELOPE_KEYS == ("case_id", "response", "failure", "latency_s", "usage")
    assert env["failure"] is None


def test_envelope_requires_exactly_one_of_response_or_failure():
    with pytest.raises(ValueError, match="exactly one"):
        make_envelope("c1", response={"a": 1}, failure="model:refusal")
    with pytest.raises(ValueError, match="exactly one"):
        make_envelope("c1")


def test_failure_envelope_carries_no_response():
    env = make_envelope("c1", failure="model:refusal", latency_s=1.25)
    assert env == {
        "case_id": "c1",
        "response": None,
        "failure": "model:refusal",
        "latency_s": 1.25,
        "usage": None,
    }


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        ("model:refusal", "model"),
        ("model:unexpected_stop_reason:pause_turn", "model"),
        ("infra:timeout", "infra"),
        ("harness:egress_rejected:ssn", "harness"),
    ],
)
def test_failure_class_reads_the_prefix(failure: str, expected: str):
    assert failure_class(failure) == expected


@pytest.mark.parametrize("failure", ["", "refusal", "other:thing", "model"])
def test_failure_class_rejects_unknown_prefixes(failure: str):
    with pytest.raises(ValueError, match="failure"):
        failure_class(failure)


def test_envelope_rejects_a_failure_outside_the_taxonomy():
    with pytest.raises(ValueError, match="failure"):
        make_envelope("c1", failure="something went wrong")
