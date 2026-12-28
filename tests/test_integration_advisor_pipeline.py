"""The Advisor driving the real evalkit pipeline, and its artifacts checked by the Skills.

Offline only: the plan has a baseline arm and a mock arm, so nothing is billed. The mock
candidate is fault-injected, so the verdict is a pipeline test and not a model result.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from advisor.scripted import parse_script, run_script
from advisor.store import EngagementStore
from advisor.tools import Advisor, engagement_status
from evalkit.pipeline import Pipeline, PipelineService
from polaris_skills.validation import validate

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "polaris" / "plans" / "advisor-payables-dev.json"
SKILL_FOR_TOOL = {
    "create_engagement": "customer-discovery",
    "design_evaluation": "eval-design",
    "diagnose_failures": "failure-analysis",
}


@pytest.fixture(scope="module")
def session(tmp_path_factory):
    root = tmp_path_factory.mktemp("engagement")
    advisor = Advisor(EngagementStore(root), Pipeline(), env_names=(), allowed_workload="payables")
    steps = parse_script(json.loads(SCRIPT.read_text(encoding="utf-8")))
    return advisor, root, steps, run_script(advisor, steps)


def test_cli_default_service_is_the_pipeline():
    assert PipelineService is Pipeline


def test_every_step_goes_as_declared(session):
    _advisor, _root, steps, results = session
    assert len(results) == len(steps)
    assert all(r["as_expected"] for r in results), [r for r in results if not r["as_expected"]]
    refused = {r["tool"]: r["error"]["code"] for r in results if not r["ok"]}
    assert refused == {
        "generate_memo": "illegal_transition",
        "design_evaluation": "frozen_plan_immutable",
        "read_oracle": "unknown_tool",
    }


def test_reaches_memo_with_an_offline_policy(session):
    advisor, root, _steps, _results = session
    status = engagement_status(advisor.store)
    assert status["state"] == "MEMO"
    assert status["policy"]["live_allowed"] is False
    assert status["decision"] == "DO_NOT_ADOPT"
    assert (root / "memo.json").is_file()


@pytest.mark.parametrize("tool", sorted(SKILL_FOR_TOOL))
def test_advisor_artifacts_pass_the_skill_validators(session, tool):
    _advisor, _root, _steps, results = session
    (artifact,) = [r["result"] for r in results if r["tool"] == tool and r["ok"]]
    assert validate(SKILL_FOR_TOOL[tool], artifact) == []


def test_resume_does_not_rerun_settled_calls(session):
    advisor, root, steps, _results = session
    runs_before = sorted(p.name for p in (root / "runs").iterdir())
    events_before = (root / "events.jsonl").read_bytes()
    assert run_script(advisor, steps) == []
    assert sorted(p.name for p in (root / "runs").iterdir()) == runs_before
    assert (root / "events.jsonl").read_bytes() == events_before


def test_candidate_outputs_carry_no_oracle_labels(session):
    _advisor, root, _steps, _results = session
    (run_dir,) = (root / "runs").iterdir()
    outputs = (run_dir / "outputs.jsonl").read_text(encoding="utf-8")
    for key in ("oracle_decision", "injected_value", "target_field"):
        assert f'"{key}"' not in outputs
