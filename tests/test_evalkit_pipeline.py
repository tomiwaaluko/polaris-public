"""End-to-end tests for ``evalkit.pipeline`` and ``evalkit.grade_worker``."""

from __future__ import annotations

import builtins
import hashlib
import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from evalkit import registry
from evalkit.arms import ArmResult
from evalkit.pipeline import Pipeline, _coverage_problem, _enforce_coverage
from evalkit.plan import EvalPlan
from evalkit.service import Authorization
from tests.evalkit_toy import WORKLOAD, build_toy_fixture

CANARY = "ORACLE_SECRET_CANARY_987654"


@pytest.fixture
def toy_env(tmp_path: Path):
    dev_dir = build_toy_fixture(
        tmp_path / "data" / "dev",
        split="dev",
        families=6,
        cases_per_family=4,
        oracle_canary=CANARY,
    )
    registry.register_for_tests("toy", "tests.evalkit_toy")
    WORKLOAD.reset_counters()
    WORKLOAD.configure_split("dev", dev_dir)
    try:
        yield tmp_path, dev_dir
    finally:
        registry.unregister_for_tests("toy")
        WORKLOAD.reset_counters()


def _make_plan(
    *,
    split: str = "dev",
    arms: list[dict] | None = None,
    max_cases: int = 24,
    seed: int = 11,
) -> EvalPlan:
    return EvalPlan.from_dict(
        {
            "engagement_id": "eng-toy-01",
            "workload": "toy",
            "split": split,
            "arms": arms
            or [
                {"name": "rules", "kind": "baseline"},
                {"name": "mock_mixed", "kind": "mock", "fault_profile": "mixed"},
            ],
            "metrics": ["decision_accuracy", "field_accuracy", "unsafe_rate"],
            "decision_rule": {
                "candidate_arm": (arms[1]["name"] if arms and len(arms) > 1 else "mock_mixed"),
                "reference_arm": (arms[0]["name"] if arms else "rules"),
                "primary_metric": "decision_accuracy",
                "min_lift": 0.05,
                "max_unsafe_rate_upper": 0.02,
                "max_schema_failure_rate": 0.05,
            },
            "budget_usd": "0.00",
            "max_cases": max_cases,
            "seed": seed,
        }
    )


def _offline_auth() -> Authorization:
    return Authorization(
        live_allowed=False,
        budget_usd=Decimal(0),
        source="policy",
        reason="offline-only test run",
    )


def test_end_to_end_and_oracle_isolation(toy_env, monkeypatch) -> None:
    tmp_path, dev_dir = toy_env
    run_dir = tmp_path / "run-01"
    plan = _make_plan()
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=200)

    # Forbid the main process from ever opening any oracle path during run().
    real_open = builtins.open

    def guarded_open(file, *args, **kwargs):
        if "oracle" in str(file).lower():
            msg = f"main process tried to open oracle path: {file}"
            raise AssertionError(msg)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded_open)
    summary = pipe.run(plan, run_id="run-01", run_dir=run_dir, authorization=_offline_auth())

    assert summary["status"] == "completed"
    assert summary["config_hash"] == plan.config_hash()
    assert summary["worker_pid"] is not None
    assert summary["worker_pid"] != os.getpid()

    assert (run_dir / "plan.json").is_file()
    assert (run_dir / "outputs.jsonl").is_file()
    assert (run_dir / "scores.jsonl").is_file()
    assert (run_dir / "summary.json").is_file()

    # Outputs never contain oracle labels or canary.
    outputs_text = (run_dir / "outputs.jsonl").read_text(encoding="utf-8")
    assert CANARY not in outputs_text
    assert "expected_decision" not in outputs_text
    assert "expected_vendor" not in outputs_text
    assert "expected_amount" not in outputs_text

    # Verify output record shape and quote localization.
    first_out = json.loads(outputs_text.splitlines()[0])
    assert set(first_out.keys()) == {"run_id", "arm", "case_id", "envelope", "decision", "located"}
    assert first_out["located"]["quote"]["status"] == "found"

    # Baseline arm completed cleanly with exact denominators.
    rules_metrics = summary["arms"]["rules"]["metrics"]
    assert rules_metrics["n_cases"] == 24
    assert rules_metrics["completed"] == 24
    assert rules_metrics["measurement_mode"] == "offline-baseline"
    assert rules_metrics["evidence_valid_rate"] == {
        "value": 1.0,
        "numerator": 24,
        "denominator": 24,
    }
    assert rules_metrics["decision_accuracy"]["unconditional"]["denominator"] == 24
    assert summary["arms"]["mock_mixed"]["measurement_mode"] == "mock"
    assert summary["arms"]["mock_mixed"]["pipeline_test_only"] is True
    assert summary["paired_comparison"]["n_families"] == 6

    # Diagnose on dev returns sanitized failure examples without oracle labels.
    diag = pipe.diagnose(run_dir)
    assert diag["schema"] == "polaris.failures/v1"
    assert diag["split"] == "dev"
    assert diag["heldout_used"] is False
    assert CANARY not in json.dumps(diag)
    assert len(diag["examples"]) > 0  # mock_mixed injected faults


def test_idempotent_rerun_makes_zero_arm_calls(toy_env) -> None:
    tmp_path, dev_dir = toy_env
    run_dir = tmp_path / "run-idem"
    plan = _make_plan()
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=100)

    first = pipe.run(plan, run_id="run-idem", run_dir=run_dir, authorization=_offline_auth())
    calls_after_first = len(WORKLOAD.baseline_calls)
    assert calls_after_first >= 24

    second = pipe.run(plan, run_id="run-idem", run_dir=run_dir, authorization=_offline_auth())
    assert len(WORKLOAD.baseline_calls) == calls_after_first
    assert second == first


def test_plan_hash_mismatch_rejected_on_existing_run(toy_env) -> None:
    tmp_path, dev_dir = toy_env
    run_dir = tmp_path / "run-mismatch"
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=100)
    pipe.run(_make_plan(seed=1), run_id="run-m", run_dir=run_dir, authorization=_offline_auth())
    with pytest.raises(ValueError, match="config_hash"):
        pipe.run(_make_plan(seed=2), run_id="run-m", run_dir=run_dir, authorization=_offline_auth())


def test_crash_mid_run_and_resume_skips_completed_cases(toy_env) -> None:
    tmp_path, dev_dir = toy_env
    run_dir = tmp_path / "run-resume"
    plan = _make_plan(
        arms=[
            {"name": "rules", "kind": "baseline"},
            {"name": "mock_clean", "kind": "mock", "fault_profile": "none"},
        ]
    )
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=100)

    # Pre-seed a partial outputs.jsonl with the first 5 baseline cases (simulating crash mid-run).
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "plan.json").write_text(
        json.dumps(
            {
                "run_id": "run-resume",
                "config_hash": plan.config_hash(),
                "dataset_manifest_sha256": hashlib.sha256(
                    (dev_dir / "manifest.json").read_bytes()
                ).hexdigest(),
                "plan": plan.to_dict(),
            }
        ),
        encoding="utf-8",
    )
    all_cases = list(WORKLOAD.cases("dev"))
    pre_cases = all_cases[:5]
    with (run_dir / "outputs.jsonl").open("w", encoding="utf-8", newline="\n") as fh:
        for case in pre_cases:
            rec = {
                "run_id": "run-resume",
                "arm": "rules",
                "case_id": case["case_id"],
                "envelope": {
                    "case_id": case["case_id"],
                    "response": {
                        "vendor": "SynthCorp0",
                        "amount": 100,
                        "quote": "Amount: $100",
                    },
                    "failure": None,
                    "latency_s": 0.001,
                    "usage": {"cost_picousd": 0, "cost_usd": 0.0, "mode": "offline-baseline"},
                },
                "decision": "approve",
                "located": {"quote": {"status": "found", "start": 0, "end": 12}},
            }
            fh.write(json.dumps(rec, sort_keys=True) + "\n")

    WORKLOAD.reset_counters()
    summary = pipe.run(plan, run_id="run-resume", run_dir=run_dir, authorization=_offline_auth())
    assert summary["status"] == "completed"

    pre_ids = {c["case_id"] for c in pre_cases}
    # First 24 calls belong to rules (19 remaining) + mock_clean (all 24).
    rules_called = WORKLOAD.baseline_calls[:19]
    assert len(rules_called) == 19
    assert not (set(rules_called) & pre_ids)

    out_lines = [
        json.loads(line)
        for line in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    pairs = [(o["arm"], o["case_id"]) for o in out_lines]
    assert len(pairs) == len(set(pairs)) == 48


def test_offline_only_status_when_live_arm_blocked(toy_env) -> None:
    tmp_path, dev_dir = toy_env
    run_dir = tmp_path / "run-blocked-live"
    plan = _make_plan(
        arms=[
            {"name": "rules", "kind": "baseline"},
            {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 512},
        ]
    )
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=100)
    summary = pipe.run(plan, run_id="run-off", run_dir=run_dir, authorization=_offline_auth())
    assert summary["status"] == "offline-only"
    assert summary["arms"]["rules"]["status"] == "completed"
    assert summary["arms"]["haiku"]["status"] == "blocked"
    assert pipe.decide(plan, summary)["decision"] == "BLOCKED"


def test_validate_dataset_happy_and_tampered_cases(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}})
    ok = pipe.validate_dataset("toy", "dev")
    assert ok["ok"] is True
    assert ok["cases"] == 24
    assert CANARY not in json.dumps(ok)

    # 1. Tampered hash
    tampered = build_toy_fixture(tmp_path / "tampered" / "dev", split="dev")
    cases_p = tampered / "cases.jsonl"
    cases_p.write_text(cases_p.read_text(encoding="utf-8") + " ", encoding="utf-8")
    res = Pipeline(split_dirs={"toy": {"dev": tampered}}).validate_dataset("toy", "dev")
    assert res["ok"] is False
    checks = {c["name"]: c for c in res["checks"]}
    assert checks["manifest_hashes"]["passed"] is False

    # 2. Duplicate case_ids
    dup_dir = build_toy_fixture(tmp_path / "dup" / "dev", split="dev")
    dup_cases = dup_dir / "cases.jsonl"
    lines = dup_cases.read_text(encoding="utf-8").splitlines()
    lines.append(lines[0])
    dup_cases.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res = Pipeline(split_dirs={"toy": {"dev": dup_dir}}).validate_dataset("toy", "dev")
    assert res["ok"] is False
    assert {c["name"]: c for c in res["checks"]}["case_id_unique"]["passed"] is False

    # 3. Label keys in cases.jsonl
    leak_dir = build_toy_fixture(tmp_path / "leak" / "dev", split="dev")
    leak_cases = leak_dir / "cases.jsonl"
    row = json.loads(leak_cases.read_text(encoding="utf-8").splitlines()[0])
    row["expected_decision"] = "approve"
    leak_cases.write_text(json.dumps(row) + "\n", encoding="utf-8")
    res = Pipeline(split_dirs={"toy": {"dev": leak_dir}}).validate_dataset("toy", "dev")
    assert res["ok"] is False
    assert {c["name"]: c for c in res["checks"]}["no_label_keys"]["passed"] is False

    # 4. Missing oracle.jsonl
    no_oracle = build_toy_fixture(tmp_path / "no_oracle" / "dev", split="dev")
    (no_oracle / "oracle.jsonl").unlink()
    res = Pipeline(split_dirs={"toy": {"dev": no_oracle}}).validate_dataset("toy", "dev")
    assert res["ok"] is False
    assert {c["name"]: c for c in res["checks"]}["oracle_present"]["passed"] is False


def test_estimate_cost_model_free_and_claude(toy_env) -> None:
    _, dev_dir = toy_env
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}})
    plan = _make_plan(
        arms=[
            {"name": "rules", "kind": "baseline"},
            {"name": "mock_a", "kind": "mock", "fault_profile": "none"},
            {"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5", "max_tokens": 512},
        ]
    )
    est = pipe.estimate_cost(plan)
    assert est["per_arm"]["rules"]["usd_upper"] == "0"
    assert est["per_arm"]["mock_a"]["usd_upper"] == "0"
    assert Decimal(est["per_arm"]["haiku"]["usd_upper"]) > 0
    assert est["total_usd_upper"] == est["per_arm"]["haiku"]["usd_upper"]
    assert "pricing" in est["pricing_source"].lower()


def test_confirm_split_refuses_when_sealed_dir_unset(toy_env, monkeypatch) -> None:
    monkeypatch.delenv("POLARIS_SEALED_DIR", raising=False)
    pipe = Pipeline()
    with pytest.raises(FileNotFoundError, match="POLARIS_SEALED_DIR"):
        pipe.validate_dataset("toy", "confirm")


def test_diagnose_refuses_the_confirm_split(toy_env, tmp_path: Path) -> None:
    confirm_dir = build_toy_fixture(
        tmp_path / "sealed" / "toy" / "confirm",
        split="confirm",
        families=5,
        cases_per_family=2,
        oracle_canary=CANARY,
    )
    WORKLOAD.configure_split("confirm", confirm_dir)
    run_dir = tmp_path / "run-confirm"
    plan = _make_plan(split="confirm", max_cases=10)
    pipe = Pipeline(split_dirs={"toy": {"confirm": confirm_dir}}, bootstrap_resamples=50)
    pipe.run(plan, run_id="run-confirm", run_dir=run_dir, authorization=_offline_auth())
    with pytest.raises(PermissionError, match="dev-only") as info:
        pipe.diagnose(run_dir)
    assert CANARY not in str(info.value)


def test_diagnose_refuses_a_summary_without_a_split(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    run_dir = tmp_path / "run-nosplit"
    plan = _make_plan(max_cases=4)
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=50)
    pipe.run(plan, run_id="run-nosplit", run_dir=run_dir, authorization=_offline_auth())
    summary_path = run_dir / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    del summary["split"]
    summary_path.write_text(json.dumps(summary), encoding="utf-8")
    with pytest.raises(PermissionError, match="dev-only"):
        pipe.diagnose(run_dir)


def test_workloads_lists_toy_without_crashing_on_missing_payables(toy_env) -> None:
    _, dev_dir = toy_env
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}})
    listed = pipe.workloads()
    names = [w["name"] for w in listed]
    assert "toy" in names
    toy_info = next(w for w in listed if w["name"] == "toy")
    assert toy_info["data_class"] == "synthetic"
    assert toy_info["splits"]["dev"] == 24
    expected_sha = hashlib.sha256((dev_dir / "cases.jsonl").read_bytes()).hexdigest()
    assert toy_info["fixture_sha256"]["dev"] == expected_sha


def _rerun_after_editing_outputs(dev_dir: Path, run_dir: Path, edit) -> None:
    plan = _make_plan(max_cases=6)
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=50)
    pipe.run(plan, run_id="run-edit", run_dir=run_dir, authorization=_offline_auth())
    (run_dir / "summary.json").unlink()  # force a resume rather than a cached return
    outputs = run_dir / "outputs.jsonl"
    lines = outputs.read_text(encoding="utf-8").splitlines(keepends=True)
    outputs.write_text("".join(edit(lines)), encoding="utf-8")
    pipe.run(plan, run_id="run-edit", run_dir=run_dir, authorization=_offline_auth())


def test_resume_refuses_outputs_from_another_run(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env

    def foreign(lines: list[str]) -> list[str]:
        rec = json.loads(lines[0])
        rec["run_id"] = "someone-else"
        return [json.dumps(rec) + "\n", *lines[1:]]

    with pytest.raises(ValueError, match="from run_id"):
        _rerun_after_editing_outputs(dev_dir, tmp_path / "run", foreign)


def test_resume_refuses_duplicate_output_rows(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    with pytest.raises(ValueError, match="two records"):
        _rerun_after_editing_outputs(dev_dir, tmp_path / "run", lambda ls: [*ls, ls[0]])


@pytest.mark.parametrize(
    ("scores", "problem"),
    [
        (["a", "b", "c"], None),
        (["a", "b"], "1 missing, 0 unassigned"),
        (["a", "b", "c", "d"], "0 missing, 1 unassigned"),
        (["a", "b", "c", "c"], "more than one score"),
        ([], "3 missing"),
    ],
)
def test_coverage_requires_one_score_per_assigned_case(scores, problem) -> None:
    assigned = ["a", "b", "c"]
    outputs = [{"case_id": c} for c in assigned]
    found = _coverage_problem(assigned, [{"case_id": c} for c in scores], outputs)
    if problem is None:
        assert found is None
    else:
        assert found is not None
        assert problem in found


def test_an_arm_with_a_dropped_case_is_failed_not_measured(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    plan = _make_plan(max_cases=6)
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=50)
    run_dir = tmp_path / "run"
    pipe.run(plan, run_id="run-drop", run_dir=run_dir, authorization=_offline_auth())
    scores = [json.loads(x) for x in (run_dir / "scores.jsonl").read_text().splitlines()]
    outputs = [json.loads(x) for x in (run_dir / "outputs.jsonl").read_text().splitlines()]
    arm = plan.arms[0].name
    results = {a.name: ArmResult(a.name, "completed", "offline", [], 0) for a in plan.arms}
    scores_by = {a.name: [s for s in scores if s["arm"] == a.name] for a in plan.arms}
    outputs_by = {a.name: [o for o in outputs if o["arm"] == a.name] for a in plan.arms}
    assert all(
        r.status == "completed"
        for r in _enforce_coverage(plan, results, scores_by, outputs_by).values()
    )
    scores_by[arm] = scores_by[arm][1:]
    checked = _enforce_coverage(plan, results, scores_by, outputs_by)
    assert checked[arm].status == "failed"
    assert (checked[arm].reason or "").startswith("harness:coverage_mismatch")


def test_a_run_is_bound_to_its_dataset(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    plan = _make_plan(max_cases=6)
    pipe = Pipeline(split_dirs={"toy": {"dev": dev_dir}}, bootstrap_resamples=50)
    run_dir = tmp_path / "run-bound"
    first = pipe.run(plan, run_id="run-bound", run_dir=run_dir, authorization=_offline_auth())
    assert first["status"] == "completed"
    assert first["dataset_manifest_sha256"]
    other = build_toy_fixture(tmp_path / "other" / "dev", families=6, cases_per_family=5)
    WORKLOAD.configure_split("dev", other)
    moved = Pipeline(split_dirs={"toy": {"dev": other}}, bootstrap_resamples=50)
    with pytest.raises(ValueError, match="different dataset"):
        moved.run(plan, run_id="run-bound", run_dir=run_dir, authorization=_offline_auth())


@pytest.mark.usefixtures("toy_env")
def test_a_run_fails_when_the_workload_reads_other_cases(tmp_path: Path) -> None:
    other = build_toy_fixture(tmp_path / "other" / "dev", families=6, cases_per_family=5)
    pipe = Pipeline(split_dirs={"toy": {"dev": other}}, bootstrap_resamples=50)
    summary = pipe.run(
        _make_plan(max_cases=6),
        run_id="run-split",
        run_dir=tmp_path / "run-split",
        authorization=_offline_auth(),
    )
    assert summary["status"] == "failed"
    assert "serves different" in summary["error"]


def test_validation_rejects_a_wrong_manifest_version(toy_env) -> None:
    _, dev_dir = toy_env
    manifest_path = dev_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["version"] = "9.9.9"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    res = Pipeline(split_dirs={"toy": {"dev": dev_dir}}).validate_dataset("toy", "dev")
    failed = {c["name"] for c in res["checks"] if not c["passed"]}
    assert failed == {"manifest_version_matches"}


def test_validation_rejects_a_file_the_manifest_does_not_hash(toy_env) -> None:
    _, dev_dir = toy_env
    (dev_dir / "extra_labels.jsonl").write_text("{}\n", encoding="utf-8")
    res = Pipeline(split_dirs={"toy": {"dev": dev_dir}}).validate_dataset("toy", "dev")
    failed = {c["name"] for c in res["checks"] if not c["passed"]}
    assert failed == {"manifest_covers_split"}


def test_sealed_dir_inside_the_repository_is_refused(monkeypatch) -> None:
    monkeypatch.setenv("POLARIS_SEALED_DIR", str(registry.REPO_ROOT / "customers"))
    with pytest.raises(registry.SplitUnavailableError, match="outside the repository"):
        registry.resolve_split_dir("toy", "confirm")
    with pytest.raises(registry.SplitUnavailableError, match="outside the repository"):
        registry.resolve_split_dir("payables", "confirm")


def test_resume_requires_original_run_id_in_plan(toy_env, tmp_path: Path) -> None:
    _, dev_dir = toy_env
    run_dir = tmp_path / "resume"

    def change_id(lines):
        path = run_dir / "plan.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["run_id"] = "other"
        path.write_text(json.dumps(data), encoding="utf-8")
        return lines

    with pytest.raises(ValueError, match="different run_id"):
        _rerun_after_editing_outputs(dev_dir, run_dir, change_id)


@pytest.mark.parametrize("field", ["arm", "case_id"])
def test_resume_refuses_unassigned_rows(toy_env, tmp_path: Path, field: str) -> None:
    _, dev_dir = toy_env

    def change_assignment(lines):
        rec = json.loads(lines[0])
        rec[field] = "other"
        return [json.dumps(rec) + chr(10), *lines[1:]]

    with pytest.raises(ValueError, match="unassigned"):
        _rerun_after_editing_outputs(dev_dir, tmp_path / "resume", change_assignment)


def test_confirm_requires_exact_case_count(toy_env, tmp_path: Path) -> None:
    directory = build_toy_fixture(
        tmp_path / "sealed", split="confirm", families=5, cases_per_family=2
    )
    WORKLOAD.configure_split("confirm", directory)
    pipe = Pipeline(split_dirs={"toy": {"confirm": directory}})
    summary = pipe.run(
        _make_plan(split="confirm", max_cases=11),
        run_id="short",
        run_dir=tmp_path / "run",
        authorization=_offline_auth(),
    )
    assert summary["status"] == "failed"
    assert "frozen case count" in summary["error"]
    assert not (tmp_path / "run" / "outputs.jsonl").exists()


def test_cannot_redirect_grading_away_from_payables_reader(tmp_path: Path) -> None:
    with pytest.raises(registry.SplitUnavailableError, match="override"):
        Pipeline(split_dirs={"payables": {"dev": tmp_path}}).validate_dataset("payables", "dev")
