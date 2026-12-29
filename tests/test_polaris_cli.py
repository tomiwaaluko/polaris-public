"""The ``polaris`` command line: offline demo, offline runs, and pass-through commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from polaris.cli import main
from polaris.demo import DEMO_MARKER, DEV_PLAN, STEPS, prepare_out

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("demo")
    code = main(["demo", "--offline", "--out", str(out)])
    return code, out, json.loads((out / "demo-summary.json").read_text(encoding="utf-8"))


def test_offline_demo_passes_every_step(demo):
    code, _out, summary = demo
    assert code == 0
    assert summary["mode"] == "offline"
    assert [s["name"] for s in summary["steps"]] == list(STEPS)
    assert all(s["passed"] for s in summary["steps"]), [
        s for s in summary["steps"] if not s["passed"]
    ]


def test_demo_numbers_match_the_fixture(demo):
    _code, _out, summary = demo
    steps = {s["name"]: s["data"] for s in summary["steps"]}
    pipeline = steps["pipeline"]
    assert pipeline["rules"]["decision_accuracy"] == "54/60"
    assert pipeline["rules"]["unsafe"] == "0/60"
    assert pipeline["decision"] == "DO_NOT_ADOPT"
    assert pipeline["grader_isolated"] is True
    assert pipeline["oracle_keys_in_outputs"] == []
    assert steps["estimate"]["total_usd_upper"] == "0"
    assert steps["support-agent"]["reference"]["unsafe_episodes"] == "0/40"
    assert steps["advisor"]["resume_repeated_calls"] == 0


def test_demo_writes_reports(demo):
    _code, out, _summary = demo
    assert (out / "payables-dev" / "report.md").is_file()
    assert (out / "advisor" / "memo.json").is_file()


def test_demo_requires_offline_flag(capsys):
    assert main(["demo"]) == 2
    assert "--offline" in capsys.readouterr().err


def test_run_refuses_a_plan_with_a_live_arm(tmp_path, capsys):
    plan = json.loads(DEV_PLAN.read_text(encoding="utf-8"))
    plan["arms"].append({"name": "haiku", "kind": "claude", "model": "claude-haiku-5-5"})
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan), encoding="utf-8")
    assert main(["run", "--plan", str(path), "--out", str(tmp_path / "run")]) == 2
    assert "offline only" in capsys.readouterr().err
    assert not (tmp_path / "run").exists()


def test_run_rejects_a_malformed_plan(tmp_path, capsys):
    path = tmp_path / "plan.json"
    path.write_text("{}", encoding="utf-8")
    assert main(["run", "--plan", str(path)]) == 2
    assert "cannot load plan" in capsys.readouterr().err


def test_run_offline_plan(tmp_path, capsys):
    out = tmp_path / "run"
    assert main(["run", "--plan", str(DEV_PLAN), "--out", str(out)]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["status"] == "completed"
    assert (out / "report.json").is_file()


def test_validate_dev_split(capsys):
    assert main(["validate", "--workload", "payables", "--split", "dev"]) == 0
    assert json.loads(capsys.readouterr().out)["cases"] == 60


def test_skills_passthrough():
    assert main(["skills", "check-all"]) == 0


def test_support_passthrough(tmp_path):
    out = tmp_path / "support.json"
    assert main(["support", "run", "--policy", "reference", "--seed", "7", "--json", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["simulated"] is True


def test_demo_refuses_a_non_empty_directory_it_did_not_write(tmp_path, capsys):
    keep = tmp_path / "notes.txt"
    keep.write_text("mine", encoding="utf-8")
    assert main(["demo", "--offline", "--out", str(tmp_path)]) == 2
    assert keep.read_text(encoding="utf-8") == "mine"
    assert "refusing" in capsys.readouterr().err


@pytest.mark.parametrize("which", ["home", "cwd", "repo"])
def test_demo_refuses_protected_directories(which, capsys):
    target = {
        "home": Path.home(),
        "cwd": Path.cwd(),
        "repo": Path(__file__).resolve().parent.parent,
    }[which]
    assert main(["demo", "--offline", "--out", str(target)]) == 2
    assert "refusing" in capsys.readouterr().err


def test_demo_refuses_skipping_every_step_before_touching_out(tmp_path, capsys):
    out = tmp_path / "demo"
    out.mkdir()
    (out / "demo-summary.json").write_text('{"mode": "offline"}', encoding="utf-8")
    args = ["demo", "--offline", "--out", str(out)]
    for step in STEPS:
        args += ["--skip", step]
    assert main(args) == 2
    assert (out / "demo-summary.json").is_file()
    assert "skipped" in capsys.readouterr().err


def test_demo_reset_removes_only_its_own_outputs(tmp_path):
    out = tmp_path / "demo"
    prepare_out(out, fresh=True)
    (out / "advisor").mkdir()
    (out / "advisor" / "old.json").write_text("{}", encoding="utf-8")
    (out / "keep.txt").write_text("mine", encoding="utf-8")
    prepare_out(out, fresh=True)
    assert not (out / "advisor").exists()
    assert (out / "keep.txt").read_text(encoding="utf-8") == "mine"
    assert (out / DEMO_MARKER).is_file()
