"""Durable state of one engagement: an atomic checkpoint and an append-only event log.

``checkpoint.json`` is the source of truth and is replaced atomically. ``events.jsonl``
is an audit trail with no argument text: strings that are not plain identifiers are
replaced by their sha256 and length.

Two OS-level locks (released by the OS if the process dies) guard the directory. The
dispatch lock is held for a whole tool call, so two drivers cannot run one engagement
at once. The commit lock is held only while files are read or written, so an operator
can cancel while a run is in progress; the run's own commit then fails.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, fields, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, NoReturn

from advisor.state import State

CHECKPOINT_VERSION = "polaris.advisor.checkpoint/v1"
_PLAIN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
_REPLACE_ATTEMPTS = 5


class StoreError(RuntimeError):
    """The engagement directory cannot be used. ``code`` is stable and machine-readable."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _fail(code: str, message: str) -> NoReturn:
    raise StoreError(code, message)


@dataclass(frozen=True)
class Checkpoint:
    """Everything needed to resume. Immutable; change it with ``dataclasses.replace``."""

    seq: int = 0
    engagement_id: str | None = None
    state: State | None = None
    discovery: dict[str, Any] | None = None
    design: dict[str, Any] | None = None
    frozen: dict[str, Any] | None = None  # {"plan", "config_hash", "authorization"}
    run: dict[str, Any] | None = None  # {"run_id", "summary"}
    memo: dict[str, Any] | None = None
    reserved_session_usd: str = "0"  # upper bound handed to live Advisor sessions so far
    settled: tuple[str, ...] = ()  # digests of successful calls, in order

    def to_json(self) -> str:
        data = {"schema": CHECKPOINT_VERSION, **asdict(self)}
        return json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Checkpoint:
        data = json.loads(text)
        if not isinstance(data, dict) or data.pop("schema", None) != CHECKPOINT_VERSION:
            msg = "unknown checkpoint schema"
            raise ValueError(msg)
        if set(data) != {f.name for f in fields(cls)}:
            msg = "unexpected checkpoint fields"
            raise ValueError(msg)
        state = data.pop("state")
        settled = tuple(data.pop("settled"))
        return cls(state=None if state is None else State(state), settled=settled, **data)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def redact(value: object) -> Any:  # noqa: ANN401 - any JSON value
    """Make a value safe for the event log: identifiers and numbers pass, text does not."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if _PLAIN_ID.fullmatch(value):
            return value
        return {"sha256": sha256_text(value), "chars": len(value)}
    if isinstance(value, Mapping):
        return {str(k): redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return {"type": type(value).__name__}


if sys.platform == "win32":
    import msvcrt

    def _try_lock(handle: IO[bytes]) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_lock(handle: IO[bytes]) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _unlock(handle: IO[bytes]) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def _file_lock(path: Path, *, wait_s: float) -> Generator[None]:
    with path.open("a+b") as handle:
        deadline = time.monotonic() + wait_s
        while not _try_lock(handle):
            if time.monotonic() >= deadline:
                _fail("engagement_busy", "another call is using this engagement")
            time.sleep(0.02)
        try:
            yield
        finally:
            _unlock(handle)


def write_atomic(path: Path, text: str) -> None:
    """Write to a temp file in the same directory, fsync, then ``os.replace``."""
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    for attempt in range(1, _REPLACE_ATTEMPTS + 1):
        try:
            os.replace(temp, path)  # noqa: PTH105 - named in the crash-safety contract
        except PermissionError:  # Windows: a scanner can hold the target open briefly
            if attempt == _REPLACE_ATTEMPTS:
                raise
            time.sleep(0.02 * attempt)
        else:
            return


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class EngagementStore:
    """One engagement directory."""

    def __init__(self, root: Path, *, clock: Callable[[], str] = _utc_now) -> None:
        self.root = root.resolve()
        self.checkpoint_path = self.root / "checkpoint.json"
        self.events_path = self.root / "events.jsonl"
        self._clock = clock

    def run_dir(self, run_id: str) -> Path:
        return self.root / "runs" / run_id

    @contextmanager
    def dispatch_lock(self) -> Generator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        with _file_lock(self.root / ".dispatch.lock", wait_s=0):
            yield

    @contextmanager
    def _commit_lock(self) -> Generator[None]:
        self.root.mkdir(parents=True, exist_ok=True)
        with _file_lock(self.root / ".commit.lock", wait_s=5):
            yield

    def _read(self) -> Checkpoint:
        try:
            return Checkpoint.from_json(self.checkpoint_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Checkpoint()
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            _fail("checkpoint_corrupt", f"checkpoint.json is unusable: {type(exc).__name__}")

    def load(self) -> Checkpoint:
        """Current checkpoint, or an empty one if nothing has been committed."""
        if not self.root.is_dir():
            return Checkpoint()
        with self._commit_lock():
            return self._read()

    def commit(self, new: Checkpoint, *, tool: str, info: Mapping[str, object]) -> Checkpoint:
        """Persist ``new`` if nobody committed since the checkpoint it was derived from."""
        with self._commit_lock():
            current = self._read()
            if current.seq != new.seq:
                if current.state is State.CANCELLED:
                    _fail("cancelled", "the operator cancelled this engagement")
                _fail("checkpoint_conflict", "the engagement changed during this call")
            return self._save(current, new, tool, info)

    def cancel(self, reason: str) -> Checkpoint:
        """Operator action: move any existing engagement to CANCELLED."""
        if not self.root.is_dir():
            _fail("no_engagement", "there is no engagement in this directory")
        with self._commit_lock():
            current = self._read()
            if current.seq == 0:
                _fail("no_engagement", "there is no engagement in this directory")
            if current.state is State.CANCELLED:
                return current
            cancelled = replace(current, state=State.CANCELLED)
            # Operator prose can look like a safe identifier. Keep it out of diagnostics.
            return self._save(
                current, cancelled, "operator_cancel", {"reason_supplied": bool(reason)}
            )

    def log_event(self, tool: str, info: Mapping[str, object], *, error: str | None = None) -> None:
        """Record a refused call or a note. The checkpoint is not touched."""
        with self._commit_lock():
            current = self._read()
            self._append(tool, current.state, current, info, error=error)

    def frozen_hash_on_record(self) -> str | None:
        """The config hash the last successful freeze wrote to ``events.jsonl``.

        The checkpoint carries its own copy of the frozen hash, so an edit to both the
        plan and that copy would pass a self-check. The event log is append-only and
        was written at freeze time; comparing against it catches that edit. It is a
        consistency check against local edits, not a signature.
        """
        try:
            lines = self.events_path.read_text(encoding="ascii").splitlines()
        except (FileNotFoundError, UnicodeDecodeError):
            return None
        found: str | None = None
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict) or event.get("tool") != "freeze_evaluation":
                continue
            info = event.get("info")
            value = info.get("config_hash") if isinstance(info, dict) else None
            if event.get("ok") is True and isinstance(value, str):
                found = value
        return found

    def _save(
        self, current: Checkpoint, new: Checkpoint, tool: str, info: Mapping[str, object]
    ) -> Checkpoint:
        saved = replace(new, seq=current.seq + 1)
        write_atomic(self.checkpoint_path, saved.to_json())
        self._append(tool, current.state, saved, info, error=None)
        return saved

    def _append(
        self,
        tool: str,
        before: State | None,
        after: Checkpoint,
        info: Mapping[str, object],
        *,
        error: str | None,
    ) -> None:
        event = {
            "ts": self._clock(),
            "seq": after.seq,
            "tool": tool,
            "state_before": before,
            "state_after": after.state,
            "ok": error is None,
            "error": error,
            "info": redact(info),
        }
        line = json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n"
        with self.events_path.open("a+b") as handle:
            if handle.seek(0, os.SEEK_END):
                handle.seek(-1, os.SEEK_END)
                if handle.read(1) != b"\n":  # a crash tore the previous line
                    line = "\n" + line
            handle.write(line.encode("ascii"))
            handle.flush()
            os.fsync(handle.fileno())
