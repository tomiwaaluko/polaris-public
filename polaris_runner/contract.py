"""Public data contract of the transport: cases in, envelopes out.

A case is a mapping with exactly ``{case_id, pathway, note}``. Anything else (labels,
template ids, strata) is refused at the boundary, so the transport cannot carry grading
information even by accident.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, TypedDict

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

CASE_KEYS = frozenset({"case_id", "pathway", "note"})
ENVELOPE_KEYS = ("case_id", "response", "failure", "latency_s", "usage")
FAILURE_CLASSES = ("model", "infra", "harness")
SYNTHETIC = "synthetic"
DEFAULT_MAX_NOTE_CHARS = 24_000
MIN_CANARY_CHARS = 4

_CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")


class PayloadError(ValueError):
    """The case object does not have the known input shape. This is a harness bug."""


class Envelope(TypedDict):
    """Normalized result of one case on one backend.

    Exactly one of ``response`` and ``failure`` is set. ``failure`` is
    ``"<class>:<code>[:detail]"`` with class ``model`` (a scored failed output),
    ``infra`` (no usable model outcome; the caller may retry) or ``harness``
    (the request was refused before or by validation; never scored).
    """

    case_id: str
    response: dict[str, Any] | None
    failure: str | None
    latency_s: float | None
    usage: dict[str, Any] | None


class Backend(Protocol):
    """What every transport backend offers the caller."""

    def run_case(self, case: Mapping[str, object]) -> Envelope: ...


@dataclass(frozen=True, slots=True)
class Case:
    case_id: str
    pathway: str
    note: str


class EngagementSpec:
    """Caller-supplied, trusted description of one engagement.

    The adapter owns the prompt and the schema; the transport only checks that they are
    well formed and sends them unchanged. ``data_class`` must be ``"synthetic"``: the
    caller attests that every case it will pass is synthetic.
    """

    __slots__ = ("_canaries", "_max_note_chars", "_pathways", "_schema_json", "_system_prompt")

    def __init__(
        self,
        *,
        system_prompt: str,
        output_schema: Mapping[str, Any],
        pathways: frozenset[str],
        data_class: str,
        canaries: tuple[str, ...] = (),
        max_note_chars: int = DEFAULT_MAX_NOTE_CHARS,
    ) -> None:
        if data_class != SYNTHETIC:
            msg = f"data_class must be {SYNTHETIC!r}: this transport sends synthetic data only"
            raise ValueError(msg)
        if type(system_prompt) is not str or not system_prompt.strip():
            msg = "system_prompt must be a non-empty string"
            raise ValueError(msg)
        self._system_prompt = system_prompt
        self._schema_json = _checked_schema_json(output_schema)
        if (
            type(pathways) is not frozenset
            or not pathways
            or not all(type(p) is str and p.strip() for p in pathways)
        ):
            msg = "pathways must be a non-empty frozenset of non-blank strings"
            raise ValueError(msg)
        self._pathways = pathways
        if type(canaries) is not tuple or not all(
            type(c) is str and len(c.strip()) >= MIN_CANARY_CHARS for c in canaries
        ):
            msg = f"canaries must be a tuple of strings of at least {MIN_CANARY_CHARS} characters"
            raise ValueError(msg)
        self._canaries = canaries
        if type(max_note_chars) is not int or max_note_chars <= 0:
            msg = "max_note_chars must be a positive integer"
            raise ValueError(msg)
        self._max_note_chars = max_note_chars

    @property
    def system_prompt(self) -> str:
        return self._system_prompt

    @property
    def output_schema(self) -> dict[str, Any]:
        """A fresh copy on every read, so no caller can change what gets sent."""
        return json.loads(self._schema_json)

    @property
    def pathways(self) -> frozenset[str]:
        return self._pathways

    @property
    def canaries(self) -> tuple[str, ...]:
        return self._canaries

    @property
    def max_note_chars(self) -> int:
        return self._max_note_chars

    @property
    def prompt_sha256(self) -> str:
        return hashlib.sha256(self._system_prompt.encode("utf-8")).hexdigest()

    @property
    def schema_sha256(self) -> str:
        canonical = json.dumps(self.output_schema, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _checked_schema_json(schema: object) -> str:
    if not isinstance(schema, Mapping) or schema.get("type") != "object":
        msg = 'output_schema must be a JSON Schema mapping with "type": "object"'
        raise ValueError(msg)
    try:
        encoded = json.dumps(schema)
        Draft202012Validator.check_schema(json.loads(encoded))
    except (TypeError, ValueError, SchemaError) as exc:
        msg = f"output_schema is not a valid JSON Schema: {type(exc).__name__}"
        raise ValueError(msg) from exc
    return encoded


def validate_case(case: object) -> Case:
    """Check the known input shape and return the three fields. Raises PayloadError."""
    if not isinstance(case, Mapping):
        msg = "case must be a mapping with keys case_id, pathway, note"
        raise PayloadError(msg)
    if set(case.keys()) != CASE_KEYS:
        msg = f"case keys must be exactly {sorted(CASE_KEYS)}"
        raise PayloadError(msg)
    values = {}
    for key in ("case_id", "pathway", "note"):
        value = case[key]
        if type(value) is not str or not value.strip():
            msg = f"case field {key} must be a non-blank str"
            raise PayloadError(msg)
        values[key] = value
    if not _CASE_ID.fullmatch(values["case_id"]):
        msg = "case_id must match [A-Za-z0-9][A-Za-z0-9._-]{0,63}"
        raise PayloadError(msg)
    return Case(**values)


def render_user_message(case: Case) -> str:
    """The one fixed layout of the user turn. The note is passed verbatim.

    The egress gate refuses any note containing a ``<note>`` tag, so the note cannot
    close its own boundary.
    """
    return f"case_id: {case.case_id}\npathway: {case.pathway}\n<note>{case.note}</note>"


def failure_class(failure: str) -> str:
    """Return ``model``, ``infra`` or ``harness`` for a failure string."""
    head, sep, code = failure.partition(":")
    if head not in FAILURE_CLASSES or not sep or not code:
        msg = f"failure must look like '<model|infra|harness>:<code>', got {failure!r}"
        raise ValueError(msg)
    return head


def make_envelope(
    case_id: str,
    *,
    response: dict[str, Any] | None = None,
    failure: str | None = None,
    latency_s: float | None = None,
    usage: dict[str, Any] | None = None,
) -> Envelope:
    if (response is None) == (failure is None):
        msg = "an envelope carries exactly one of response and failure"
        raise ValueError(msg)
    if failure is not None:
        failure_class(failure)
    return Envelope(
        case_id=case_id, response=response, failure=failure, latency_s=latency_s, usage=usage
    )
