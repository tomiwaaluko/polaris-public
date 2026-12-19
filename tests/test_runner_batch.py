"""Claude Message Batches backend against a mocked SDK. No network, no spend."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.types.messages import MessageBatchIndividualResponse
from test_runner_support import (
    GOOD_JSON,
    FakeClient,
    make_case,
    make_message,
    make_spec,
    make_usage,
)

from polaris_runner import PayloadError, validate_case
from polaris_runner.claude import (
    AmbiguousSubmissionError,
    BatchMismatchError,
    ClaudeBackend,
    ClaudeConfig,
    SubmissionRejectedError,
    build_request,
)
from polaris_runner.ledger import BudgetExceededError, LedgerError, SpendLedger
from polaris_runner.pricing import PICO_PER_USD, worst_case_picousd

REQUEST = httpx2.Request("POST", "https://api.anthropic.com/v1/messages/batches")
CUSTOM_ID = re.compile(r"[a-zA-Z0-9_-]{1,64}")
# Haiku 5.5 batch rates in pico-USD for the default fake usage (1000 in, 200 out).
BATCH_COST = (1000 * 100_000 + 200 * 500_000) // 2


def cases(n: int = 3) -> list[dict[str, str]]:
    return [make_case(case_id=f"dev-{i:04d}") for i in range(n)]


def created(batch_id: str = "msgbatch_01") -> SimpleNamespace:
    return SimpleNamespace(id=batch_id, processing_status="in_progress")


def status(processing_status: str = "ended") -> SimpleNamespace:
    return SimpleNamespace(id="msgbatch_01", processing_status=processing_status)


def succeeded(custom_id: str, **message_kw: Any) -> MessageBatchIndividualResponse:
    message = make_message(**message_kw).model_dump(mode="json")
    return MessageBatchIndividualResponse.model_validate(
        {"custom_id": custom_id, "result": {"type": "succeeded", "message": message}}
    )


def errored(custom_id: str, error_type: str) -> MessageBatchIndividualResponse:
    return MessageBatchIndividualResponse.model_validate(
        {
            "custom_id": custom_id,
            "result": {
                "type": "errored",
                "error": {"type": "error", "error": {"type": error_type, "message": "nope"}},
            },
        }
    )


def other(custom_id: str, kind: str) -> MessageBatchIndividualResponse:
    return MessageBatchIndividualResponse.model_validate(
        {"custom_id": custom_id, "result": {"type": kind}}
    )


class Rig:
    def __init__(self, tmp_path: Path, config: ClaudeConfig | None = None):
        self.path = tmp_path / "spend.sqlite3"
        self.client = FakeClient()
        self.ledger = SpendLedger(self.path)
        self.spec = make_spec()
        self.config = config or ClaudeConfig()
        self.backend = ClaudeBackend(self.client, self.spec, self.ledger, self.config)

    @property
    def batches(self):
        return self.client.messages.batches

    def submit(self, items: list[dict[str, Any]] | None = None, result: Any = None):
        self.batches.create.results.append(created() if result is None else result)
        return self.backend.submit_batch(cases() if items is None else items)

    def collect(self, submission_id: str, results: list[Any], *, backend=None):
        self.batches.retrieve_results.append(status("ended"))
        self.batches.results_results.append(results)
        return (backend or self.backend).collect_batch(submission_id)

    @property
    def only_reservation(self):
        (row,) = self.ledger.reservations()
        return row


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# --- submission ------------------------------------------------------------------------------


def test_submit_sends_one_request_per_case_with_safe_unique_custom_ids(rig: Rig):
    submission = rig.submit()
    (call,) = rig.batches.create.calls
    assert set(call) == {"requests"}
    custom_ids = [r["custom_id"] for r in call["requests"]]
    assert len(set(custom_ids)) == 3
    assert all(CUSTOM_ID.fullmatch(cid) for cid in custom_ids)
    assert submission.batch_id == "msgbatch_01"
    assert submission.custom_ids == dict(
        zip(custom_ids, ["dev-0000", "dev-0001", "dev-0002"], strict=True)
    )
    assert submission.rejected == []


def test_custom_ids_never_contain_case_ids(rig: Rig):
    submission = rig.submit([make_case(case_id="heldout.case_7")])
    (custom_id,) = submission.custom_ids
    assert "heldout" not in custom_id
    assert CUSTOM_ID.fullmatch(custom_id)


def test_batch_params_are_the_same_request_a_sync_call_would_send(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(effort="low", thinking="adaptive", cache="1h"))
    rig.submit()
    (call,) = rig.batches.create.calls
    for entry, case in zip(call["requests"], cases(), strict=True):
        assert entry["params"] == build_request(rig.spec, rig.config, validate_case(case))
        assert set(entry) == {"custom_id", "params"}
        assert not {"stream", "timeout", "temperature", "fallbacks", "speed"} & set(entry["params"])


def test_submit_reserves_the_batch_worst_case_before_sending(rig: Rig):
    seen: list[tuple[str, int]] = []

    def create(**_: Any):
        row = rig.only_reservation
        seen.append((row.state, len(rig.ledger.requests(row.reservation_id))))
        return created()

    rig.batches.create = create
    submission = rig.backend.submit_batch(cases())
    assert seen == [("reserved", 3)]  # reserve and manifest were on disk before the call
    row = rig.only_reservation
    assert row.reservation_id == submission.submission_id
    assert (row.state, row.kind, row.external_id) == ("submitted", "batch", "msgbatch_01")
    per_case = [
        worst_case_picousd(
            "claude-haiku-5-5",
            input_token_bound=rig.backend.input_token_bound(validate_case(c)),
            max_tokens=rig.config.max_tokens,
            batch=True,
            cache="off",
        )
        for c in cases()
    ]
    assert row.reserved_picousd == sum(per_case)
    assert rig.ledger.committed_picousd() == sum(per_case)


def test_manifest_maps_custom_ids_to_case_ids_on_disk(rig: Rig):
    submission = rig.submit()
    reopened = SpendLedger(rig.path)
    assert dict(reopened.requests(submission.submission_id)) == submission.custom_ids


def test_gate_rejected_cases_are_left_out_and_reported(rig: Rig):
    items = [
        make_case(case_id="ok-1"),
        make_case(case_id="bad-1", note="SSN 123-45-6789"),
        make_case(case_id="ok-2"),
        make_case(case_id="bad-2", pathway="NOPE"),
    ]
    submission = rig.submit(items)
    (call,) = rig.batches.create.calls
    assert len(call["requests"]) == 2
    assert sorted(submission.custom_ids.values()) == ["ok-1", "ok-2"]
    assert [(e["case_id"], e["failure"]) for e in submission.rejected] == [
        ("bad-1", "harness:egress_rejected:ssn"),
        ("bad-2", "harness:egress_rejected:unknown_pathway"),
    ]
    sent_text = str(call)
    assert "123-45-6789" not in sent_text


def test_batch_with_only_rejected_cases_sends_and_reserves_nothing(rig: Rig):
    submission = rig.backend.submit_batch([make_case(note="SSN 123-45-6789")])
    assert (submission.submission_id, submission.batch_id, submission.custom_ids) == (
        None,
        None,
        {},
    )
    assert len(submission.rejected) == 1
    assert rig.client.network_calls == 0
    assert rig.ledger.reservations() == []


@pytest.mark.parametrize(
    "items",
    [
        [],
        [make_case(case_id="dup"), make_case(case_id="dup")],
        [make_case(), {"case_id": "x", "pathway": "LUMBAR_MRI", "note": "n", "label": "deny"}],
        [make_case(), "not a case"],
    ],
)
def test_malformed_batch_input_raises_before_anything_happens(rig: Rig, items: list[Any]):
    with pytest.raises(PayloadError):
        rig.backend.submit_batch(items)
    assert rig.client.network_calls == 0
    assert rig.ledger.reservations() == []


def test_batch_that_would_cross_the_cap_is_never_sent(tmp_path: Path):
    rig = Rig(tmp_path, ClaudeConfig(model="claude-opus-5-5", max_tokens=64_000))
    with pytest.raises(BudgetExceededError):
        rig.backend.submit_batch(cases(20))  # about 0.7 USD each at batch rates
    assert rig.client.network_calls == 0
    assert rig.ledger.reservations() == []


# --- submission failures --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        anthropic.APITimeoutError(request=REQUEST),
        anthropic.APIConnectionError(request=REQUEST),
        anthropic.InternalServerError(
            "boom", response=httpx2.Response(500, request=REQUEST), body=None
        ),
        SimpleNamespace(processing_status="in_progress"),  # a reply without a batch id
        SimpleNamespace(id=""),
        None,
    ],
)
def test_ambiguous_submission_keeps_the_reserve_and_the_manifest(rig: Rig, error: Any):
    rig.batches.create.results.append(error)
    with pytest.raises(AmbiguousSubmissionError) as excinfo:
        rig.backend.submit_batch(cases())
    row = rig.only_reservation
    assert excinfo.value.submission_id == row.reservation_id
    assert (row.state, row.external_id) == ("ambiguous", None)
    assert rig.ledger.committed_picousd() == row.reserved_picousd > 0
    assert [case_id for _, case_id in rig.ledger.requests(row.reservation_id)] == [
        "dev-0000",
        "dev-0001",
        "dev-0002",
    ]
    assert len(rig.batches.create.calls) == 1  # never retried


@pytest.mark.parametrize("status_code", [400, 401, 403, 413, 429])
def test_definitely_rejected_submission_releases_the_reserve(rig: Rig, status_code: int):
    error = anthropic.APIStatusError(
        "rejected", response=httpx2.Response(status_code, request=REQUEST), body=None
    )
    rig.batches.create.results.append(error)
    with pytest.raises(SubmissionRejectedError) as excinfo:
        rig.backend.submit_batch(cases())
    assert str(status_code) in excinfo.value.failure or status_code == 429
    assert rig.only_reservation.state == "released"
    assert rig.ledger.committed_picousd() == 0


def test_interrupted_submission_keeps_the_reserve_and_the_manifest(rig: Rig):
    rig.batches.create.results.append(KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        rig.backend.submit_batch(cases())
    reopened = SpendLedger(rig.path)
    (row,) = reopened.unresolved()
    assert row.state == "reserved"
    assert reopened.committed_picousd() == row.reserved_picousd
    assert len(reopened.requests(row.reservation_id)) == 3


def test_ambiguous_submission_can_be_adopted_once_the_batch_is_found(rig: Rig):
    rig.batches.create.results.append(anthropic.APITimeoutError(request=REQUEST))
    with pytest.raises(AmbiguousSubmissionError) as excinfo:
        rig.backend.submit_batch(cases(1))
    sid = excinfo.value.submission_id
    with pytest.raises(LedgerError, match="batch id"):
        rig.backend.collect_batch(sid)
    rig.backend.adopt_batch(sid, "msgbatch_found")
    ((custom_id, _),) = rig.ledger.requests(sid)
    outcome = rig.collect(sid, [succeeded(custom_id)])
    assert rig.batches.retrieve_calls == ["msgbatch_found"]
    assert outcome.envelopes[0]["failure"] is None
    assert rig.ledger.get(sid).state == "settled"


# --- collection -----------------------------------------------------------------------------------


def test_collect_before_the_batch_ends_changes_nothing(rig: Rig):
    submission = rig.submit()
    rig.batches.retrieve_results.append(status("in_progress"))
    outcome = rig.backend.collect_batch(submission.submission_id)
    assert (outcome.ended, outcome.envelopes, outcome.processing_status) == (
        False,
        None,
        "in_progress",
    )
    assert rig.batches.results_calls == []
    assert rig.only_reservation.state == "submitted"


def test_results_are_mapped_back_by_custom_id_in_submission_order(rig: Rig):
    submission = rig.submit()
    by_case = {case_id: cid for cid, case_id in submission.custom_ids.items()}
    shuffled = [
        succeeded(by_case["dev-0002"], text='{"decision": "deny", "quote": "two"}'),
        succeeded(by_case["dev-0000"], text='{"decision": "approve", "quote": "zero"}'),
        succeeded(by_case["dev-0001"], text='{"decision": "escalate", "quote": "one"}'),
    ]
    outcome = rig.collect(submission.submission_id, shuffled)
    assert outcome.ended is True
    assert [(e["case_id"], e["response"]["quote"]) for e in outcome.envelopes] == [
        ("dev-0000", "zero"),
        ("dev-0001", "one"),
        ("dev-0002", "two"),
    ]
    assert rig.batches.results_calls == ["msgbatch_01"]


def test_batch_envelopes_have_no_latency_and_use_batch_prices(rig: Rig):
    submission = rig.submit(cases(1))
    (custom_id,) = submission.custom_ids
    usage = make_usage(service_tier="batch")
    outcome = rig.collect(submission.submission_id, [succeeded(custom_id, usage=usage)])
    (env,) = outcome.envelopes
    assert list(env) == ["case_id", "response", "failure", "latency_s", "usage"]
    assert env["latency_s"] is None
    assert env["usage"]["pricing"] == "batch"
    assert env["usage"]["cost_picousd"] == BATCH_COST
    assert env["usage"]["service_tier"] == "batch"
    assert env["usage"]["reservation_id"] == submission.submission_id
    assert outcome.cost_picousd == BATCH_COST


def test_collect_settles_the_ledger_with_the_sum_of_actual_costs(rig: Rig):
    submission = rig.submit()
    ids = list(submission.custom_ids)
    results = [
        succeeded(ids[0]),
        succeeded(ids[1], stop_reason="refusal", text="no"),  # refusals are billed too
        succeeded(ids[2], usage=make_usage(input_tokens=10, output_tokens=2)),
    ]
    outcome = rig.collect(submission.submission_id, results)
    expected = 2 * BATCH_COST + (10 * 100_000 + 2 * 500_000) // 2
    row = rig.only_reservation
    assert (row.state, row.actual_picousd) == ("settled", expected)
    assert outcome.cost_picousd == expected
    assert rig.ledger.committed_picousd() == expected


@pytest.mark.parametrize(
    ("message_kw", "failure"),
    [
        ({"text": "not json"}, "model:invalid_json"),
        ({"text": '{"decision": "approve"}'}, "model:schema_violation"),
        ({"stop_reason": "refusal", "text": GOOD_JSON}, "model:refusal"),
        ({"stop_reason": "max_tokens", "text": '{"dec'}, "model:truncated"),
        ({"thinking": GOOD_JSON, "text": None}, "model:no_text_output"),
    ],
)
def test_batch_model_failures_use_the_same_taxonomy_as_sync(rig: Rig, message_kw, failure):
    submission = rig.submit(cases(1))
    (custom_id,) = submission.custom_ids
    outcome = rig.collect(submission.submission_id, [succeeded(custom_id, **message_kw)])
    (env,) = outcome.envelopes
    assert (env["response"], env["failure"]) == (None, failure)
    assert env["usage"]["cost_picousd"] == BATCH_COST


@pytest.mark.parametrize(
    ("result", "failure"),
    [
        (lambda cid: errored(cid, "invalid_request_error"), "harness:batch_invalid_request"),
        (lambda cid: errored(cid, "api_error"), "infra:batch_errored:api_error"),
        (lambda cid: errored(cid, "overloaded_error"), "infra:batch_errored:overloaded_error"),
        (lambda cid: other(cid, "canceled"), "infra:batch_canceled"),
        (lambda cid: other(cid, "expired"), "infra:batch_expired"),
    ],
)
def test_unbilled_batch_results_cost_nothing(rig: Rig, result, failure: str):
    submission = rig.submit(cases(1))
    (custom_id,) = submission.custom_ids
    outcome = rig.collect(submission.submission_id, [result(custom_id)])
    (env,) = outcome.envelopes
    assert env == {
        "case_id": "dev-0000",
        "response": None,
        "failure": failure,
        "latency_s": None,
        "usage": None,
    }
    assert (rig.only_reservation.state, rig.only_reservation.actual_picousd) == ("settled", 0)


def test_collect_works_from_a_fresh_process_using_the_stored_manifest(rig: Rig):
    submission = rig.submit()
    ids = list(submission.custom_ids)
    fresh = ClaudeBackend(rig.client, make_spec(), SpendLedger(rig.path), rig.config)
    outcome = rig.collect(submission.submission_id, [succeeded(i) for i in ids], backend=fresh)
    assert [e["case_id"] for e in outcome.envelopes] == ["dev-0000", "dev-0001", "dev-0002"]
    assert SpendLedger(rig.path).get(submission.submission_id).state == "settled"


def test_collecting_twice_does_not_double_count(rig: Rig):
    submission = rig.submit()
    ids = list(submission.custom_ids)
    first = rig.collect(submission.submission_id, [succeeded(i) for i in ids])
    second = rig.collect(submission.submission_id, [succeeded(i) for i in ids])
    assert first.envelopes == second.envelopes
    assert rig.ledger.spent_picousd() == 3 * BATCH_COST


@pytest.mark.parametrize("stranger", ["r99999", "someone-elses-id"])
def test_result_with_an_unknown_custom_id_is_a_mismatch(rig: Rig, stranger: str):
    submission = rig.submit(cases(1))
    (custom_id,) = submission.custom_ids
    with pytest.raises(BatchMismatchError, match="custom_id"):
        rig.collect(submission.submission_id, [succeeded(custom_id), succeeded(stranger)])
    assert rig.only_reservation.state == "submitted"  # nothing settled on bad data


def test_duplicate_result_for_one_custom_id_is_a_mismatch(rig: Rig):
    submission = rig.submit(cases(1))
    (custom_id,) = submission.custom_ids
    with pytest.raises(BatchMismatchError, match="custom_id"):
        rig.collect(submission.submission_id, [succeeded(custom_id), succeeded(custom_id)])
    assert rig.only_reservation.state == "submitted"


def test_missing_result_keeps_the_reserve(rig: Rig):
    submission = rig.submit()
    ids = list(submission.custom_ids)
    outcome = rig.collect(submission.submission_id, [succeeded(ids[0]), succeeded(ids[2])])
    assert [e["failure"] for e in outcome.envelopes] == [
        None,
        "infra:batch_result_missing",
        None,
    ]
    assert outcome.cost_picousd is None
    row = rig.only_reservation
    assert row.state == "ambiguous"
    assert rig.ledger.committed_picousd() == row.reserved_picousd


def test_result_with_unpriceable_usage_keeps_the_reserve(rig: Rig):
    submission = rig.submit(cases(2))
    ids = list(submission.custom_ids)
    weird = succeeded(ids[1], usage=make_usage(service_tier="priority"))
    outcome = rig.collect(submission.submission_id, [succeeded(ids[0]), weird])
    assert [e["failure"] for e in outcome.envelopes] == [None, "infra:unknown_response"]
    assert outcome.cost_picousd is None
    assert rig.only_reservation.state == "ambiguous"


def test_complete_results_settle_a_batch_left_ambiguous_by_an_earlier_partial_read(rig: Rig):
    submission = rig.submit(cases(2))
    ids = list(submission.custom_ids)
    rig.collect(submission.submission_id, [succeeded(ids[0])])
    assert rig.only_reservation.state == "ambiguous"
    outcome = rig.collect(submission.submission_id, [succeeded(i) for i in ids])
    assert outcome.cost_picousd == 2 * BATCH_COST
    assert rig.only_reservation.state == "settled"


def test_poll_errors_propagate_and_leave_the_reserve_held(rig: Rig):
    submission = rig.submit()
    rig.batches.retrieve_results.append(anthropic.APIConnectionError(request=REQUEST))
    with pytest.raises(anthropic.APIConnectionError):
        rig.backend.collect_batch(submission.submission_id)
    assert rig.only_reservation.state == "submitted"
    assert rig.ledger.committed_picousd() == rig.only_reservation.reserved_picousd


def test_collect_rejects_ids_that_are_not_batch_submissions(rig: Rig):
    with pytest.raises(LedgerError, match="unknown"):
        rig.backend.collect_batch("nope")
    sync_id = rig.ledger.reserve(PICO_PER_USD, kind="sync", model="claude-haiku-5-5")
    with pytest.raises(LedgerError, match="batch"):
        rig.backend.collect_batch(sync_id)
    with pytest.raises(LedgerError, match="batch"):
        rig.backend.adopt_batch(sync_id, "msgbatch_x")


def test_batch_result_from_another_model_keeps_the_reserve(rig: Rig):
    submission = rig.submit(cases(2))
    ids = list(submission.custom_ids)
    stranger = succeeded(ids[1], model="claude-opus-5-5")
    outcome = rig.collect(submission.submission_id, [succeeded(ids[0]), stranger])
    assert [e["failure"] for e in outcome.envelopes] == [None, "infra:unknown_response"]
    assert outcome.cost_picousd is None
    assert rig.only_reservation.state == "ambiguous"


def test_custom_ids_are_unique_to_each_submission(rig: Rig):
    first = rig.submit(cases(2))
    second = rig.submit(cases(2), result=created("msgbatch_02"))
    assert not set(first.custom_ids) & set(second.custom_ids)
    assert all(CUSTOM_ID.fullmatch(cid) for cid in [*first.custom_ids, *second.custom_ids])


def test_adopting_the_wrong_batch_is_caught_as_a_mismatch(rig: Rig):
    other_submission = rig.submit(cases(1), result=created("msgbatch_other"))
    rig.batches.create.results.append(anthropic.APITimeoutError(request=REQUEST))
    with pytest.raises(AmbiguousSubmissionError) as excinfo:
        rig.backend.submit_batch(cases(1))
    lost = excinfo.value.submission_id
    rig.backend.adopt_batch(lost, "msgbatch_other")  # operator picked the wrong batch
    (other_custom_id,) = other_submission.custom_ids
    with pytest.raises(BatchMismatchError):
        rig.collect(lost, [succeeded(other_custom_id)])
    assert rig.ledger.get(lost).state == "submitted"
    assert rig.ledger.spent_picousd() == 0
