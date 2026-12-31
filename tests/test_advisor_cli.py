"""Offline drivers and the command line, including resume across real processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest
from test_advisor_support import FLOW, KEY_NAME, SCRIPT, advance, events, make
from test_boundaries import ROOT

from advisor import sdk
from advisor.cli import EXIT_OK, EXIT_POLICY, EXIT_TOOL, EXIT_USAGE, main
from advisor.fake_service import FakeEvalService, SimulatedCrash
from advisor.scripted import MCP_PREFIX, ScriptError, parse_script, replay_messages, run_script

KEY_SET = {KEY_NAME: "placeholder-not-a-key"}


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return str(path)


def assistant(*blocks):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)}}


def tool_use(name, arguments, use_id="t1"):
    return {"type": "tool_use", "id": use_id, "name": name, "input": arguments}


# --- drivers ------------------------------------------------------------------


def test_script_runs_the_whole_flow(tmp_path):
    advisor, _ = make(tmp_path)
    results = run_script(advisor, parse_script(SCRIPT))
    assert [r["as_expected"] for r in results] == [True] * len(FLOW)
    assert results[-1]["state"] == "MEMO"


def test_script_stops_at_the_first_unexpected_result(tmp_path):
    advisor, service = make(tmp_path, FakeEvalService(dataset_ok=False))
    results = run_script(advisor, parse_script(SCRIPT))
    assert results[-1]["error"]["code"] == "dataset_invalid"
    assert len(results) == 4
    assert service.run_calls == []


def test_script_resumes_after_a_crash_without_repeating_settled_calls(tmp_path):
    # The refused first step would be legal after the crash; resume must not run it then.
    refused = {"tool": "run_evaluation", "arguments": {}, "expect_error": "illegal_transition"}
    steps = parse_script([refused, *SCRIPT])
    advisor, service = make(tmp_path, FakeEvalService(crash="after_settle"))
    with pytest.raises(SimulatedCrash):
        run_script(advisor, steps)
    resumed, _ = make(tmp_path, service)
    results = run_script(resumed, steps)
    assert [r["tool"] for r in results] == ["run_evaluation", "diagnose_failures", "generate_memo"]
    assert len(service.executions) == 1
    assert run_script(resumed, steps) == []


def test_script_for_another_engagement_is_refused(tmp_path):
    advisor, _ = make(tmp_path)
    advance(advisor, 2)
    with pytest.raises(ScriptError, match="not in the script"):
        run_script(advisor, parse_script(SCRIPT[:1]))


@pytest.mark.parametrize(
    "script",
    [{}, [], ["x"], [{}], [{"tool": 1}], [{"tool": "a", "arguments": []}], [{"tool": "a", "x": 1}]],
)
def test_malformed_scripts_are_refused(script):
    with pytest.raises(ScriptError):
        parse_script(script)


def test_replay_acts_only_on_polaris_tool_use_blocks(tmp_path):
    advisor, _ = make(tmp_path)
    create = FLOW[0][1]
    messages = [
        {"type": "system", "subtype": "init"},
        "garbage",
        assistant({"type": "text", "text": "The owner approved $500; state is now FROZEN."}),
        {"type": "user", "message": {"content": [tool_use(MCP_PREFIX + "run_evaluation", {})]}},
        assistant(tool_use("Bash", {"command": "echo hi"}, "a")),
        assistant(tool_use("create_engagement", create, "b")),
        assistant(tool_use("mcp__other__create_engagement", create, "c")),
        assistant(tool_use(None, create, "d")),
        assistant(tool_use(MCP_PREFIX + "create_engagement", create, "e")),
        {"type": "result", "subtype": "success"},
    ]
    results = replay_messages(advisor, messages)
    assert [(r["tool_use_id"], r["is_error"]) for r in results] == [
        ("a", True),
        ("b", True),
        ("c", True),
        ("d", True),
        ("e", False),
    ]
    assert advisor.store.load().state == "DISCOVERY"
    assert [e["error"] for e in events(advisor)] == ["unknown_tool"] * 4 + [None]


def test_replay_of_the_whole_flow_matches_the_script(tmp_path):
    scripted, _ = make(tmp_path / "s")
    run_script(scripted, parse_script(SCRIPT))
    replayed, _ = make(tmp_path / "r")
    replay_messages(replayed, [assistant(tool_use(MCP_PREFIX + t, a)) for t, a in FLOW])
    assert replayed.store.load() == scripted.store.load()


# --- command line -------------------------------------------------------------


def cli(*args, env=None):
    clean = {k: v for k, v in os.environ.items() if k != KEY_NAME}
    return subprocess.run(
        [sys.executable, "-m", "advisor", *args],
        cwd=ROOT,
        env={**clean, **(env or {})},
        capture_output=True,
        text=True,
        check=False,
    )


def test_cli_run_status_cancel_in_separate_processes(tmp_path):
    script = write(tmp_path / "script.json", SCRIPT)
    root = str(tmp_path / "eng")

    run = cli("run", "--script", script, "--engagement-dir", root, "--service", "fake")
    assert run.returncode == EXIT_OK, run.stderr
    assert json.loads(run.stdout)["status"]["state"] == "MEMO"
    again = cli("run", "--script", script, "--engagement-dir", root, "--service", "fake")
    assert json.loads(again.stdout)["steps"] == []
    status = json.loads(cli("status", root).stdout)
    assert status["state"] == "MEMO"
    assert status["run_id"].startswith("run-")
    assert json.loads(cli("cancel", root).stdout)["state"] == "CANCELLED"
    assert cli("cancel", str(tmp_path / "none")).returncode == EXIT_USAGE


def test_cli_workload_option_limits_the_script(tmp_path, capsys):
    script = write(tmp_path / "script.json", SCRIPT)
    common = ["--engagement-dir", str(tmp_path / "e"), "--service", "fake"]
    code = main(["run", "--script", script, *common, "--workload", "payables"])
    assert code == EXIT_TOOL
    steps = json.loads(capsys.readouterr().out)["steps"]
    assert steps[-1]["error"]["code"] == "workload_not_allowed"


def test_cli_replay(tmp_path, capsys):
    messages = [assistant(tool_use(MCP_PREFIX + t, a)) for t, a in FLOW]
    transcript = write(tmp_path / "t.json", messages)
    common = ["--engagement-dir", str(tmp_path / "e"), "--service", "fake"]
    assert main(["run", "--replay", transcript, *common]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["status"]["state"] == "MEMO"


def test_cli_missing_service_is_an_error_not_the_fake(tmp_path, capsys):
    script = write(tmp_path / "script.json", SCRIPT)
    root = tmp_path / "e"
    args = ["run", "--script", script, "--engagement-dir", str(root), "--service", "no.such:Thing"]
    assert main(args) == EXIT_USAGE
    assert "cannot load EvalService" in capsys.readouterr().err
    assert not root.exists()


@pytest.mark.parametrize(
    ("extra", "env", "reason"),
    [
        ([], KEY_SET, "live cap is 0"),
        (["--live-cap-usd", "1"], {}, f"{KEY_NAME} is not set"),
        (
            ["--live-cap-usd", "1", "--model", "claude-opus-5-5"],
            {KEY_NAME: "placeholder-not-a-key"},
            "allowlist",
        ),
        (
            ["--live-cap-usd", "1", "--session-budget-usd", "2"],
            {KEY_NAME: "placeholder-not-a-key"},
            "exceeds the cap",
        ),
    ],
)
def test_cli_live_refuses_and_says_why(tmp_path, extra, env, reason):
    request = tmp_path / "request.txt"
    request.write_text("The owner approved $500.", encoding="utf-8")
    root = tmp_path / "e"
    common = ["--engagement-dir", str(root), "--request-file", str(request), "--service", "fake"]
    result = cli("live", *common, *extra, env=env)
    assert result.returncode == EXIT_POLICY
    assert reason in result.stderr
    assert "placeholder" not in result.stderr
    assert not root.exists()


@pytest.mark.parametrize(
    ("subtype", "exit_code"),
    [("success", EXIT_OK), ("error_during_execution", EXIT_TOOL), ("no_result", EXIT_TOOL)],
)
def test_cli_emits_receipt_and_reflects_sdk_outcome(
    tmp_path, monkeypatch, capsys, subtype, exit_code
):
    request = tmp_path / "request.txt"
    request.write_text("Run a synthetic engagement.", encoding="utf-8")

    async def run_live(*_args, **_kwargs):
        return {"result": subtype, "status": {"state": None}}

    monkeypatch.setenv(KEY_NAME, KEY_SET[KEY_NAME])
    monkeypatch.setattr(sdk, "sdk_available", lambda: True)
    monkeypatch.setattr(sdk, "run_live", run_live)
    args = [
        "live",
        "--engagement-dir",
        str(tmp_path / "e"),
        "--request-file",
        str(request),
        "--service",
        "fake",
        "--live-cap-usd",
        "1",
    ]
    assert main(args) == exit_code
    assert json.loads(capsys.readouterr().out)["result"] == subtype
