"""The tool dispatcher: the only path from a model or a script to an engagement.

``Advisor.dispatch(tool, arguments)`` takes and returns plain JSON data. Checks run in a
fixed order: known tool, size and JSON validity, frozen-plan protection, state machine,
closed input schema, then the tool. A refused call returns
``{"ok": false, "error": {"code", "message"}}`` and leaves the checkpoint unchanged. The
one exception is a run that starts and then errors: it stays EXECUTING and can resume.

Text inside arguments is stored as data. No branch in this module reads it.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import Callable, Container, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, NoReturn

from jsonschema import Draft202012Validator

from advisor.policy import OperatorConfig, authorize_plan, parse_usd
from advisor.schemas import INPUT_SCHEMAS, PLAN_ARGUMENTS
from advisor.state import TRANSITIONS, State, is_legal, next_tools
from advisor.store import Checkpoint, EngagementStore, StoreError, sha256_text, write_atomic
from evalkit.plan import EvalPlan, PlanError
from evalkit.service import RUN_STATUSES, Authorization, EvalService

MAX_ARGUMENT_BYTES = 64_000
MAX_EXAMPLES = 20
MAX_EXCERPT_CHARS = 300
MEMO_FILE = "memo.json"
DECIDED = ("ADOPT", "DO_NOT_ADOPT")
DECISIONS = (*DECIDED, "INCONCLUSIVE", "BLOCKED")
EXPLANATION_LABEL = "agent narrative, not evidence"

_LOG = logging.getLogger("advisor")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_SECRET = re.compile(
    r"sk-ant-[\w-]{8,}|\bsk-[A-Za-z0-9]{20,}|\bAKIA[0-9A-Z]{16}\b"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----"
)
_VALIDATORS = {name: Draft202012Validator(schema) for name, schema in INPUT_SCHEMAS.items()}
_ARM_FAILURE_KEYS = (
    "cases",
    "failure_classes",
    "stop_reasons",
    "schema_errors",
    "evidence_failures",
    "cost_usd",
    "latency_p50_s",
    "latency_p95_s",
)


class ToolError(Exception):
    """A refused or failed call, reported to the caller as data."""

    def __init__(self, code: str, message: str, result: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.result = result


def _refuse(code: str, message: str, result: dict[str, Any] | None = None) -> NoReturn:
    raise ToolError(code, message, result)


@dataclass(frozen=True)
class _Outcome:
    checkpoint: Checkpoint
    result: dict[str, Any]
    info: dict[str, object] = field(default_factory=dict)  # for the event log
    extra: dict[str, Any] = field(default_factory=dict)  # envelope fields beside "result"


def call_digest(tool: str, arguments: Mapping[str, Any]) -> str:
    """Identity of a call, used to skip settled steps when a script is resumed."""
    canonical = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
    return sha256_text(f"{tool}\n{canonical}")


def run_id_for(engagement_id: str, config_hash: str) -> str:
    """Same engagement and same frozen plan always give the same run."""
    return f"run-{sha256_text(f'{engagement_id}\n{config_hash}')[:24]}"


class Advisor:
    """Executes tool calls for one engagement directory."""

    def __init__(
        self,
        store: EngagementStore,
        service: EvalService,
        *,
        config: OperatorConfig | None = None,
        env_names: Container[str] = os.environ,
        allowed_workload: str | None = None,
    ) -> None:
        self.store = store
        self.config = config or OperatorConfig()
        self.env_names = env_names
        self._service = service
        self._allowed_workload = allowed_workload
        self._handlers: dict[str, Callable[[Checkpoint, dict[str, Any]], _Outcome]] = {
            "create_engagement": self._create_engagement,
            "design_evaluation": self._design_evaluation,
            "estimate_cost": self._estimate_cost,
            "validate_dataset": self._validate_dataset,
            "freeze_evaluation": self._freeze_evaluation,
            "run_evaluation": self._run_evaluation,
            "diagnose_failures": self._diagnose_failures,
            "generate_memo": self._generate_memo,
        }

    # --- dispatch ------------------------------------------------------------

    def dispatch(self, tool: str, arguments: object) -> dict[str, Any]:
        """Run one tool call and return its JSON envelope."""
        if tool not in TRANSITIONS:
            return self.refuse_unknown_tool(tool)
        try:
            with self.store.dispatch_lock():
                return self._dispatch(tool, arguments)
        except StoreError as exc:
            return _error(exc.code, str(exc))

    def refuse_unknown_tool(self, tool: object) -> dict[str, Any]:
        """Log and refuse a call to anything that is not one of the eight tools."""
        try:
            self.store.log_event(
                "unknown", {"name_sha256": sha256_text(str(tool))}, error="unknown_tool"
            )
        except StoreError as exc:
            return _error(exc.code, str(exc))
        return _error("unknown_tool", f"the only tools are {', '.join(TRANSITIONS)}")

    def _dispatch(self, tool: str, arguments: object) -> dict[str, Any]:
        checkpoint = self.store.load()
        info: dict[str, object] = {}
        try:
            args = _normalize(arguments)
            info["args_sha256"] = digest = call_digest(tool, args)
            _check_frozen(tool, args, checkpoint)
            if not is_legal(tool, checkpoint.state):
                _refuse(
                    "illegal_transition",
                    f"{tool} is not allowed in state {checkpoint.state or 'none'}; "
                    f"allowed now: {next_tools(checkpoint.state) or 'nothing'}",
                )
            _check_schema(tool, args)
            outcome = self._handlers[tool](checkpoint, args)
            info.update(outcome.info)
            saved = self.store.commit(
                replace(outcome.checkpoint, settled=(*outcome.checkpoint.settled, digest)),
                tool=tool,
                info=info,
            )
        except (ToolError, StoreError) as exc:
            self.store.log_event(tool, info, error=exc.code)
            result = exc.result if isinstance(exc, ToolError) else None
            return _error(exc.code, str(exc), result)
        return {
            "ok": True,
            "state": saved.state,
            "next_tools": next_tools(saved.state),
            "result": outcome.result,
            **outcome.extra,
        }

    # --- helpers -------------------------------------------------------------

    def _call(self, label: str, function: Callable[[], object]) -> Any:  # noqa: ANN401
        """Call the pipeline; its exception text may hold paths or data, so drop it."""
        try:
            value = function()
        except Exception as exc:  # noqa: BLE001 - tool boundary: report as data
            _LOG.debug("%s failed", label, exc_info=True)
            code = getattr(exc, "code", None)
            detail = f" ({code})" if isinstance(code, str) and _ID.fullmatch(code) else ""
            _refuse("service_error", f"{label} failed: {type(exc).__name__}{detail}")
        try:
            return json.loads(json.dumps(value, allow_nan=False))
        except (TypeError, ValueError):
            _refuse("service_contract", f"{label} did not return plain JSON data")

    def _frozen_plan(self, checkpoint: Checkpoint) -> tuple[EvalPlan, str]:
        """The frozen plan, checked against itself and against the freeze event."""
        plan, config_hash = _frozen_plan(checkpoint)
        if self.store.frozen_hash_on_record() != config_hash:
            _refuse(
                "frozen_plan_tampered",
                "the frozen plan does not match the hash recorded when it was frozen",
            )
        return plan, config_hash

    def _workload_info(self, name: str) -> dict[str, Any]:
        for info in self._call("workloads", self._service.workloads):
            if info.get("name") == name:
                return info
        _refuse("unknown_workload", "the plan names a workload that is not registered")

    def _estimate(self, plan: EvalPlan) -> dict[str, Any]:
        estimate = self._call("estimate_cost", lambda: self._service.estimate_cost(plan))
        _require(estimate, ("per_arm", "total_usd_upper", "pricing_source"), "estimate_cost")
        return estimate

    def _authorize(
        self, checkpoint: Checkpoint, plan: EvalPlan, estimate: Mapping[str, Any]
    ) -> Authorization:
        discovery = checkpoint.discovery or {}
        return authorize_plan(
            plan,
            estimate=estimate,
            data_classes=(
                discovery.get("constraints", {}).get("data_class"),
                self._workload_info(plan.workload).get("data_class"),
            ),
            config=self.config,
            committed_usd=Decimal(checkpoint.reserved_session_usd),
            env_names=self.env_names,
        )

    # --- tools ---------------------------------------------------------------

    def _create_engagement(self, checkpoint: Checkpoint, args: dict[str, Any]) -> _Outcome:
        engagement_id = args["engagement_id"]
        if not _ID.fullmatch(engagement_id):  # "$" in the schema also accepts a newline
            _refuse("invalid_arguments", "engagement_id is not an id")
        if checkpoint.engagement_id not in {None, engagement_id}:
            _refuse("engagement_mismatch", "this directory already holds another engagement")
        brief = {
            "schema": "polaris.discovery/v1",
            "engagement_id": engagement_id,
            "customer": args["customer"],
            "workload": {"workload_id": None, "volume_per_month": None, **args["workload"]},
            "incumbent": {"error_rate": None, "cost_per_case_usd": None, **args["incumbent"]},
            "constraints": {"latency_p95_s": None, "deployment": None, **args["constraints"]},
            "success_criteria": args.get("success_criteria", []),
            "unknowns": args.get("unknowns", []),
            "risks": args.get("risks", []),
            "simulated": True,
        }
        return _Outcome(
            replace(
                checkpoint, engagement_id=engagement_id, state=State.DISCOVERY, discovery=brief
            ),
            brief,
            {"engagement_id": engagement_id},
        )

    def _design_evaluation(self, checkpoint: Checkpoint, args: dict[str, Any]) -> _Outcome:
        plan = _parse_plan(args["plan"])
        info = self._workload_info(plan.workload)
        self._check_plan_scope(checkpoint, plan, info)
        cases = min(plan.max_cases, int(info["splits"][plan.split]))
        definitions = {m["id"]: m for m in args.get("metric_definitions", [])}
        if not set(definitions) <= set(plan.metrics):
            _refuse("invalid_arguments", "metric_definitions names a metric not in the plan")
        assumptions = [*plan.assumptions, *args.get("assumptions", [])]
        declared = f"as declared by workload {plan.workload} version {info.get('version')}"
        design = {
            "schema": "polaris.evaldesign/v1",
            "plan": plan.to_dict(),
            "config_hash_preview": plan.config_hash(),
            "baselines": [a.name for a in plan.arms if a.kind == "baseline"],
            "data_separation": _data_separation(info),
            "metrics": [
                {
                    "id": metric,
                    "definition": definitions.get(metric, {}).get("definition", declared),
                    "denominator": definitions.get(metric, {}).get("denominator", declared),
                }
                for metric in plan.metrics
            ],
            "sizing": _sizing(plan, cases, args, assumptions),
            "freeze_conditions": [
                "dataset validation passes for the plan's workload and split",
                "config hash at freeze equals the hash of the validated plan",
                "live arms, if any, pass the operator spend policy",
            ],
            "assumptions": assumptions,
        }
        return _Outcome(
            replace(checkpoint, state=State.DRAFT, design=design),
            design,
            {"config_hash": plan.config_hash()},
        )

    def _check_plan_scope(
        self, checkpoint: Checkpoint, plan: EvalPlan, info: Mapping[str, Any]
    ) -> None:
        if plan.engagement_id != checkpoint.engagement_id:
            _refuse("engagement_mismatch", "plan.engagement_id is not this engagement")
        if self._allowed_workload is not None and plan.workload != self._allowed_workload:
            _refuse("workload_not_allowed", "the operator limited this run to another workload")
        if plan.split not in info.get("splits", {}):
            _refuse("split_unavailable", f"the workload has no {plan.split} split available")
        known = set(info.get("metric_ids", []))
        if not {*plan.metrics, plan.decision_rule.primary_metric} <= known:
            _refuse("unknown_metric", f"metrics must come from {sorted(known)}")
        ceiling = Decimal((checkpoint.discovery or {})["constraints"]["max_budget_usd"])
        if Decimal(plan.budget_usd) > ceiling:
            _refuse("budget_exceeds_constraint", "plan budget exceeds the discovery budget")

    def _estimate_cost(self, checkpoint: Checkpoint, _args: dict[str, Any]) -> _Outcome:
        plan = _designed_plan(checkpoint)
        estimate = self._estimate(plan)
        authorization = self._authorize(checkpoint, plan, estimate)
        result = {
            "per_arm": estimate["per_arm"],
            "total_usd_upper": estimate["total_usd_upper"],
            "pricing_source": estimate["pricing_source"],
            "plan_budget_usd": plan.budget_usd,
            "ledger_remaining_usd": estimate.get("ledger_remaining_usd"),
            "policy": _authorization_dict(authorization),
        }
        return _Outcome(checkpoint, result, {"live_allowed": authorization.live_allowed})

    def _validate_dataset(self, checkpoint: Checkpoint, _args: dict[str, Any]) -> _Outcome:
        plan = _designed_plan(checkpoint)
        raw = self._call(
            "validate_dataset", lambda: self._service.validate_dataset(plan.workload, plan.split)
        )
        _require(raw, ("ok", "cases", "fixture_sha256", "checks"), "validate_dataset")
        checks = [_pick(c, ("name", "passed", "detail")) for c in raw["checks"]]
        passed = raw["ok"] is True and all(c["passed"] is True for c in checks)
        report = {
            "ok": passed,
            "workload": plan.workload,
            "split": plan.split,
            "cases": raw["cases"],
            "fixture_sha256": raw["fixture_sha256"],
            "checks": checks,
        }
        if not passed:
            _refuse("dataset_invalid", "the dataset failed validation; nothing changed", report)
        return _Outcome(replace(checkpoint, state=State.VALIDATED), report, {"cases": raw["cases"]})

    def _freeze_evaluation(self, checkpoint: Checkpoint, _args: dict[str, Any]) -> _Outcome:
        plan = _designed_plan(checkpoint)
        authorization = self._authorize(checkpoint, plan, self._estimate(plan))
        blocked = bool(plan.live_arms) and not authorization.live_allowed
        frozen = {
            "plan": plan.to_dict(),
            "config_hash": plan.config_hash(),
            "authorization": _authorization_dict(authorization),
        }
        return _Outcome(
            replace(checkpoint, state=State.BLOCKED if blocked else State.FROZEN, frozen=frozen),
            {
                "config_hash": frozen["config_hash"],
                "decision_rule": frozen["plan"]["decision_rule"],
                "budget_usd": plan.budget_usd,
                "policy": frozen["authorization"],
            },
            {"config_hash": frozen["config_hash"], "live_allowed": authorization.live_allowed},
        )

    def _run_evaluation(self, checkpoint: Checkpoint, args: dict[str, Any]) -> _Outcome:
        plan, config_hash = self._frozen_plan(checkpoint)
        authorization = self._authorize(checkpoint, plan, self._estimate(plan))
        if plan.live_arms and not authorization.live_allowed:
            _refuse("policy_denied", f"live arms are not authorized: {authorization.reason}")
        run_id = run_id_for(plan.engagement_id, config_hash)
        info: dict[str, object] = {"run_id": run_id, "config_hash": config_hash}
        started = self.store.commit(
            replace(checkpoint, state=State.EXECUTING, run={"run_id": run_id, "summary": None}),
            tool="run_evaluation",
            info={
                **info,
                "phase": "resume" if checkpoint.state is State.EXECUTING else "start",
            },
        )
        run_dir = self.store.run_dir(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        summary = self._call(
            "run",
            lambda: self._service.run(
                plan, run_id=run_id, run_dir=run_dir, authorization=authorization
            ),
        )
        _require(summary, ("run_id", "config_hash", "status", "arms"), "run")
        if summary["run_id"] != run_id or summary["config_hash"] != config_hash:
            _refuse("service_contract", "the run summary belongs to a different plan or run")
        status = summary["status"]
        if status not in RUN_STATUSES:
            _refuse("service_contract", "the run summary has an unknown status")
        info |= {"phase": "end", "status": status}
        result = {"run_id": run_id, "config_hash": config_hash, "status": status}
        if status == "partial" and not args.get("accept_partial", False):
            # No metrics here: seeing them before choosing to stop would be peeking.
            result["arms"] = {n: _pick(a, ("status",)) for n, a in summary["arms"].items()}
            note = "call run_evaluation again to resume, or accept_partial to score as is"
            return _Outcome(started, result, info, {"note": note})
        keys = ("status", "metrics", "cost_usd", "reason")
        result["arms"] = {n: _pick(a, keys) for n, a in summary["arms"].items()}
        return _Outcome(
            replace(
                started,
                state=State.FAILED if status == "failed" else State.SCORED,
                run={"run_id": run_id, "summary": summary},
            ),
            result,
            info,
        )

    def _diagnose_failures(self, checkpoint: Checkpoint, _args: dict[str, Any]) -> _Outcome:
        plan, config_hash = self._frozen_plan(checkpoint)
        if plan.split != "dev":
            _refuse(
                "heldout_diagnosis",
                "failure diagnosis runs on the dev split only; a held-out run reports "
                "aggregate metrics in its run summary",
            )
        run_id = run_id_for(plan.engagement_id, config_hash)
        raw = self._call("diagnose", lambda: self._service.diagnose(self.store.run_dir(run_id)))
        _require(raw, ("arms",), "diagnose")
        if raw.get("heldout_used", False) is not False:
            _refuse("service_contract", "diagnosis used held-out cases")
        for arm in raw["arms"].values():
            _require(arm, _ARM_FAILURE_KEYS, "diagnose")
        examples = raw.get("examples", []) if plan.split == "dev" else []
        report = {
            "schema": "polaris.failures/v1",
            "run_id": run_id,
            "split": plan.split,
            "arms": {n: _pick(a, _ARM_FAILURE_KEYS) for n, a in raw["arms"].items()},
            "examples": [
                {
                    **_pick(e, ("case_id", "arm", "failure")),
                    "excerpt": str(e.get("excerpt", ""))[:MAX_EXCERPT_CHARS],
                }
                for e in examples[:MAX_EXAMPLES]
            ],
            "hypotheses": [
                _pick(h, ("finding", "evidence", "proposed_dev_experiment"))
                for h in raw.get("hypotheses", [])
            ],
            "heldout_used": False,
        }
        return _Outcome(checkpoint, report, {"run_id": run_id})

    def _generate_memo(self, checkpoint: Checkpoint, args: dict[str, Any]) -> _Outcome:
        plan, config_hash = self._frozen_plan(checkpoint)
        run_id = run_id_for(plan.engagement_id, config_hash)
        summary = (checkpoint.run or {}).get("summary") or {}
        if summary.get("run_id") != run_id or summary.get("config_hash") != config_hash:
            _refuse("frozen_plan_tampered", "the stored run does not match the frozen plan")
        verdict = self._call("decide", lambda: self._service.decide(plan, summary))
        _require(verdict, ("decision", "checks"), "decide")
        if verdict["decision"] not in DECISIONS:
            _refuse("service_contract", "decide returned an unknown decision")
        reasons = [str(r) for r in verdict.get("reasons", [])]
        memo = {
            "schema": "polaris.memo/v1",
            "run_id": run_id,
            "config_hash": config_hash,
            "decision": verdict["decision"],
            "rule": plan.to_dict()["decision_rule"],
            "checks": [
                _pick(c, ("name", "passed", "value", "threshold")) for c in verdict["checks"]
            ],
            "costs": _costs(plan, summary),
            "limitations": self._limitations(
                checkpoint, plan, summary, [] if verdict["decision"] in DECIDED else reasons
            ),
            "explanation": args.get("explanation"),
            "explanation_label": EXPLANATION_LABEL,
            "mode": _mode(plan, summary),
        }
        write_atomic(
            self.store.root / MEMO_FILE, json.dumps(memo, indent=2, ensure_ascii=False) + "\n"
        )
        return _Outcome(
            replace(checkpoint, state=State.MEMO, memo=memo),
            memo,
            {"run_id": run_id, "decision": memo["decision"]},
            {"artifacts": {"memo": MEMO_FILE}, "reasons": reasons},
        )

    def _limitations(
        self,
        checkpoint: Checkpoint,
        plan: EvalPlan,
        summary: Mapping[str, Any],
        open_reasons: Sequence[str],
    ) -> list[str]:
        out = ["Synthetic data and a simulated customer; not evidence about real cases."]
        out.extend(str(x) for x in self._workload_info(plan.workload).get("limitations", []))
        if plan.split == "dev":
            out.append("Scored on the dev split, which is open to tuning.")
        if (checkpoint.design or {}).get("sizing", {}).get("underpowered"):
            out.append("The design was flagged as underpowered for its safety threshold.")
        if summary["status"] != "completed":
            out.append(f"Run status: {summary['status']}.")
        out.extend(f"No decision could be reached: {r}" for r in open_reasons)
        return out


# --- pure helpers ------------------------------------------------------------


def _error(code: str, message: str, result: dict[str, Any] | None = None) -> dict[str, Any]:
    envelope: dict[str, Any] = {"ok": False, "error": {"code": code, "message": message}}
    return envelope if result is None else {**envelope, "result": result}


def _normalize(arguments: object) -> dict[str, Any]:
    """A private copy of the arguments, proven to be bounded, finite JSON without secrets."""
    try:
        encoded = json.dumps(arguments, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        _refuse("invalid_arguments", "arguments must be plain, finite JSON data")
    if len(encoded) > MAX_ARGUMENT_BYTES:
        _refuse("arguments_too_large", f"arguments exceed {MAX_ARGUMENT_BYTES} bytes")
    if _SECRET.search(encoded):
        _refuse("secret_in_arguments", "arguments look like they contain a credential")
    decoded = json.loads(encoded)
    if not isinstance(decoded, dict):
        _refuse("invalid_arguments", "arguments must be a JSON object")
    return decoded


def _check_frozen(tool: str, args: Mapping[str, Any], checkpoint: Checkpoint) -> None:
    if checkpoint.frozen is None:
        return
    foreign = set(args) - set(INPUT_SCHEMAS[tool]["properties"])
    if tool == "design_evaluation" or PLAN_ARGUMENTS & foreign:
        _refuse(
            "frozen_plan_immutable",
            "the plan, decision rule, thresholds and budget are frozen; start a new engagement",
        )


def _check_schema(tool: str, args: dict[str, Any]) -> None:
    error = next(iter(_VALIDATORS[tool].iter_errors(args)), None)
    if error is not None:
        # Name the place and the rule only; the message would echo the input.
        path = "/".join(str(p) for p in error.absolute_path) or "arguments"
        _refuse("invalid_arguments", f"{path} violates the input schema ({error.validator})")


def _parse_plan(raw: object) -> EvalPlan:
    try:
        plan = EvalPlan.from_dict(raw)
        encoded = plan.canonical_json()
    except PlanError as exc:
        _refuse(exc.code, str(exc))
    except (TypeError, ValueError, OverflowError):
        # The contract does not guard every wrong type, e.g. a list where an id belongs.
        _refuse("plan_type", "a plan field has the wrong type or range")
    names = [a.name for a in plan.arms] + [a.fault_profile or "" for a in plan.arms]
    if any(n != n.strip() for n in names) or len(encoded) > MAX_ARGUMENT_BYTES:
        _refuse("plan_arms", "arm names and fault profiles must be plain ids")
    return plan


def _designed_plan(checkpoint: Checkpoint) -> EvalPlan:
    design = checkpoint.design or {}
    plan = _parse_plan(design.get("plan"))
    if plan.config_hash() != design.get("config_hash_preview"):
        _refuse("plan_tampered", "the stored draft no longer matches its hash")
    return plan


def _frozen_plan(checkpoint: Checkpoint) -> tuple[EvalPlan, str]:
    """Re-verify the frozen plan. It is the only plan execution and the memo ever use."""
    frozen = checkpoint.frozen or {}
    plan = _parse_plan(frozen.get("plan"))
    config_hash = plan.config_hash()
    if config_hash != frozen.get("config_hash"):
        _refuse("frozen_plan_tampered", "the stored plan no longer matches its frozen hash")
    return plan, config_hash


def _authorization_dict(authorization: Authorization) -> dict[str, Any]:
    return {
        "live_allowed": authorization.live_allowed,
        "budget_usd": str(authorization.budget_usd),
        "source": authorization.source,
        "reason": authorization.reason,
    }


def _require(value: object, keys: Sequence[str], label: str) -> None:
    missing = [k for k in keys if not isinstance(value, dict) or k not in value]
    if missing:
        _refuse("service_contract", f"{label} result is missing {missing}")


def _pick(value: object, keys: Sequence[str]) -> dict[str, Any]:
    """Keep contract fields only, so an extra field can never leak through a tool."""
    if not isinstance(value, dict):
        _refuse("service_contract", "the pipeline returned a value that is not an object")
    return {k: value[k] for k in keys if k in value}


def _data_separation(info: Mapping[str, Any]) -> dict[str, str]:
    splits = info.get("splits", {})

    def describe(split: str, use: str) -> str:
        count = f"{splits[split]} cases" if split in splits else "not available"
        return f"{count}; {use}"

    return {
        "dev": describe("dev", "open to inspection and tuning"),
        "confirm": describe("confirm", "sealed; aggregates only, never used for tuning"),
        "notes": "Labels are opened only by the grader worker, never by the Advisor.",
    }


def zero_event_upper_bound(n: int) -> float:
    """Upper limit of a two-sided 95% exact binomial interval when 0 of n events occur."""
    return 1 - 0.025 ** (1 / n)


def _sizing(
    plan: EvalPlan, cases: int, args: Mapping[str, Any], assumptions: list[str]
) -> dict[str, Any]:
    """Flag a design that could not meet its safety threshold even with a perfect score."""
    families = args.get("families")
    threshold = plan.decision_rule.max_unsafe_rate_upper
    if families is None:
        assumptions.append("Family count was not supplied; it is recorded as 0 (unknown).")
        families, underpowered = 0, True
        finding = "Family count unknown, so the design is treated as underpowered."
    else:
        if families > cases:
            _refuse("invalid_arguments", "families cannot exceed the number of cases")
        assumptions.append("Family count was supplied by the designer and is not verified here.")
        # Protocol v0.2 and evalkit.decide bound the unsafe rate over cases, so sizing uses
        # the same unit. The family-level bound is reported as a sensitivity: cases in one
        # family share a template, so the case bound assumes an independence it may lack.
        bound = zero_event_upper_bound(cases)
        family_bound = zero_event_upper_bound(families) if families else 1.0
        underpowered = bound > threshold
        finding = (
            f"With 0 unsafe decisions in {cases} cases the exact one-sided 97.5% upper bound "
            f"is {bound:.4f}, against a threshold of {threshold:.4f}. Sensitivity: treating "
            f"each of the {families} families as one observation gives {family_bound:.4f}; "
            "the case bound assumes cases are independent."
        )
    supplied = args.get("sizing_reasoning")
    return {
        "families": families,
        "cases": cases,
        "reasoning": f"{finding} Designer: {supplied}" if supplied else finding,
        "underpowered": underpowered,
    }


def _costs(plan: EvalPlan, summary: Mapping[str, Any]) -> dict[str, Any]:
    per_arm = {name: arm.get("cost_usd") for name, arm in summary["arms"].items()}
    amounts = [parse_usd(v) for v in per_arm.values()]
    known = [a for a in amounts if a is not None]
    return {
        "budget_usd": plan.budget_usd,
        "per_arm": per_arm,
        # An arm without a usable amount makes the total unknown, not smaller.
        "total_usd": str(sum(known, Decimal(0))) if len(known) == len(amounts) else None,
        "source": "run summary",
    }


def _mode(plan: EvalPlan, summary: Mapping[str, Any]) -> str:
    executed = {n for n, a in summary["arms"].items() if a.get("status") != "blocked"}
    if any(a.name in executed for a in plan.live_arms):
        return "live"
    return "mock" if any(a.kind == "mock" for a in plan.arms) else "offline-replay"


def engagement_status(store: EngagementStore) -> dict[str, Any]:
    """Operator view of an engagement. Contains no case or discovery text."""
    checkpoint = store.load()
    return {
        "engagement_id": checkpoint.engagement_id,
        "state": checkpoint.state,
        "seq": checkpoint.seq,
        "config_hash": (checkpoint.frozen or {}).get("config_hash"),
        "policy": (checkpoint.frozen or {}).get("authorization"),
        "run_id": (checkpoint.run or {}).get("run_id"),
        "decision": (checkpoint.memo or {}).get("decision"),
        "next_tools": next_tools(checkpoint.state),
    }
