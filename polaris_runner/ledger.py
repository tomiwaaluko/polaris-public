"""Persistent spend ledger: reserve before submit, settle from usage, hard total cap.

One SQLite file holds every reservation for every run that shares it. A reservation is
made, inside one write transaction, *before* a paid request leaves the process, and it
counts against the cap until it is settled with the actual cost or released because
the API definitely refused the request. A reservation whose outcome is unknown
(timeout, dropped connection, crash) keeps its full reserve until an operator settles
it with evidence. The ledger stores ids and amounts only, never case text.
"""

from __future__ import annotations

import os
import sqlite3
import uuid
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from polaris_runner.pricing import picousd_to_usd, usd_to_picousd

HARD_CAP_USD = Decimal(10)
KINDS = ("sync", "batch")
_HELD = ("reserved", "submitted", "ambiguous")
_BUSY_TIMEOUT_S = 60.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reservations (
    reservation_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    model TEXT NOT NULL,
    state TEXT NOT NULL,
    reserved_picousd INTEGER NOT NULL,
    actual_picousd INTEGER,
    external_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batch_requests (
    reservation_id TEXT NOT NULL REFERENCES reservations(reservation_id),
    position INTEGER NOT NULL,
    custom_id TEXT NOT NULL,
    case_id TEXT NOT NULL,
    PRIMARY KEY (reservation_id, custom_id)
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    reservation_id TEXT NOT NULL,
    at TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


class LedgerError(RuntimeError):
    """The ledger was asked for something its records do not allow."""


class BudgetExceededError(RuntimeError):
    """The reservation would take committed spend over the cap. Nothing was recorded."""

    def __init__(self, requested_picousd: int, remaining_picousd: int) -> None:
        super().__init__(
            f"reservation of {picousd_to_usd(requested_picousd)} USD exceeds the "
            f"{picousd_to_usd(remaining_picousd)} USD left under the cap"
        )
        self.requested_picousd = requested_picousd
        self.remaining_picousd = remaining_picousd


@dataclass(frozen=True, slots=True)
class Reservation:
    reservation_id: str
    kind: str
    model: str
    state: str
    reserved_picousd: int
    actual_picousd: int | None
    external_id: str | None
    created_at: str
    updated_at: str

    @property
    def overrun_picousd(self) -> int:
        """How far the actual cost went past the reserve. Zero when it did not."""
        if self.actual_picousd is None:
            return 0
        return max(0, self.actual_picousd - self.reserved_picousd)


@dataclass(frozen=True, slots=True)
class LedgerEvent:
    event: str
    detail: str
    at: str


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _plain(amount: Decimal) -> str:
    return format(amount.normalize(), "f")


def _check_amount(amount: object, *, minimum: int) -> int:
    if type(amount) is not int or amount < minimum:
        msg = f"amount must be an integer number of pico-USD, at least {minimum}"
        raise ValueError(msg)
    return amount


class SpendLedger:
    def __init__(
        self, path: str | os.PathLike[str], *, cap_usd: Decimal = HARD_CAP_USD,
        stage_ceiling_usd: Decimal | None = None,
    ) -> None:
        if not isinstance(cap_usd, Decimal):
            msg = "cap_usd must be a Decimal"
            raise TypeError(msg)
        if not Decimal(0) < cap_usd <= HARD_CAP_USD:
            msg = f"cap_usd must be above 0 and at most the hard cap of {HARD_CAP_USD} USD"
            raise ValueError(msg)
        self._path = os.fspath(path)
        self.cap_picousd = usd_to_picousd(cap_usd)
        if stage_ceiling_usd is not None and (
            not isinstance(stage_ceiling_usd, Decimal) or not Decimal(0) < stage_ceiling_usd <= cap_usd
        ):
            raise ValueError("stage_ceiling_usd must be positive and at most the ledger cap")
        self.stage_ceiling_picousd = (
            self.cap_picousd if stage_ceiling_usd is None else usd_to_picousd(stage_ceiling_usd)
        )
        with self._write() as conn:
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)
            row = conn.execute("SELECT value FROM meta WHERE key = 'cap_picousd'").fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('cap_picousd', ?)",
                    (str(self.cap_picousd),),
                )
            elif int(row[0]) != self.cap_picousd:
                msg = (
                    f"ledger was created with a cap of {picousd_to_usd(int(row[0]))} USD; "
                    f"refusing to reopen it with {cap_usd} USD"
                )
                raise LedgerError(msg)

    # --- connections -----------------------------------------------------------------

    @contextmanager
    def _read(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(self._path, timeout=_BUSY_TIMEOUT_S, isolation_level=None)
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _write(self) -> Generator[sqlite3.Connection, None, None]:
        """One exclusive write transaction, so check-then-insert cannot interleave."""
        with self._read() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    # --- reading ---------------------------------------------------------------------

    @staticmethod
    def _committed(conn: sqlite3.Connection) -> tuple[int, int]:
        spent = conn.execute(
            "SELECT COALESCE(SUM(actual_picousd), 0) FROM reservations WHERE state = 'settled'"
        ).fetchone()[0]
        held = conn.execute(
            "SELECT COALESCE(SUM(reserved_picousd), 0) FROM reservations "
            "WHERE state IN ('reserved', 'submitted', 'ambiguous')"
        ).fetchone()[0]
        return int(spent), int(held)

    def spent_picousd(self) -> int:
        """Actual cost of every settled reservation."""
        with self._read() as conn:
            return self._committed(conn)[0]

    def committed_picousd(self) -> int:
        """Settled cost plus every reserve still held. This is what the cap limits."""
        with self._read() as conn:
            return sum(self._committed(conn))

    def remaining_picousd(self) -> int:
        return self.cap_picousd - self.committed_picousd()

    def reservations(self) -> list[Reservation]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT reservation_id, kind, model, state, reserved_picousd, actual_picousd, "
                "external_id, created_at, updated_at FROM reservations ORDER BY rowid"
            ).fetchall()
        return [Reservation(*row) for row in rows]

    def unresolved(self) -> list[Reservation]:
        """Reservations still holding a reserve: in flight, interrupted or ambiguous."""
        return [r for r in self.reservations() if r.state in _HELD]

    def get(self, reservation_id: str) -> Reservation:
        with self._read() as conn:
            return self._get(conn, reservation_id)

    @staticmethod
    def _get(conn: sqlite3.Connection, reservation_id: str) -> Reservation:
        row = conn.execute(
            "SELECT reservation_id, kind, model, state, reserved_picousd, actual_picousd, "
            "external_id, created_at, updated_at FROM reservations WHERE reservation_id = ?",
            (reservation_id,),
        ).fetchone()
        if row is None:
            msg = f"unknown reservation {reservation_id!r}"
            raise LedgerError(msg)
        return Reservation(*row)

    def requests(self, reservation_id: str) -> list[tuple[str, str]]:
        """The stored ``(custom_id, case_id)`` manifest of a batch, in submission order."""
        with self._read() as conn:
            self._get(conn, reservation_id)
            rows = conn.execute(
                "SELECT custom_id, case_id FROM batch_requests "
                "WHERE reservation_id = ? ORDER BY position",
                (reservation_id,),
            ).fetchall()
        return [(custom_id, case_id) for custom_id, case_id in rows]

    def events(self, reservation_id: str) -> list[LedgerEvent]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT event, detail, at FROM events WHERE reservation_id = ? ORDER BY seq",
                (reservation_id,),
            ).fetchall()
        return [LedgerEvent(*row) for row in rows]

    def summary(self) -> dict[str, str | int]:
        with self._read() as conn:
            spent, held = self._committed(conn)
            unresolved = conn.execute(
                "SELECT COUNT(*) FROM reservations "
                "WHERE state IN ('reserved', 'submitted', 'ambiguous')"
            ).fetchone()[0]
        return {
            "cap_usd": _plain(picousd_to_usd(self.cap_picousd)),
            "spent_usd": _plain(picousd_to_usd(spent)),
            "held_usd": _plain(picousd_to_usd(held)),
            "committed_usd": _plain(picousd_to_usd(spent + held)),
            "remaining_usd": _plain(picousd_to_usd(self.cap_picousd - spent - held)),
            "unresolved": int(unresolved),
        }

    # --- writing ---------------------------------------------------------------------

    def reserve(
        self,
        amount_picousd: int,
        *,
        kind: str,
        model: str,
        requests: Sequence[tuple[str, str]] = (),
    ) -> str:
        """Hold ``amount_picousd`` against the cap, or raise BudgetExceededError.

        ``requests`` is a batch's ``(custom_id, case_id)`` manifest. It is stored in the
        same transaction, so an interrupted submission can still be matched to its batch.
        """
        _check_amount(amount_picousd, minimum=1)
        if kind not in KINDS:
            msg = f"kind must be one of {KINDS}"
            raise ValueError(msg)
        if len({custom_id for custom_id, _ in requests}) != len(requests):
            msg = "duplicate custom_id in batch manifest"
            raise LedgerError(msg)
        reservation_id = uuid.uuid4().hex
        now = _now()
        with self._write() as conn:
            remaining = self.stage_ceiling_picousd - sum(self._committed(conn))
            if amount_picousd > remaining:
                raise BudgetExceededError(amount_picousd, remaining)
            conn.execute(
                "INSERT INTO reservations (reservation_id, kind, model, state, "
                "reserved_picousd, created_at, updated_at) VALUES (?, ?, ?, 'reserved', ?, ?, ?)",
                (reservation_id, kind, model, amount_picousd, now, now),
            )
            conn.executemany(
                "INSERT INTO batch_requests (reservation_id, position, custom_id, case_id) "
                "VALUES (?, ?, ?, ?)",
                [(reservation_id, i, cid, case_id) for i, (cid, case_id) in enumerate(requests)],
            )
            self._log(conn, reservation_id, "reserved", str(amount_picousd))
        return reservation_id

    @staticmethod
    def _log(conn: sqlite3.Connection, reservation_id: str, event: str, detail: str) -> None:
        conn.execute(
            "INSERT INTO events (reservation_id, at, event, detail) VALUES (?, ?, ?, ?)",
            (reservation_id, _now(), event, detail),
        )

    @staticmethod
    def _set_state(conn: sqlite3.Connection, reservation_id: str, state: str) -> None:
        conn.execute(
            "UPDATE reservations SET state = ?, updated_at = ? WHERE reservation_id = ?",
            (state, _now(), reservation_id),
        )

    def attach_external_id(self, reservation_id: str, external_id: str) -> None:
        """Record the provider's id (a batch id). The reservation becomes 'submitted'."""
        with self._write() as conn:
            row = self._get(conn, reservation_id)
            if row.external_id is not None:
                if row.external_id != external_id:
                    msg = f"reservation already has external id {row.external_id!r}"
                    raise LedgerError(msg)
                return
            if row.state not in ("reserved", "ambiguous"):
                msg = f"cannot attach an external id to a {row.state} reservation"
                raise LedgerError(msg)
            conn.execute(
                "UPDATE reservations SET external_id = ? WHERE reservation_id = ?",
                (external_id, reservation_id),
            )
            self._set_state(conn, reservation_id, "submitted")
            self._log(conn, reservation_id, "submitted", external_id)

    def mark_ambiguous(self, reservation_id: str, reason: str) -> None:
        """The outcome is unknown. The reserve stays held."""
        with self._write() as conn:
            row = self._get(conn, reservation_id)
            if row.state not in _HELD:
                msg = f"cannot mark a {row.state} reservation ambiguous"
                raise LedgerError(msg)
            self._set_state(conn, reservation_id, "ambiguous")
            self._log(conn, reservation_id, "ambiguous", reason)

    def release(self, reservation_id: str, reason: str) -> None:
        """Free the reserve. Only for a request the API definitely did not run."""
        with self._write() as conn:
            row = self._get(conn, reservation_id)
            if row.state == "ambiguous":
                msg = "an ambiguous reservation is settled with evidence, never released"
                raise LedgerError(msg)
            if row.state not in ("reserved", "submitted"):
                msg = f"cannot release a {row.state} reservation"
                raise LedgerError(msg)
            self._set_state(conn, reservation_id, "released")
            self._log(conn, reservation_id, "released", reason)

    def settle(
        self, reservation_id: str, actual_picousd: int, *, evidence: str | None = None
    ) -> None:
        """Replace the reserve with the actual cost.

        Settling an ambiguous reservation needs ``evidence``: what the operator checked
        (for example a Console usage export) to learn the real cost.
        """
        _check_amount(actual_picousd, minimum=0)
        with self._write() as conn:
            row = self._get(conn, reservation_id)
            if row.state == "settled":
                if row.actual_picousd != actual_picousd:
                    msg = f"reservation already settled at {row.actual_picousd} pico-USD"
                    raise LedgerError(msg)
                return
            if row.state == "ambiguous" and not (evidence and evidence.strip()):
                msg = "settling an ambiguous reservation requires evidence"
                raise LedgerError(msg)
            if row.state not in _HELD:
                msg = f"cannot settle a {row.state} reservation"
                raise LedgerError(msg)
            conn.execute(
                "UPDATE reservations SET actual_picousd = ? WHERE reservation_id = ?",
                (actual_picousd, reservation_id),
            )
            self._set_state(conn, reservation_id, "settled")
            detail = str(actual_picousd) + (f"; evidence: {evidence}" if evidence else "")
            self._log(conn, reservation_id, "settled", detail)
