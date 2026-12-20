from collections import Counter
from pathlib import Path

import pytest

import analysis.run_dev
from analysis.run_dev import latency_sample, run_sync, save_score


def test_latency_draw_is_proportional_and_repeatable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis.run_dev, "SEED", 42)
    cases = [{"case_id": f"{group}-{i}", "pathway": group} for group in "ABC" for i in range(24)]
    drawn = latency_sample(cases)
    assert drawn == latency_sample(cases)
    assert Counter(row["pathway"] for row in drawn) == {"A": 20, "B": 20, "C": 20}
    assert len({row["case_id"] for row in drawn}) == 60


def test_paid_checkpoint_will_not_repeat_ambiguous_work(tmp_path: Path) -> None:
    calls = []

    def handler(case: dict) -> dict:
        calls.append(case["case_id"])
        if case["case_id"] == "b":
            raise TimeoutError
        return {"case_id": case["case_id"], "response": {}, "failure": None}

    cases = [{"case_id": "a"}, {"case_id": "b"}]
    with pytest.raises(TimeoutError):
        run_sync(tmp_path, cases, handler, paid=True)
    with pytest.raises(FileExistsError):
        run_sync(tmp_path, cases, handler, paid=True)
    assert calls == ["a", "b"]


def test_only_infrastructure_failures_retry(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("analysis.run_dev.time.sleep", lambda _: None)
    calls = Counter()

    def handler(case: dict) -> dict:
        case_id = case["case_id"]
        calls[case_id] += 1
        failures = {"infra": "infra:rate_limited", "model": "model:truncated", "unknown": "infra:unknown_response"}
        return {"case_id": case_id, "failure": failures[case_id]}

    run_sync(tmp_path, [{"case_id": value} for value in ("infra", "model", "unknown")], handler, paid=True)
    assert calls == {"infra": 5, "model": 1, "unknown": 1}


def test_incomplete_latency_does_not_publish_percentiles(tmp_path: Path) -> None:
    cases = [{"case_id": "a"}, {"case_id": "b"}]
    envelopes = [
        {"case_id": "a", "failure": None, "latency_s": 1, "usage": None},
        {"case_id": "b", "failure": "infra:unknown_response", "latency_s": None, "usage": None},
    ]
    report = save_score(tmp_path, cases, envelopes, latency=True)
    assert report["status"] == "CANNOT-MEASURE"
    assert report["p50_seconds"] is None and report["p95_seconds"] is None


def test_sync_latency_includes_the_previous_attempt_and_backoff(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("analysis.run_dev.time.sleep", lambda _: None)
    timestamps = iter([0, 1, 2, 6])
    monkeypatch.setattr("analysis.run_dev.time.perf_counter", lambda: next(timestamps))
    outcomes = iter([
        {"case_id": "a", "failure": "infra:rate_limited", "latency_s": None},
        {"case_id": "a", "failure": None, "latency_s": 2},
    ])
    cases = [{"case_id": "a"}]
    first = run_sync(tmp_path, cases, lambda _: next(outcomes), paid=True)
    reopened = run_sync(tmp_path, cases, lambda _: pytest.fail("Unexpected request"), paid=True)
    assert first == reopened and first[0]["latency_s"] == 5
