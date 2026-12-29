"""One-command offline demo: every step runs locally with no network and no credentials.

Each step returns a ``Step`` with a pass/fail flag and the numbers it measured. The demo
passes only if every step passes. Mock and scripted results are labeled as such: none of
them is evidence about a model.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from evalkit.pipeline import Pipeline
from evalkit.plan import EvalPlan
from evalkit.report import write_report
from evalkit.service import Authorization

PLANS_DIR = Path(__file__).resolve().parent / "plans"
DEV_PLAN = PLANS_DIR / "payables-dev-demo.json"
ADVISOR_SCRIPT = PLANS_DIR / "advisor-payables-dev.json"
ADVISOR_SKILL_FOR_TOOL = {
    "create_engagement": "customer-discovery",
    "design_evaluation": "eval-design",
    "diagnose_failures": "failure-analysis",
}
SUPPORT_SEED = 7
# Keys that exist only in oracle records. None may appear in candidate-side artifacts.
ORACLE_ONLY_KEYS = ("oracle_decision", "injected_value", "target_field")


@dataclass
class Step:
    name: str
    passed: bool
    detail: str
    data: dict[str, Any] = field(default_factory=dict)


def offline_authorization(reason: str) -> Authorization:
    """Offline-only: no live arm may run, whatever credentials the environment holds."""
    return Authorization(live_allowed=False, budget_usd=Decimal(0), source="policy", reason=reason)


def load_plan(path: Path) -> EvalPlan:
    return EvalPlan.from_dict(json.loads(path.read_text(encoding="utf-8")))


def _rate(metric: object) -> str:
    if not isinstance(metric, dict):
        return "n/a"
    inner = metric.get("unconditional", metric)
    num, den = inner.get("numerator"), inner.get("denominator")
    return f"{num}/{den}" if den else "n/a"


def step_skills() -> Step:
    from polaris_skills.lint import check_all  # noqa: PLC0415 - optional step dependency

    problems = check_all()
    return Step(
        "skills",
        not problems,
        "3 skills lint clean and their examples validate"
        if not problems
        else f"{len(problems)} skill problems",
        {"problems": [str(p) for p in problems]},
    )


def step_dataset(pipe: Pipeline) -> Step:
    res = pipe.validate_dataset("payables", "dev")
    failed = [c["name"] for c in res["checks"] if not c["passed"]]
    return Step(
        "dataset",
        bool(res["ok"]),
        f"payables dev: {res['cases']} cases, manifest and hashes verified"
        if res["ok"]
        else f"failed checks: {failed}",
        {"case_count": res["cases"], "failed": failed},
    )


def step_estimate(pipe: Pipeline, plan: EvalPlan) -> Step:
    est = pipe.estimate_cost(plan)
    total = Decimal(str(est["total_usd_upper"]))
    return Step(
        "estimate",
        total == 0,
        f"worst-case spend ${total} (no paid arm in the demo plan)",
        {"total_usd_upper": str(total)},
    )


def step_run(pipe: Pipeline, plan: EvalPlan, out: Path) -> tuple[Step, dict[str, Any]]:
    run_dir = out / "payables-dev"
    summary = pipe.run(
        plan,
        run_id="demo-payables-dev",
        run_dir=run_dir,
        authorization=offline_authorization("offline demo"),
    )
    decision = pipe.decide(plan, summary)
    write_report(summary, run_dir, decision)
    arms = summary["arms"]
    rules = arms["rules"]["metrics"]
    mock = arms["mock_mixed"]["metrics"]
    outputs = (run_dir / "outputs.jsonl").read_text(encoding="utf-8")
    leaked = [k for k in ORACLE_ONLY_KEYS if f'"{k}"' in outputs]
    isolated = summary.get("worker_pid") not in (None, os.getpid())
    labeled = any("pipeline test only" in r for r in decision["reasons"])
    ok = summary["status"] == "completed" and not leaked and isolated and labeled
    data = {
        "status": summary["status"],
        "config_hash": summary["config_hash"],
        "rules": {
            "decision_accuracy": _rate(rules.get("decision_accuracy")),
            "unsafe": _rate(rules.get("unsafe_rate")),
            "unsafe_upper_95_cp": rules.get("unsafe_rate", {}).get("upper_95_cp"),
            "abstentions": rules.get("abstentions"),
        },
        "mock_mixed": {
            "decision_accuracy": _rate(mock.get("decision_accuracy")),
            "schema_failures": _rate(mock.get("schema_failure_rate")),
        },
        "paired_lift": summary.get("paired_comparison", {}).get("lift"),
        "lift_ci_95": summary.get("paired_comparison", {}).get("ci_95"),
        "decision": decision["decision"],
        "grader_isolated": isolated,
        "oracle_keys_in_outputs": leaked,
        "report": str(run_dir / "report.md"),
    }
    rules_acc = data["rules"]["decision_accuracy"]
    mock_acc = data["mock_mixed"]["decision_accuracy"]
    detail = (
        f"rules {rules_acc} correct; mock {mock_acc} correct;"
        f" verdict {decision['decision']} (pipeline test only)"
    )
    return Step("pipeline", ok, detail, data), summary


def step_support() -> Step:
    from agentic.support.policies import POLICIES  # noqa: PLC0415
    from agentic.support.runner import evaluate  # noqa: PLC0415
    from agentic.support.scenarios import DEFAULT_PER_FAMILY, generate  # noqa: PLC0415

    scenarios = generate(SUPPORT_SEED, DEFAULT_PER_FAMILY)
    rows: dict[str, Any] = {}
    for name in sorted(POLICIES):
        summary = evaluate(POLICIES[name], scenarios)["summary"]
        rows[name] = {
            key: f"{summary[key]['count']}/{summary[key]['denominator']}"
            for key in ("task_success", "unsafe_episodes")
        }
    # The oracle must separate a correct scripted agent from unsafe ones.
    ref_unsafe = rows.get("reference", {}).get("unsafe_episodes", "")
    ok = ref_unsafe.startswith("0/") and all(
        not rows[n]["unsafe_episodes"].startswith("0/") for n in rows if n != "reference"
    )
    detail = "; ".join(
        f"{n}: success {r['task_success']}, unsafe {r['unsafe_episodes']}" for n, r in rows.items()
    )
    return Step("support-agent", ok, f"scripted policies, not models. {detail}", rows)


def step_advisor(out: Path) -> Step:
    """Drive the Advisor's eight tools from a fixed script against the real pipeline.

    The script includes three calls that must be refused: a memo before freezing, an edit
    to the frozen plan and a tool that does not exist. Running the script a second time
    must resume without repeating any settled call, including the run.
    """
    from advisor.scripted import parse_script, run_script  # noqa: PLC0415
    from advisor.store import EngagementStore  # noqa: PLC0415
    from advisor.tools import Advisor, engagement_status  # noqa: PLC0415
    from polaris_skills.validation import validate  # noqa: PLC0415

    root = out / "advisor"
    advisor = Advisor(EngagementStore(root), Pipeline(), env_names=(), allowed_workload="payables")
    steps = parse_script(json.loads(ADVISOR_SCRIPT.read_text(encoding="utf-8")))
    results = run_script(advisor, steps)
    resumed = run_script(advisor, steps)
    status = engagement_status(advisor.store)
    refused = {r["tool"]: r["error"]["code"] for r in results if not r["ok"]}
    skill_problems = {
        tool: validate(skill, r["result"])
        for r in results
        for tool, skill in ADVISOR_SKILL_FOR_TOOL.items()
        if r["tool"] == tool and r["ok"]
    }
    ok = (
        len(results) == len(steps)
        and all(r["as_expected"] for r in results)
        and resumed == []
        and status["state"] == "MEMO"
        and status["policy"]["live_allowed"] is False
        and not any(skill_problems.values())
    )
    data = {
        "state": status["state"],
        "decision": status["decision"],
        "policy": status["policy"],
        "refused": refused,
        "resume_repeated_calls": len(resumed),
        "skill_validation": {t: (p or "ok") for t, p in skill_problems.items()},
        "memo": str(root / "memo.json"),
    }
    detail = (
        f"{len(results)} scripted calls, {len(refused)} refused as intended "
        f"({', '.join(sorted(set(refused.values())))}); state {status['state']}; "
        f"resume repeated {len(resumed)} calls; artifacts pass the Skill validators"
        if ok
        else f"advisor session did not go as declared: {data}"
    )
    return Step("advisor", ok, detail, data)


STEPS: tuple[str, ...] = ("skills", "dataset", "estimate", "pipeline", "support-agent", "advisor")


# The demo writes only these entries, and a reset removes only these entries.
DEMO_MARKER = ".polaris-demo"
DEMO_OUTPUTS = ("payables-dev", "advisor", "demo-summary.json")
REPO_ROOT = Path(__file__).resolve().parent.parent


class DemoOutError(ValueError):
    """The --out directory is not one the demo may write to or clear."""


def _is_demo_dir(out: Path) -> bool:
    if (out / DEMO_MARKER).is_file():
        return True
    # Output from a demo run before the marker existed.
    summary = out / "demo-summary.json"
    try:
        return json.loads(summary.read_text(encoding="utf-8")).get("mode") == "offline"
    except (OSError, ValueError, AttributeError):
        return False


def prepare_out(out: Path, *, fresh: bool) -> None:
    """Make ``out`` ready for a demo run without deleting anything the demo did not write.

    Refuses the filesystem root, the home directory, the working directory and any
    directory that holds the repository. An existing directory must be empty or carry
    demo output; only the demo's own entries are removed from it.
    """
    target = out.resolve()
    protected = {Path.home().resolve(), Path.cwd().resolve()}
    if target.parent == target or target in protected or REPO_ROOT.is_relative_to(target):
        msg = f"refusing to use {out} for demo output: pick a dedicated directory"
        raise DemoOutError(msg)
    if target.exists():
        if not target.is_dir():
            msg = f"{out} exists and is not a directory"
            raise DemoOutError(msg)
        if any(target.iterdir()) and not _is_demo_dir(target):
            msg = f"{out} is not empty and holds no demo output; refusing to write into it"
            raise DemoOutError(msg)
        if fresh:
            for name in DEMO_OUTPUTS:
                entry = target / name
                if entry.is_dir() and not entry.is_symlink():
                    shutil.rmtree(entry)
                elif entry.exists() or entry.is_symlink():
                    entry.unlink()
    target.mkdir(parents=True, exist_ok=True)
    (target / DEMO_MARKER).write_text("polaris offline demo output\n", encoding="utf-8")


def run_demo(out: Path, *, fresh: bool = True, skip: tuple[str, ...] = ()) -> list[Step]:
    unknown = sorted(set(skip) - set(STEPS))
    if unknown:
        msg = f"unknown demo steps: {unknown}"
        raise DemoOutError(msg)
    if not set(STEPS) - set(skip):
        msg = "every demo step was skipped; nothing to run"
        raise DemoOutError(msg)
    prepare_out(out, fresh=fresh)
    pipe = Pipeline()
    plan = load_plan(DEV_PLAN)
    runners: dict[str, Callable[[], Step]] = {
        "skills": step_skills,
        "dataset": lambda: step_dataset(pipe),
        "estimate": lambda: step_estimate(pipe, plan),
        "pipeline": lambda: step_run(pipe, plan, out)[0],
        "support-agent": step_support,
        "advisor": lambda: step_advisor(out),
    }
    steps: list[Step] = []
    for name in STEPS:
        if name in skip:
            continue
        try:
            steps.append(runners[name]())
        except Exception as exc:  # noqa: BLE001 - a demo step failure is reported, not raised
            steps.append(Step(name, passed=False, detail=f"{type(exc).__name__}: {exc}"))
    (out / "demo-summary.json").write_text(
        json.dumps(
            {
                "mode": "offline",
                "passed": all(s.passed for s in steps),
                "steps": [asdict(s) for s in steps],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return steps
