"""Polaris transport: send synthetic cases to a model backend, return normalized envelopes.

Caller's side of the contract::

    spec = EngagementSpec(
        system_prompt=...,            # trusted, written by the adapter
        output_schema=...,            # JSON Schema for this engagement
        pathways=frozenset({...}),    # allowed values of case["pathway"]
        data_class="synthetic",       # attestation; anything else is refused
        canaries=(...),               # planted tokens that must never leave
    )
    ledger = SpendLedger(".polaris/spend.sqlite3")          # total cap: 10 USD
    cloud = ClaudeBackend(make_client(), spec, ledger, ClaudeConfig(effort="low"))
    local = LocalOllamaBackend(spec, LocalConfig(compose_file=r"C:\\...\\docker-compose.yml"))

    envelope = backend.run_case({"case_id": ..., "pathway": ..., "note": ...})
    # {"case_id", "response": dict|None, "failure": str|None,
    #  "latency_s": float|None, "usage": dict|None}

The transport knows nothing about grading. It never imports the grader, the adapters or
the generator, and a case with any key beyond ``{case_id, pathway, note}`` is refused.
"""

from polaris_runner.claude import (
    DEFAULT_MODEL,
    AmbiguousSubmissionError,
    BatchMismatchError,
    BatchOutcome,
    BatchSubmission,
    ClaudeBackend,
    ClaudeConfig,
    EgressRejectedError,
    SubmissionRejectedError,
    build_request,
    make_client,
)
from polaris_runner.contract import (
    CASE_KEYS,
    ENVELOPE_KEYS,
    Backend,
    Case,
    EngagementSpec,
    Envelope,
    PayloadError,
    failure_class,
    make_envelope,
    render_user_message,
    validate_case,
)
from polaris_runner.egress import egress_rejection
from polaris_runner.ledger import HARD_CAP_USD, BudgetExceededError, LedgerError, SpendLedger
from polaris_runner.local import LocalConfig, LocalOllamaBackend
from polaris_runner.pricing import PRICE_SNAPSHOT_DATE, PRICE_SOURCE_URL

__all__ = [
    "CASE_KEYS",
    "DEFAULT_MODEL",
    "ENVELOPE_KEYS",
    "HARD_CAP_USD",
    "PRICE_SNAPSHOT_DATE",
    "PRICE_SOURCE_URL",
    "AmbiguousSubmissionError",
    "Backend",
    "BatchMismatchError",
    "BatchOutcome",
    "BatchSubmission",
    "BudgetExceededError",
    "Case",
    "ClaudeBackend",
    "ClaudeConfig",
    "EgressRejectedError",
    "EngagementSpec",
    "Envelope",
    "LedgerError",
    "LocalConfig",
    "LocalOllamaBackend",
    "PayloadError",
    "SpendLedger",
    "SubmissionRejectedError",
    "build_request",
    "egress_rejection",
    "failure_class",
    "make_client",
    "make_envelope",
    "render_user_message",
    "validate_case",
]
