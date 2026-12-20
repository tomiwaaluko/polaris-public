"""Persistent reserve-before-submit spend ledger with a hard total cap."""

from __future__ import annotations

import multiprocessing
import sqlite3
import threading
from decimal import Decimal
from pathlib import Path

import pytest

from polaris_runner.ledger import (
    HARD_CAP_USD,
    BudgetExceededError,
    LedgerError,
    SpendLedger,
)
from polaris_runner.pricing import PICO_PER_USD

USD = PICO_PER_USD


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / "spend.sqlite3"


def reserve(ledger: SpendLedger, amount: int, **kw) -> str:
    return ledger.reserve(amount, kind=kw.pop("kind", "sync"), model="claude-haiku-5-5", **kw)


# --- the cap -------------------------------------------------------------------------------


def test_default_cap_is_ten_dollars(path: Path):
    assert Decimal(10) == HARD_CAP_USD
    ledger = SpendLedger(path)
    assert ledger.cap_picousd == 10 * USD
    assert ledger.remaining_picousd() == 10 * USD


def test_dev_stage_ceiling_includes_outstanding_reservations(path: Path):
    ledger = SpendLedger(path, stage_ceiling_usd=Decimal(6))
    reserve(ledger, 6 * USD)
    with pytest.raises(BudgetExceededError):
        reserve(ledger, 1)
    reopened = SpendLedger(path)
    assert reopened.remaining_picousd() == 4 * USD


@pytest.mark.parametrize("cap", [Decimal("10.01"), Decimal(50), Decimal(0), Decimal(-1)])
def test_cap_must_be_positive_and_cannot_exceed_the_hard_cap(path: Path, cap: Decimal):
    with pytest.raises(ValueError, match="cap"):
        SpendLedger(path, cap_usd=cap)


def test_cap_must_be_a_decimal(path: Path):
    with pytest.raises(TypeError):
        SpendLedger(path, cap_usd=10.0)  # type: ignore[arg-type]


def test_a_lower_cap_is_allowed(path: Path):
    assert SpendLedger(path, cap_usd=Decimal("2.50")).cap_picousd == 2_500_000_000_000


def test_reopening_with_a_different_cap_is_refused(path: Path):
    SpendLedger(path, cap_usd=Decimal(5))
    with pytest.raises(LedgerError, match="cap"):
        SpendLedger(path, cap_usd=Decimal(10))
    assert SpendLedger(path, cap_usd=Decimal(5)).cap_picousd == 5 * USD


# --- reserve before submit -------------------------------------------------------------------


def test_reserve_holds_money_against_the_cap(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    assert ledger.committed_picousd() == 3 * USD
    assert ledger.remaining_picousd() == 7 * USD
    row = ledger.get(rid)
    assert (row.state, row.reserved_picousd, row.actual_picousd) == ("reserved", 3 * USD, None)
    assert (row.kind, row.model) == ("sync", "claude-haiku-5-5")


def test_reserve_that_would_cross_the_cap_is_refused_and_records_nothing(path: Path):
    ledger = SpendLedger(path)
    reserve(ledger, 9 * USD)
    with pytest.raises(BudgetExceededError) as excinfo:
        reserve(ledger, USD + 1)
    assert excinfo.value.requested_picousd == USD + 1
    assert excinfo.value.remaining_picousd == USD
    assert ledger.committed_picousd() == 9 * USD
    assert len(ledger.reservations()) == 1


def test_reserve_exactly_to_the_cap_is_allowed(path: Path):
    ledger = SpendLedger(path)
    reserve(ledger, 9 * USD)
    reserve(ledger, USD)
    assert ledger.remaining_picousd() == 0
    with pytest.raises(BudgetExceededError):
        reserve(ledger, 1)


@pytest.mark.parametrize("amount", [0, -5, 1.5, True, None])
def test_reserve_rejects_non_positive_or_non_integer_amounts(path: Path, amount):
    with pytest.raises(ValueError, match="amount"):
        reserve(SpendLedger(path), amount)


def test_reserve_rejects_unknown_kind(path: Path):
    with pytest.raises(ValueError, match="kind"):
        SpendLedger(path).reserve(1, kind="stream", model="m")


# --- settle, release, ambiguous ---------------------------------------------------------------


def test_settle_replaces_the_reserve_with_the_actual_cost(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    ledger.settle(rid, 250_000)
    row = ledger.get(rid)
    assert (row.state, row.actual_picousd) == ("settled", 250_000)
    assert ledger.committed_picousd() == 250_000
    assert ledger.spent_picousd() == 250_000


def test_settle_records_an_overrun_truthfully(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    ledger.settle(rid, 250)
    assert ledger.spent_picousd() == 250
    assert ledger.get(rid).overrun_picousd == 150


def test_settle_with_zero_cost_is_allowed(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    ledger.settle(rid, 0)
    assert ledger.committed_picousd() == 0


def test_settling_twice_with_the_same_amount_is_idempotent(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    ledger.settle(rid, 40)
    ledger.settle(rid, 40)
    assert ledger.spent_picousd() == 40


def test_settling_twice_with_a_different_amount_is_refused(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    ledger.settle(rid, 40)
    with pytest.raises(LedgerError, match="settled"):
        ledger.settle(rid, 41)


def test_release_frees_a_definite_no_spend_reservation(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    ledger.release(rid, "http_400")
    assert ledger.get(rid).state == "released"
    assert ledger.committed_picousd() == 0


def test_ambiguous_reservation_keeps_its_reserve(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    ledger.mark_ambiguous(rid, "timeout")
    assert ledger.get(rid).state == "ambiguous"
    assert ledger.committed_picousd() == 3 * USD
    assert ledger.spent_picousd() == 0


def test_ambiguous_reservation_cannot_be_released_without_evidence(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    ledger.mark_ambiguous(rid, "timeout")
    with pytest.raises(LedgerError, match="ambiguous"):
        ledger.release(rid, "looks fine")
    with pytest.raises(LedgerError, match="evidence"):
        ledger.settle(rid, 0)
    assert ledger.committed_picousd() == 3 * USD


def test_operator_resolves_an_ambiguous_reservation_with_evidence(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 3 * USD)
    ledger.mark_ambiguous(rid, "timeout")
    ledger.settle(rid, 120, evidence="Console usage export 2026-12-19, request absent")
    assert ledger.get(rid).state == "settled"
    assert ledger.committed_picousd() == 120


@pytest.mark.parametrize("final", ["settled", "released"])
def test_finished_reservations_cannot_change_state(path: Path, final: str):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    if final == "settled":
        ledger.settle(rid, 10)
    else:
        ledger.release(rid, "http_400")
    with pytest.raises(LedgerError):
        ledger.mark_ambiguous(rid, "late")
    with pytest.raises(LedgerError):
        ledger.release(rid, "late")
    assert ledger.get(rid).state == final


def test_unknown_reservation_id_is_an_error(path: Path):
    ledger = SpendLedger(path)
    for call in (
        lambda: ledger.get("nope"),
        lambda: ledger.settle("nope", 1),
        lambda: ledger.release("nope", "x"),
        lambda: ledger.mark_ambiguous("nope", "x"),
    ):
        with pytest.raises(LedgerError, match="unknown"):
            call()


@pytest.mark.parametrize("amount", [-1, 1.5, True, None])
def test_settle_rejects_bad_amounts(path: Path, amount):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    with pytest.raises(ValueError, match="amount"):
        ledger.settle(rid, amount)


# --- persistence and interruption ---------------------------------------------------------------


def test_state_survives_a_new_process_view_of_the_file(path: Path):
    first = SpendLedger(path)
    settled = reserve(first, 2 * USD)
    first.settle(settled, USD)
    held = reserve(first, 4 * USD)
    del first

    second = SpendLedger(path)
    assert second.committed_picousd() == 5 * USD
    assert second.get(held).state == "reserved"
    with pytest.raises(BudgetExceededError):
        reserve(second, 5 * USD + 1)


def test_interrupted_submission_keeps_its_reserve_forever(path: Path):
    """A crash between reserve and settle leaves the row 'reserved'. It still counts."""
    ledger = SpendLedger(path)
    reserve(ledger, 6 * USD)  # process dies here: no settle, no release
    reopened = SpendLedger(path)
    assert reopened.committed_picousd() == 6 * USD
    assert [r.state for r in reopened.unresolved()] == ["reserved"]


def test_unresolved_lists_reserved_submitted_and_ambiguous_only(path: Path):
    ledger = SpendLedger(path)
    a = reserve(ledger, 1)
    b = reserve(ledger, 2, kind="batch")
    c = reserve(ledger, 3)
    d = reserve(ledger, 4)
    e = reserve(ledger, 5)
    ledger.attach_external_id(b, "msgbatch_1")
    ledger.mark_ambiguous(c, "timeout")
    ledger.settle(d, 1)
    ledger.release(e, "http_400")
    assert {r.reservation_id: r.state for r in ledger.unresolved()} == {
        a: "reserved",
        b: "submitted",
        c: "ambiguous",
    }
    assert ledger.committed_picousd() == 1 + 2 + 3 + 1


def test_batch_manifest_is_stored_with_the_reservation(path: Path):
    ledger = SpendLedger(path)
    manifest = [("r00000", "dev-0001"), ("r00001", "dev-0002")]
    rid = reserve(ledger, 500, kind="batch", requests=manifest)
    ledger.attach_external_id(rid, "msgbatch_abc")
    reopened = SpendLedger(path)
    assert reopened.requests(rid) == manifest
    row = reopened.get(rid)
    assert (row.state, row.external_id, row.kind) == ("submitted", "msgbatch_abc", "batch")


def test_manifest_rejects_duplicate_custom_ids(path: Path):
    ledger = SpendLedger(path)
    with pytest.raises(LedgerError, match="duplicate"):
        reserve(ledger, 500, kind="batch", requests=[("r0", "a"), ("r0", "b")])
    assert ledger.committed_picousd() == 0
    assert ledger.reservations() == []


def test_external_id_can_be_attached_to_an_ambiguous_batch_but_not_changed(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 500, kind="batch")
    ledger.mark_ambiguous(rid, "timeout")
    ledger.attach_external_id(rid, "msgbatch_found")
    assert ledger.get(rid).state == "submitted"
    with pytest.raises(LedgerError, match="external"):
        ledger.attach_external_id(rid, "msgbatch_other")
    ledger.attach_external_id(rid, "msgbatch_found")  # same id again is harmless


def test_every_transition_is_recorded_in_the_event_log(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100)
    ledger.mark_ambiguous(rid, "timeout")
    ledger.settle(rid, 7, evidence="console export")
    events = [(e.event, e.detail) for e in ledger.events(rid)]
    assert events == [
        ("reserved", "100"),
        ("ambiguous", "timeout"),
        ("settled", "7; evidence: console export"),
    ]


def test_ledger_never_stores_note_text(path: Path):
    ledger = SpendLedger(path)
    rid = reserve(ledger, 100, kind="batch", requests=[("r00000", "dev-0001")])
    ledger.settle(rid, 5)
    with sqlite3.connect(path) as conn:
        tables = [r[0] for r in conn.execute("select name from sqlite_master where type='table'")]
        columns = {t: [c[1] for c in conn.execute(f"pragma table_info({t})")] for t in tables}
    flat = {c for cols in columns.values() for c in cols}
    assert not flat & {"note", "prompt", "text", "response", "content", "label"}


def test_summary_reports_dollars(path: Path):
    ledger = SpendLedger(path, cap_usd=Decimal(4))
    ledger.settle(reserve(ledger, USD), USD // 2)
    ledger.mark_ambiguous(reserve(ledger, USD), "timeout")
    assert ledger.summary() == {
        "cap_usd": "4",
        "spent_usd": "0.5",
        "held_usd": "1",
        "committed_usd": "1.5",
        "remaining_usd": "2.5",
        "unresolved": 1,
    }


# --- concurrency ---------------------------------------------------------------------------------


def test_concurrent_threads_cannot_jointly_exceed_the_cap(path: Path):
    SpendLedger(path)
    outcomes: list[str] = []
    lock = threading.Lock()
    start = threading.Barrier(24)

    def worker() -> None:
        ledger = SpendLedger(path)
        start.wait()
        try:
            reserve(ledger, USD)
            result = "ok"
        except BudgetExceededError:
            result = "refused"
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=worker) for _ in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") == 10
    assert outcomes.count("refused") == 14
    assert SpendLedger(path).committed_picousd() == 10 * USD


def _process_worker(path: str, queue) -> None:
    ledger = SpendLedger(path)
    won = 0
    for _ in range(8):
        try:
            ledger.reserve(USD, kind="sync", model="claude-haiku-5-5")
            won += 1
        except BudgetExceededError:
            pass
    queue.put(won)


def test_concurrent_processes_cannot_jointly_exceed_the_cap(path: Path):
    SpendLedger(path)
    ctx = multiprocessing.get_context("spawn")
    queue = ctx.Queue()
    procs = [ctx.Process(target=_process_worker, args=(str(path), queue)) for _ in range(4)]
    for p in procs:
        p.start()
    won = sum(queue.get(timeout=120) for _ in procs)
    for p in procs:
        p.join(timeout=120)
        assert p.exitcode == 0
    assert won == 10
    assert SpendLedger(path).committed_picousd() == 10 * USD
