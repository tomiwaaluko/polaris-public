"""Claude backend on the official Anthropic SDK (API version 2026-10-21).

Every paid request is reserved in the spend ledger before it is sent and settled from
the response's usage fields afterwards. The SDK's automatic retries are off: one call
here is one HTTP attempt, so one reservation can never cover two billed requests.
Retrying infrastructure failures is the caller's decision.

Credentials: the SDK reads ``ANTHROPIC_API_KEY`` from the process environment. Inject
it there (for example ``uv run --env-file`` or the shell); this package never reads a
``.env`` file and never accepts a key as an argument.
"""

from __future__ import annotations

import json
import secrets
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import anthropic
from jsonschema import Draft202012Validator
from jsonschema.protocols import Validator

from polaris_runner.contract import (
    Case,
    EngagementSpec,
    Envelope,
    PayloadError,
    make_envelope,
    render_user_message,
    validate_case,
)
from polaris_runner.egress import egress_rejection
from polaris_runner.ledger import LedgerError, Reservation, SpendLedger
from polaris_runner.pricing import (
    CACHE_MODES,
    PICO_PER_USD,
    PRICE_SNAPSHOT_DATE,
    PRICES,
    UnknownUsageError,
    UsageCounts,
    cost_picousd,
    usage_counts,
    worst_case_picousd,
)

DEFAULT_MODEL = "claude-haiku-5-5"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
MAX_OUTPUT_TOKENS = 128_000
MAX_BATCH_REQUESTS = 100_000
# Allowance for message framing and the structured-output instructions the API adds.
FRAMING_OVERHEAD_TOKENS = 2048
# Statuses where the API answered that it did not run the request. Anything else
# (408, 409, 5xx, 529) may have reached a model, so its reserve is kept.
DEFINITE_REJECTION_STATUSES = frozenset({400, 401, 402, 403, 404, 413, 422, 429})
_COUNT_TOKENS_KEYS = ("model", "system", "messages", "output_config", "thinking")


class EgressRejectedError(ValueError):
    """The egress gate refused the case. ``code`` names the check, never the text."""

    def __init__(self, code: str) -> None:
        super().__init__(f"egress gate rejected the case: {code}")
        self.code = code


class AmbiguousSubmissionError(RuntimeError):
    """A batch may or may not have been created. Its reserve and manifest are kept.

    Find the batch (Console, or ``client.messages.batches.list()``) and call
    ``adopt_batch(submission_id, batch_id)``; if it was never created, settle the
    reservation at zero with that evidence.
    """

    def __init__(self, submission_id: str, failure: str) -> None:
        super().__init__(f"batch submission {submission_id} is unresolved: {failure}")
        self.submission_id = submission_id
        self.failure = failure


class SubmissionRejectedError(RuntimeError):
    """The API refused to create the batch. Nothing ran; the reserve was released."""

    def __init__(self, failure: str) -> None:
        super().__init__(f"batch submission was rejected: {failure}")
        self.failure = failure


class BatchMismatchError(RuntimeError):
    """Batch results do not match the stored manifest. Nothing was settled."""


@dataclass(frozen=True, slots=True)
class BatchSubmission:
    """What ``submit_batch`` did. ``submission_id`` is also the ledger reservation id.

    ``submission_id`` and ``batch_id`` are None when the gate rejected every case, in
    which case nothing was reserved or sent.
    """

    submission_id: str | None
    batch_id: str | None
    custom_ids: dict[str, str]
    rejected: list[Envelope]


@dataclass(frozen=True, slots=True)
class BatchOutcome:
    """State of a submitted batch. ``envelopes`` is None until processing has ended.

    ``cost_picousd`` is the settled total, or None when a result was missing or could
    not be priced, in which case the reserve is still held.
    """

    submission_id: str
    batch_id: str
    processing_status: str
    ended: bool
    envelopes: list[Envelope] | None
    cost_picousd: int | None


@dataclass(frozen=True, slots=True)
class ClaudeConfig:
    """One frozen Claude configuration.

    ``effort`` is sent as ``output_config.effort`` when set. ``thinking="adaptive"``
    sends ``thinking={"type": "adaptive"}``; ``None`` leaves the model's default, which
    is adaptive thinking on Haiku 5.5, Sonnet 5.5 and Opus 5.5. Disabling thinking is
    not offered because Opus 5.5 rejects it, which would break a shared baseline.

    ``cache`` puts a cache breakpoint on the system prompt: ``"5m"``, ``"1h"`` or
    ``"off"``. ``input_token_bound`` is an optional caller-measured upper bound on
    prompt tokens per request (for example from ``count_tokens``); without it the
    reservation uses the prompt's UTF-8 byte length, which is never below its token
    count.
    """

    model: str = DEFAULT_MODEL
    max_tokens: int = 2048
    effort: str | None = None
    thinking: str | None = None
    cache: str = "off"
    timeout_s: float = 120.0
    input_token_bound: int | None = None

    def __post_init__(self) -> None:
        if self.model not in PRICES:
            msg = f"model must be one of {sorted(PRICES)}: no documented price for {self.model!r}"
            raise ValueError(msg)
        if type(self.max_tokens) is not int or not 0 < self.max_tokens <= MAX_OUTPUT_TOKENS:
            msg = f"max_tokens must be an integer from 1 to {MAX_OUTPUT_TOKENS}"
            raise ValueError(msg)
        if self.effort is not None and self.effort not in EFFORTS:
            msg = f"effort must be None or one of {EFFORTS}"
            raise ValueError(msg)
        if self.thinking is not None and self.thinking != "adaptive":
            msg = 'thinking must be None or "adaptive"'
            raise ValueError(msg)
        if self.cache not in CACHE_MODES:
            msg = f"cache must be one of {CACHE_MODES}"
            raise ValueError(msg)
        if isinstance(self.timeout_s, bool) or not isinstance(self.timeout_s, (int, float)):
            msg = "timeout_s must be a positive number of seconds"
            raise ValueError(msg)  # noqa: TRY004 - one error type for every bad setting
        if self.timeout_s <= 0:
            msg = "timeout_s must be a positive number of seconds"
            raise ValueError(msg)
        if self.input_token_bound is not None and (
            type(self.input_token_bound) is not int or self.input_token_bound <= 0
        ):
            msg = "input_token_bound must be None or a positive integer"
            raise ValueError(msg)


def make_client(*, timeout_s: float | None = None) -> anthropic.Anthropic:
    """An SDK client with automatic retries off. The key comes from the environment."""
    if timeout_s is None:
        return anthropic.Anthropic(max_retries=0)
    return anthropic.Anthropic(max_retries=0, timeout=timeout_s)


def build_request(spec: EngagementSpec, config: ClaudeConfig, case: Case) -> dict[str, Any]:
    """The Messages API parameters for one case.

    The same dictionary is used for a synchronous call, a batch entry and a token
    count. It carries no sampling parameters (API version 2026-10-21 rejects them) and
    no server-side fallback, which would swap the model under test.
    """
    system: str | list[dict[str, Any]] = spec.system_prompt
    if config.cache != "off":
        cache_control = {"type": "ephemeral"}
        if config.cache == "1h":
            cache_control["ttl"] = "1h"
        system = [{"type": "text", "text": spec.system_prompt, "cache_control": cache_control}]
    output_config: dict[str, Any] = {
        "format": {"type": "json_schema", "schema": spec.output_schema}
    }
    if config.effort is not None:
        output_config["effort"] = config.effort
    request: dict[str, Any] = {
        "model": config.model,
        "max_tokens": config.max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": render_user_message(case)}],
        "output_config": output_config,
    }
    if config.thinking is not None:
        request["thinking"] = {"type": config.thinking}
    return request


def interpret_message(
    message: object, validator: Validator
) -> tuple[dict[str, Any] | None, str | None, dict[str, int]]:
    """Turn a Message into ``(response, failure, block_counts)``.

    Only ``text`` blocks are read as the answer. ``thinking`` and ``redacted_thinking``
    blocks are counted and otherwise ignored. The stop reason is checked before any
    content is read, so a refusal or a truncated output is never parsed.
    """
    blocks = [b for b in (getattr(message, "content", None) or []) if hasattr(b, "type")]
    counts = dict(Counter(str(b.type) for b in blocks))
    stop = getattr(message, "stop_reason", None)
    named = {
        "refusal": "model:refusal",
        "max_tokens": "model:truncated",
        "model_context_window_exceeded": "model:context_window_exceeded",
    }
    if stop in named:
        return None, named[stop], counts
    if stop not in ("end_turn", "stop_sequence"):
        return None, f"model:unexpected_stop_reason:{'none' if stop is None else stop}", counts
    texts = [b.text for b in blocks if b.type == "text" and isinstance(b.text, str)]
    if not texts:
        return None, "model:no_text_output", counts
    try:
        parsed = json.loads("".join(texts))
    except ValueError:
        return None, "model:invalid_json", counts
    if not isinstance(parsed, dict) or not validator.is_valid(parsed):
        return None, "model:schema_violation", counts
    return parsed, None, counts


def priced_usage(message: object, model: str) -> UsageCounts:
    """Usage counts of a response that came from ``model``, or UnknownUsageError.

    A response served by any other model (only a dated snapshot of the same id is
    accepted) cannot be priced with the configured model's rates and does not belong
    to the arm under test, so it is treated as an unknown response.
    """
    served = getattr(message, "model", None)
    if not isinstance(served, str) or not (served == model or served.startswith(f"{model}-2")):
        msg = "response was not served by the configured model"
        raise UnknownUsageError(msg)
    return usage_counts(getattr(message, "usage", None))


def classify_api_error(exc: anthropic.APIError) -> tuple[str, bool]:
    """Return ``(failure, definitely_not_run)`` for an SDK error on a paid call."""
    if isinstance(exc, anthropic.APIStatusError):
        status = exc.status_code
        if status == 429:  # noqa: PLR2004
            return "infra:rate_limited", True
        if status in DEFINITE_REJECTION_STATUSES:
            return f"harness:request_rejected:{status}", True
        return f"infra:api_error:{status}", False
    if isinstance(exc, anthropic.APITimeoutError):
        return "infra:timeout", False
    if isinstance(exc, anthropic.APIConnectionError):
        return "infra:connection_error", False
    return "infra:unknown_response", False


def usage_report(
    message: object,
    counts: UsageCounts,
    cost: int,
    *,
    pricing: str,
    reservation_id: str,
    reserved_picousd: int | None,
    block_counts: Mapping[str, int],
) -> dict[str, Any]:
    """The envelope's ``usage`` for a response that was received and priced."""
    usage = getattr(message, "usage", None)
    details = getattr(usage, "output_tokens_details", None)
    return {
        "input_tokens": counts.input_tokens,
        "output_tokens": counts.output_tokens,
        "thinking_tokens": getattr(details, "thinking_tokens", None),
        "cache_creation_input_tokens": counts.cache_write_5m_tokens + counts.cache_write_1h_tokens,
        "cache_creation_5m_input_tokens": counts.cache_write_5m_tokens,
        "cache_creation_1h_input_tokens": counts.cache_write_1h_tokens,
        "cache_read_input_tokens": counts.cache_read_tokens,
        "service_tier": getattr(usage, "service_tier", None),
        "inference_geo": getattr(usage, "inference_geo", None),
        "pricing": pricing,
        "price_snapshot": PRICE_SNAPSHOT_DATE,
        "cost_picousd": cost,
        "cost_usd": cost / PICO_PER_USD,
        "reservation_id": reservation_id,
        "reserved_picousd": reserved_picousd,
        "reserve_overrun_picousd": (
            None if reserved_picousd is None else max(0, cost - reserved_picousd)
        ),
        "model": getattr(message, "model", None),
        "stop_reason": getattr(message, "stop_reason", None),
        "message_id": getattr(message, "id", None),
        "content_blocks": dict(block_counts),
    }


class ClaudeBackend:
    """Runs cases on Claude through the Messages API, one HTTP attempt per call."""

    def __init__(
        self,
        client: Any,  # noqa: ANN401 - anthropic.Anthropic, or a test double with its shape
        spec: EngagementSpec,
        ledger: SpendLedger,
        config: ClaudeConfig | None = None,
        *,
        clock: Callable[[], float] = time.perf_counter,
    ) -> None:
        if getattr(client, "max_retries", None) != 0:
            msg = "client must be built with max_retries=0: the ledger assumes one attempt per call"
            raise ValueError(msg)
        self._client = client
        self._spec = spec
        self._ledger = ledger
        self._config = config or ClaudeConfig()
        self._clock = clock
        self._validator = Draft202012Validator(spec.output_schema)

    # --- shared steps ----------------------------------------------------------------

    def _admit(self, case: Mapping[str, object]) -> tuple[Case, str | None]:
        checked = validate_case(case)
        return checked, egress_rejection(checked, self._spec)

    def input_token_bound(self, case: Case) -> int:
        """Upper bound on the prompt tokens of one request, used to size its reserve.

        Use the UTF-8 byte length of everything sent plus a framing allowance.
        A caller-provided bound can raise this floor.
        """
        conservative_bound = (
            len(self._spec.system_prompt.encode("utf-8"))
            + len(render_user_message(case).encode("utf-8"))
            + len(json.dumps(self._spec.output_schema).encode("utf-8"))
            + FRAMING_OVERHEAD_TOKENS
        )
        return max(conservative_bound, self._config.input_token_bound or 0)

    def _worst_case(self, case: Case, *, batch: bool) -> int:
        return worst_case_picousd(
            self._config.model,
            input_token_bound=self.input_token_bound(case),
            max_tokens=self._config.max_tokens,
            batch=batch,
            cache=self._config.cache,
        )

    # --- free endpoint ---------------------------------------------------------------

    def count_tokens(self, case: Mapping[str, object]) -> int:
        """Prompt tokens for one case from the free count_tokens endpoint.

        Not a paid call and not recorded in the ledger, but the case still has to pass
        the egress gate because its text leaves the process.
        """
        checked, rejection = self._admit(case)
        if rejection is not None:
            raise EgressRejectedError(rejection)
        request = build_request(self._spec, self._config, checked)
        result = self._client.messages.count_tokens(
            **{key: request[key] for key in _COUNT_TOKENS_KEYS if key in request}
        )
        tokens = getattr(result, "input_tokens", None)
        if type(tokens) is not int or tokens < 0:
            msg = "count_tokens response has no usable input_tokens"
            raise ValueError(msg)
        return tokens

    # --- synchronous Messages call -----------------------------------------------------

    def run_case(self, case: Mapping[str, object]) -> Envelope:
        """Send one case and return its envelope.

        Raises PayloadError for a malformed case and BudgetExceededError when the
        reservation would cross the cap; in both cases nothing is sent.
        """
        checked, rejection = self._admit(case)
        if rejection is not None:
            return make_envelope(checked.case_id, failure=f"harness:egress_rejected:{rejection}")
        request = build_request(self._spec, self._config, checked)
        reserved = self._worst_case(checked, batch=False)
        reservation_id = self._ledger.reserve(
            reserved, kind="sync", model=self._config.model, requests=[("sync", checked.case_id)]
        )

        def unresolved(failure: str, state: str) -> Envelope:
            return make_envelope(
                checked.case_id,
                failure=failure,
                usage={"reservation_id": reservation_id, "reservation_state": state},
            )

        start = self._clock()
        try:
            message = self._client.messages.create(**request, timeout=self._config.timeout_s)
        except anthropic.APIError as exc:
            failure, not_run = classify_api_error(exc)
            if not_run:
                self._ledger.release(reservation_id, failure)
                return unresolved(failure, "released")
            self._ledger.mark_ambiguous(reservation_id, failure)
            return unresolved(failure, "ambiguous")
        except Exception as exc:
            self._ledger.mark_ambiguous(reservation_id, f"unexpected:{type(exc).__name__}")
            raise
        try:
            counts = priced_usage(message, self._config.model)
        except UnknownUsageError as exc:
            self._ledger.mark_ambiguous(reservation_id, f"unknown_usage:{exc}")
            return unresolved("infra:unknown_response", "ambiguous")
        response, failure, block_counts = interpret_message(message, self._validator)
        latency_s = self._clock() - start
        cost = cost_picousd(self._config.model, counts, batch=False)
        self._ledger.settle(reservation_id, cost)
        return make_envelope(
            checked.case_id,
            response=response,
            failure=failure,
            latency_s=latency_s,
            usage=usage_report(
                message,
                counts,
                cost,
                pricing="standard",
                reservation_id=reservation_id,
                reserved_picousd=reserved,
                block_counts=block_counts,
            ),
        )

    # --- Message Batches ---------------------------------------------------------------

    def submit_batch(self, cases: Sequence[Mapping[str, object]]) -> BatchSubmission:
        """Reserve, then create one Message Batch for the cases that pass the gate.

        The reserve and the ``custom_id -> case_id`` manifest are written to the ledger
        before the request is sent. Custom ids are a per-submission random prefix plus
        the position (``b3f9c2a1d4e7-00000``), so they satisfy the API's pattern whatever
        the case ids look like, and results from any other batch cannot match them.

        Raises PayloadError for malformed input, BudgetExceededError when the reserve
        would cross the cap, SubmissionRejectedError when the API refused the batch,
        and AmbiguousSubmissionError when it is unknown whether a batch was created.
        """
        if not cases or len(cases) > MAX_BATCH_REQUESTS:
            msg = f"a batch needs between 1 and {MAX_BATCH_REQUESTS} cases"
            raise PayloadError(msg)
        admitted = [self._admit(case) for case in cases]
        case_ids = [checked.case_id for checked, _ in admitted]
        if len(set(case_ids)) != len(case_ids):
            msg = "case_id values in a batch must be unique"
            raise PayloadError(msg)
        rejected = [
            make_envelope(checked.case_id, failure=f"harness:egress_rejected:{rejection}")
            for checked, rejection in admitted
            if rejection is not None
        ]
        accepted = [checked for checked, rejection in admitted if rejection is None]
        if not accepted:
            return BatchSubmission(None, None, {}, rejected)
        prefix = secrets.token_hex(6)
        manifest = [(f"{prefix}-{i:05d}", checked.case_id) for i, checked in enumerate(accepted)]
        requests = [
            {"custom_id": custom_id, "params": build_request(self._spec, self._config, checked)}
            for (custom_id, _), checked in zip(manifest, accepted, strict=True)
        ]
        reserved = sum(self._worst_case(checked, batch=True) for checked in accepted)
        submission_id = self._ledger.reserve(
            reserved, kind="batch", model=self._config.model, requests=manifest
        )
        try:
            batch = self._client.messages.batches.create(requests=requests)
        except anthropic.APIError as exc:
            failure, not_run = classify_api_error(exc)
            if not_run:
                self._ledger.release(submission_id, failure)
                raise SubmissionRejectedError(failure) from exc
            self._ledger.mark_ambiguous(submission_id, failure)
            raise AmbiguousSubmissionError(submission_id, failure) from exc
        except Exception as exc:
            self._ledger.mark_ambiguous(submission_id, f"unexpected:{type(exc).__name__}")
            raise
        batch_id = getattr(batch, "id", None)
        if type(batch_id) is not str or not batch_id:
            self._ledger.mark_ambiguous(submission_id, "create returned no batch id")
            raise AmbiguousSubmissionError(submission_id, "infra:unknown_response")
        self._ledger.attach_external_id(submission_id, batch_id)
        return BatchSubmission(submission_id, batch_id, dict(manifest), rejected)

    def _batch_reservation(self, submission_id: str) -> Reservation:
        row = self._ledger.get(submission_id)
        if row.kind != "batch":
            msg = f"reservation {submission_id} is not a batch submission"
            raise LedgerError(msg)
        return row

    def adopt_batch(self, submission_id: str, batch_id: str) -> None:
        """Attach a batch found by the operator to an ambiguous or interrupted submission."""
        self._batch_reservation(submission_id)
        self._ledger.attach_external_id(submission_id, batch_id)

    def collect_batch(self, submission_id: str) -> BatchOutcome:
        """Poll a batch once; when it has ended, read results and settle the ledger.

        Works from any process: the manifest comes from the ledger. Results are matched
        by ``custom_id`` and returned in submission order. Errors from the SDK while
        polling propagate and leave the reserve held. Calling this again after a
        settled collection re-reads the results without double counting.
        """
        row = self._batch_reservation(submission_id)
        if row.external_id is None:
            msg = f"submission {submission_id} has no batch id recorded; use adopt_batch"
            raise LedgerError(msg)
        batch_id = row.external_id
        manifest = self._ledger.requests(submission_id)
        batch = self._client.messages.batches.retrieve(batch_id)
        status = str(getattr(batch, "processing_status", None))
        if status != "ended":
            return BatchOutcome(
                submission_id, batch_id, status, ended=False, envelopes=None, cost_picousd=None
            )
        known = {custom_id for custom_id, _ in manifest}
        results: dict[str, object] = {}
        for item in self._client.messages.batches.results(batch_id):
            custom_id = getattr(item, "custom_id", None)
            if custom_id not in known or custom_id in results:
                msg = f"batch {batch_id} returned an unknown or repeated custom_id"
                raise BatchMismatchError(msg)
            results[custom_id] = getattr(item, "result", None)
        envelopes: list[Envelope] = []
        total: int | None = 0
        for custom_id, case_id in manifest:
            envelope, cost = self._batch_envelope(case_id, results.get(custom_id), submission_id)
            envelopes.append(envelope)
            total = None if total is None or cost is None else total + cost
        if total is None:
            if row.state != "settled":
                self._ledger.mark_ambiguous(submission_id, "batch results missing or unpriceable")
        else:
            evidence = "complete batch results re-read" if row.state == "ambiguous" else None
            self._ledger.settle(submission_id, total, evidence=evidence)
        return BatchOutcome(
            submission_id, batch_id, status, ended=True, envelopes=envelopes, cost_picousd=total
        )

    def _batch_envelope(
        self, case_id: str, result: object, submission_id: str
    ) -> tuple[Envelope, int | None]:
        """One result as ``(envelope, cost)``. Cost is None when it cannot be known."""
        kind = getattr(result, "type", None)
        if kind == "succeeded":
            message = getattr(result, "message", None)
            try:
                counts = priced_usage(message, self._config.model)
            except UnknownUsageError:
                return make_envelope(case_id, failure="infra:unknown_response"), None
            response, failure, block_counts = interpret_message(message, self._validator)
            cost = cost_picousd(self._config.model, counts, batch=True)
            usage = usage_report(
                message,
                counts,
                cost,
                pricing="batch",
                reservation_id=submission_id,
                reserved_picousd=None,
                block_counts=block_counts,
            )
            return make_envelope(case_id, response=response, failure=failure, usage=usage), cost
        # The API does not bill errored, canceled or expired batch requests.
        if kind == "errored":
            error_type = getattr(
                getattr(getattr(result, "error", None), "error", None), "type", None
            )
            if error_type == "invalid_request_error":
                return make_envelope(case_id, failure="harness:batch_invalid_request"), 0
            return make_envelope(case_id, failure=f"infra:batch_errored:{error_type}"), 0
        if kind in ("canceled", "expired"):
            return make_envelope(case_id, failure=f"infra:batch_{kind}"), 0
        if result is None:
            return make_envelope(case_id, failure="infra:batch_result_missing"), None
        return make_envelope(case_id, failure="infra:unknown_response"), None
