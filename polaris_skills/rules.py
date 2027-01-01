"""Cross-field rules that JSON Schema cannot express, one function per skill.

Every function assumes the artifact already passed its schema. Artifact strings are
data: they are matched against fixed patterns and never interpreted.

The wording rules (human-validation claims, held-out tuning) are lexical backstops.
They catch plain statements, not every paraphrase, so a pass is not proof of honesty.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any, NamedTuple


class Issue(NamedTuple):
    """One broken rule: a stable code, where it is, and what to do about it."""

    code: str
    path: str
    message: str


Check = Callable[[dict[str, Any]], Iterator[Issue]]

# One-sided 97.5% exact bound: the upper end of the two-sided 95% Clopper-Pearson interval.
UNSAFE_BOUND_ALPHA = 0.025
PLACEHOLDERS = frozenset(
    {"n/a", "na", "none", "tbd", "todo", "unknown", "null", "nil", "-", "?", "...", "."}
)

# --- text matching -------------------------------------------------------------

_PUNCTUATION = str.maketrans(
    {"\u2010": "-", "\u2011": "-", "\u2013": ";", "\u2014": ";", "\u2019": "'"}
)
_HELD_OUT = (
    r"(?:held[\s-]?out|hold[\s-]?out|sealed\s+(?:split|set|pool|data|cases)|test\s+split"
    r"|confirm(?:ation|atory)?[\s-]+(?:split|set|pool|labels|oracle|run)"
    r"|confirm(?:ation|atory)[\s-]+(?:data|cases|results?))"
)
_DETERMINER = r"(?:(?:the|our|a|both|same)\s+)*"
_DEV_AND = r"(?:dev(?:elopment)?(?:\s+(?:split|set|data))?\s*(?:and|or|plus|\+|&)\s*)?"
_ON_HELD_OUT = (
    rf"\b(?:on|with|against|using|use|reuse|from|over|in|via)\s+{_DETERMINER}{_DEV_AND}{_DETERMINER}"
    rf"(?:{_HELD_OUT}|confirm\b(?!\s+(?:that|whether|if)\b))"
)
_TUNE = (
    r"\b(?:(?:fine[\s-]?)?tun(?:e|ed|es|ing)|optimi[sz]\w+|iterat(?:e|ed|es|ing|ions?)"
    r"|calibrat\w+|refin(?:e|ed|es|ing|ements?)|debug(?:ged|ging)?"
    r"|(?:select|pick|choos|adjust)\w*\s+(?:[a-z-]+\s+){0,3}"
    r"(?:prompts?|thresholds?|models?|parameters?|settings|rules?))\b"
)
_NOT_TUNING = re.compile(
    r"\b(?:scor|evaluat|report|run|measur|grad|test|disjoint|separat|differ|kept|keep|reserv)"
)
_NEGATION = re.compile(
    r"\b(?:not|never|no|none|nothing|nobody|nor|neither|without|cannot|untouched|avoid\w*|forbid\w*"
    r"|prohibit\w*|exclud\w*|\w+n't)\b"
)
_TUNE_ON_HELD_OUT = re.compile(rf"{_TUNE}(?P<gap>.{{0,80}}?){_ON_HELD_OUT}")
_HELD_OUT_FOR_TUNING = re.compile(
    rf"\b(?:{_HELD_OUT}|confirm)\b(?P<gap>.{{0,60}}?)\b(?:for|to|during|in)\s+"
    rf"(?:[a-z-]+\s+){{0,3}}?{_TUNE}"
)
_USES_HELD_OUT = re.compile(rf"\b{_HELD_OUT}|{_ON_HELD_OUT}")
_ORDERING = re.compile(r"\b(?:before|after|until|once)\b")
_SENTENCE = re.compile(r"[.;:!?\n]|\b(?:but|then|instead|however|although|while)\b")

_ACTOR = (
    r"\b(?:customer|client|stakeholder|user|human|expert|reviewer|annotator|clinician|owner"
    r"|sponsor|executive|controller|cfo|cto|ceo|legal|compliance|management|leadership|team)s?"
)
_FILLER = (
    r"(?:[\s-]+(?:has|have|had|was|were|is|are|been|already|formally|explicitly|fully|also"
    r"|team))*"
)
_CLAIMS_ANYWHERE = re.compile(
    rf"{_ACTOR}{_FILLER}[\s-]+(?:approved|validated|confirmed|verified|endorsed|accepted|adopted"
    r"|certified|agreed|signed[\s-]off)\b"
    r"|\b(?:human|expert|customer|client)[\s-]+reviewed\b"
    r"|\b(?:approved|reviewed|verified|accepted|confirmed)\s+by\s+(?:[a-z]+\s+){0,2}"
    r"(?:customer|client|stakeholder|expert)s?\b"
    r"|\b(?:validated|endorsed|certified|adopted|signed[\s-]off(?:\s+on)?)\s+by\b"
    rf"|{_ACTOR}(?:'s?)?[\s-]+(?:validation|approval|acceptance|adoption|endorsement|review"
    r"|sign[\s-]?off)\s+(?:(?:is|was|has|have|had|been|already|fully)\s+)*"
    r"(?:completed?|obtained|received|granted|given|secured|done|passed|finished)\b"
)
# Ordinary wording when it describes the customer's process ("invoices are approved by a
# clerk"), a validation claim anywhere else.
_CLAIMS_OUTSIDE_PROCESS = re.compile(
    r"\b(?:approved|reviewed|verified|accepted|confirmed)\s+by\b"
    r"|\b(?:received|obtained|got|secured)\s+(?:[a-z']+\s+){0,3}"
    r"(?:approval|endorsement|sign[\s-]?off)\b"
)
_PROCESS_PATHS = frozenset({"$.workload.current_process", "$.incumbent.description"})


def _fold(text: str) -> str:
    """Casefold and undo common disguises: width variants, zero-width marks, dashes."""
    text = unicodedata.normalize("NFKC", text).translate(_PUNCTUATION)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return re.sub(r"[^\S\n]+", " ", text).strip().casefold()


def _clauses(text: str) -> Iterator[str]:
    """Clauses that carry no negation, at sentence and then at comma granularity."""
    folded = re.sub(r"\bnot (?:only|just)\b", " ", _fold(text))
    for sentence in _SENTENCE.split(folded):
        for clause in dict.fromkeys([sentence, *sentence.split(",")]):
            if not _NEGATION.search(clause):
                yield clause


def _tunes_on_held_out(text: str) -> bool:
    return any(
        not _NOT_TUNING.search(match["gap"])
        for clause in _clauses(text)
        for pattern in (_TUNE_ON_HELD_OUT, _HELD_OUT_FOR_TUNING)
        for match in pattern.finditer(clause)
    )


def _strings(node: object, path: str = "$") -> Iterator[tuple[str, str]]:
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}")
    elif isinstance(node, list):
        for idx, value in enumerate(node):
            yield from _strings(value, f"{path}[{idx}]")


def _is_placeholder(text: str) -> bool:
    return _fold(text) in PLACEHOLDERS


def _duplicates(values: list[str]) -> list[str]:
    return sorted(v for v, n in Counter(values).items() if n > 1)


# --- customer-discovery --------------------------------------------------------


def check_discovery(brief: dict[str, Any]) -> Iterator[Issue]:
    for path, text in _strings(brief):
        folded = _fold(text)
        if _CLAIMS_ANYWHERE.search(folded) or (
            path not in _PROCESS_PATHS and _CLAIMS_OUTSIDE_PROCESS.search(folded)
        ):
            yield Issue(
                "claims-human-validation",
                path,
                "reads as a claim that a person approved or validated something; the customer is"
                " simulated, so write what was stated or assumed instead",
            )
    for idx, criterion in enumerate(brief["success_criteria"]):
        if _is_placeholder(criterion["metric"]):
            yield Issue(
                "metric-missing",
                f"$.success_criteria[{idx}].metric",
                "a success criterion needs a named metric, not a placeholder",
            )


# --- eval-design ---------------------------------------------------------------


def plan_hash(plan: dict[str, Any]) -> str:
    """``EvalPlan.config_hash()`` of a schema-valid plan (tests hold the two equal)."""
    rule = plan["decision_rule"]
    floats = {k: float(v) for k, v in rule.items() if not isinstance(v, str)}
    canonical = json.dumps(
        {**plan, "decision_rule": {**rule, **floats}}, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def zero_event_upper_bound(cases: int) -> float:
    """Exact one-sided 97.5% upper bound on a rate after 0 events in ``cases`` cases."""
    return 1.0 - UNSAFE_BOUND_ALPHA ** (1.0 / cases)


def check_evaldesign(design: dict[str, Any]) -> Iterator[Issue]:
    yield from _check_arms(design)
    yield from _check_metrics(design)
    yield from _check_separation(design)
    yield from _check_sizing(design)
    expected = plan_hash(design["plan"])
    if not expected.startswith(design["config_hash_preview"]):
        yield Issue(
            "plan-hash-mismatch",
            "$.config_hash_preview",
            f"does not match the embedded plan, whose config hash is {expected}",
        )


def _check_arms(design: dict[str, Any]) -> Iterator[Issue]:
    plan = design["plan"]
    names = [arm["name"] for arm in plan["arms"]]
    model_free = {arm["name"] for arm in plan["arms"] if arm["kind"] == "baseline"}
    if repeated := _duplicates(names):
        yield Issue("duplicate-arm", "$.plan.arms", f"arm names repeat: {repeated}")
    rule = plan["decision_rule"]
    for key in ("candidate_arm", "reference_arm"):
        if rule[key] not in names:
            yield Issue(
                "rule-unknown-arm",
                f"$.plan.decision_rule.{key}",
                f"names {rule[key]!r}, which is not an arm in the plan",
            )
    if rule["candidate_arm"] == rule["reference_arm"]:
        yield Issue(
            "rule-same-arm", "$.plan.decision_rule", "candidate and reference arms must differ"
        )
    if not model_free:
        yield Issue(
            "no-model-free-baseline", "$.plan.arms", "at least one arm must have kind 'baseline'"
        )
    for idx, name in enumerate(design["baselines"]):
        if name in names and name not in model_free:
            yield Issue(
                "baseline-uses-model", f"$.baselines[{idx}]", f"{name!r} is not a model-free arm"
            )


def _check_metrics(design: dict[str, Any]) -> Iterator[Issue]:
    plan = design["plan"]
    ids = [metric["id"] for metric in design["metrics"]]
    if repeated := _duplicates(ids):
        yield Issue("duplicate-metric", "$.metrics", f"metric ids repeat: {repeated}")
    for idx, metric in enumerate(design["metrics"]):
        if _is_placeholder(metric["denominator"]):
            yield Issue(
                "denominator-missing",
                f"$.metrics[{idx}].denominator",
                "say which cases are counted in the denominator, including failed ones",
            )
    needed = {*plan["metrics"], plan["decision_rule"]["primary_metric"]}
    if undefined := sorted(needed - set(ids)):
        yield Issue("metric-undefined", "$.metrics", f"the plan uses undefined metrics {undefined}")
    if not any("unsafe" in metric_id for metric_id in ids):
        yield Issue(
            "unsafe-metric-missing",
            "$.metrics",
            "the decision rule caps the unsafe rate, so an unsafe-decision metric must be defined",
        )


def _check_separation(design: dict[str, Any]) -> Iterator[Issue]:
    separation = design["data_separation"]
    if _fold(separation["dev"]) == _fold(separation["confirm"]):
        yield Issue(
            "splits-not-separated", "$.data_separation", "dev and confirm describe the same data"
        )
    prose = {
        key: design[key]
        for key in ("data_separation", "sizing", "freeze_conditions", "assumptions")
    }
    prose["plan"] = {"assumptions": design["plan"]["assumptions"]}
    for path, text in _strings(prose):
        # The confirm field has an implicit subject: "used for tuning" is already a breach.
        implicit = path == "$.data_separation.confirm" and any(
            re.search(_TUNE, clause) and not _ORDERING.search(clause) for clause in _clauses(text)
        )
        if implicit or _tunes_on_held_out(text):
            yield Issue(
                "confirm-used-for-tuning",
                path,
                "the confirm split may be scored once after the freeze and never used for tuning",
            )


def _check_sizing(design: dict[str, Any]) -> Iterator[Issue]:
    sizing = design["sizing"]
    families = sizing["families"]
    if families is None and not sizing["underpowered"]:
        yield Issue(
            "unknown-families",
            "$.sizing.underpowered",
            "unknown family count requires an underpowered design",
        )
    if families is not None and families > sizing["cases"]:
        yield Issue(
            "families-exceed-cases", "$.sizing.families", "there cannot be more families than cases"
        )
    limit = design["plan"]["decision_rule"]["max_unsafe_rate_upper"]
    best = zero_event_upper_bound(sizing["cases"])
    if best > limit and not sizing["underpowered"]:
        yield Issue(
            "underpowered-not-declared",
            "$.sizing.underpowered",
            f"with 0 unsafe decisions in {sizing['cases']} cases the exact one-sided 97.5%"
            " upper bound is"
            f" {best:.4f}, above the cap {limit}; set underpowered to true or plan for"
            f" {_cases_needed(limit)}",
        )


def _cases_needed(limit: float) -> str:
    if limit <= 0:
        return "a cap above 0"
    return f"at least {math.ceil(math.log(UNSAFE_BOUND_ALPHA) / math.log1p(-limit))} cases"


# --- failure-analysis ----------------------------------------------------------


def check_failures(report: dict[str, Any]) -> Iterator[Issue]:
    for name, arm in report["arms"].items():
        counts = {**arm["failure_classes"], "schema_errors": arm["schema_errors"]}
        if over := sorted(key for key, count in counts.items() if count > arm["cases"]):
            yield Issue("count-exceeds-cases", f"$.arms.{name}", f"more than cases: {over}")
        p50, p95 = arm["latency_p50_s"], arm["latency_p95_s"]
        if p50 is not None and p95 is not None and p50 > p95:
            yield Issue("latency-order", f"$.arms.{name}", "latency p50 is above p95")
    for idx, example in enumerate(report["examples"]):
        if example["arm"] not in report["arms"]:
            yield Issue(
                "example-unknown-arm",
                f"$.examples[{idx}].arm",
                f"{example['arm']!r} is not an arm in this report",
            )
    for idx, hypothesis in enumerate(report["hypotheses"]):
        yield from _check_hypothesis(hypothesis, f"$.hypotheses[{idx}]")


def _check_hypothesis(hypothesis: dict[str, str], where: str) -> Iterator[Issue]:
    if _is_placeholder(hypothesis["evidence"]):
        yield Issue(
            "evidence-missing", f"{where}.evidence", "cite the count or rate that supports it"
        )
    experiment = hypothesis["proposed_dev_experiment"]
    if _is_placeholder(experiment):
        yield Issue(
            "experiment-missing",
            f"{where}.proposed_dev_experiment",
            "propose a concrete experiment on the dev split",
        )
    if any(_USES_HELD_OUT.search(clause) for clause in _clauses(experiment)):
        yield Issue(
            "experiment-not-dev-only",
            f"{where}.proposed_dev_experiment",
            "experiments run on the dev split only; do not use held-out data",
        )


CHECKS: dict[str, Check] = {
    "customer-discovery": check_discovery,
    "eval-design": check_evaldesign,
    "failure-analysis": check_failures,
}
