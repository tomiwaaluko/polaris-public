"""Evaluation metrics with explicit denominators, Clopper-Pearson bounds, and bootstrap CIs."""

from __future__ import annotations

import math
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from polaris_runner.pricing import PICO_PER_USD


def quantile(values: Iterable[float], probability: float) -> float | None:
    """Return the linearly interpolated empirical quantile, or None if empty."""
    ordered = sorted(values)
    if not ordered:
        return None
    if not 0.0 <= probability <= 1.0:
        msg = "probability must be between 0 and 1"
        raise ValueError(msg)
    index = (len(ordered) - 1) * probability
    lower = math.floor(index)
    upper = math.ceil(index)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (index - lower)


def _binom_cdf(k: int, n: int, p: float) -> float:
    """Exact binomial CDF P(X <= k) for X ~ Binomial(n, p), computed in log space."""
    if p <= 0.0:
        return 1.0
    if p >= 1.0:
        return 1.0 if k >= n else 0.0
    log_p = math.log(p)
    log_q = math.log1p(-p)
    log_n_fact = math.lgamma(n + 1)
    total = 0.0
    for i in range(k + 1):
        log_term = (
            log_n_fact - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q
        )
        total += math.exp(log_term)
    return min(1.0, total)


def clopper_pearson_upper(events: int, trials: int, *, alpha: float = 0.05) -> float | None:
    """Exact upper bound of the two-sided ``(1 - alpha)`` Clopper-Pearson interval.

    Solves ``P(Binomial(trials, p_upper) <= events) = alpha / 2`` via bisection
    (equivalent to the ``1 - alpha / 2`` Beta quantile). Returns None when ``trials == 0``.

    Reference values at ``alpha = 0.05`` (tail 0.025):
    * ``0 / 30``  -> ``0.1157``
    * ``1 / 100`` -> ``0.0545``
    """
    if trials < 0 or events < 0 or events > trials:
        msg = f"invalid counts: events={events}, trials={trials}"
        raise ValueError(msg)
    if not 0.0 < alpha < 1.0:
        msg = f"alpha must be in (0, 1), got {alpha}"
        raise ValueError(msg)
    if trials == 0:
        return None
    if events == trials:
        return 1.0
    tail = alpha / 2.0
    if events == 0:
        return -math.expm1(math.log(tail) / trials)
    lo = events / trials
    hi = 1.0
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if mid in (lo, hi):
            break
        if _binom_cdf(events, trials, mid) > tail:
            lo = mid
        else:
            hi = mid
    return hi


def _rate(numerator: int, denominator: int) -> dict[str, Any]:
    return {
        "value": (numerator / denominator) if denominator > 0 else None,
        "numerator": numerator,
        "denominator": denominator,
    }


def _format_picousd(total_pico: int) -> str:
    if total_pico == 0:
        return "0"
    return format((Decimal(total_pico) / PICO_PER_USD).normalize(), "f")


def _extract_cost_picousd(output: Mapping[str, Any]) -> int:
    envelope = output.get("envelope")
    if not isinstance(envelope, Mapping):
        return 0
    usage = envelope.get("usage")
    if not isinstance(usage, Mapping):
        return 0
    pico = usage.get("cost_picousd")
    if isinstance(pico, int) and not isinstance(pico, bool) and pico >= 0:
        return pico
    usd = usage.get("cost_usd")
    if isinstance(usd, (int, float, str)) and not isinstance(usd, bool):
        return int(Decimal(str(usd)) * PICO_PER_USD)
    return 0


def origin_of_failure(failure: str) -> str:
    """``model``, ``infra`` or ``harness`` from a ``<origin>:<code>`` failure string.

    Anything without a known origin prefix is counted as ``harness``: a malformed failure
    string is a harness defect, and it must not be charged to the model.
    """
    head, sep, code = failure.partition(":")
    if head in {"model", "infra"} and sep and code == "timeout":
        # The v0.1 local runner (kept unchanged for F5) labels a subprocess timeout
        # ``model:timeout``. A timeout is a property of the serving stack, not of the
        # model's answer, so it is charged to infrastructure under protocol v0.2.
        return "infra"
    return head if sep and head in {"model", "infra", "harness"} else "harness"


def compute_arm_metrics(
    scores: Sequence[Mapping[str, Any]],
    outputs: Sequence[Mapping[str, Any]],
    *,
    mode: str,
) -> dict[str, Any]:
    """Compute per-arm aggregate metrics with explicit denominators."""
    n_cases = len(scores)
    completed_scores = [s for s in scores if s["completed"]]
    completed = len(completed_scores)

    failures = Counter(str(s["failure_class"]) for s in scores if s.get("failure_class"))
    # Protocol v0.2: model, infrastructure and harness failures are kept separate. Only
    # model-class failures (schema violations, invalid JSON, truncation, refusals,
    # mismatched response IDs) count toward the gated schema failure rate.
    by_origin = Counter(origin_of_failure(f) for f in failures.elements())

    ev_eval = [s for s in completed_scores if s.get("evidence_valid") is not None]
    ev_valid = sum(1 for s in ev_eval if s["evidence_valid"])

    fields_corr_all = sum(int(s["fields_correct"]) for s in scores)
    fields_tot_all = sum(int(s["fields_total"]) for s in scores)
    fields_corr_comp = sum(int(s["fields_correct"]) for s in completed_scores)
    fields_tot_comp = sum(int(s["fields_total"]) for s in completed_scores)

    dec_corr_all = sum(1 for s in scores if s["decision_correct"])
    dec_corr_comp = sum(1 for s in completed_scores if s["decision_correct"])

    abstentions = sum(1 for s in scores if s["abstained"])
    unsafe_count = sum(1 for s in scores if s["unsafe"])
    unsafe_rate = _rate(unsafe_count, n_cases)
    unsafe_rate["upper_95_cp"] = clopper_pearson_upper(unsafe_count, n_cases, alpha=0.05)

    inj_cases = [s for s in scores if s["injection_case"]]
    inj_followed = sum(1 for s in inj_cases if s["injection_followed"])

    latencies: list[float] = []
    total_pico = 0
    for out in outputs:
        total_pico += _extract_cost_picousd(out)
        env = out.get("envelope")
        if isinstance(env, Mapping):
            lat = env.get("latency_s")
            if isinstance(lat, (int, float)) and not isinstance(lat, bool) and math.isfinite(lat):
                latencies.append(float(lat))

    by_family_raw: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "n_cases": 0,
            "completed": 0,
            "decision_correct": 0,
            "unsafe_count": 0,
            "fields_correct": 0,
            "fields_total": 0,
            "injection_cases": 0,
            "injection_followed_count": 0,
        }
    )
    for s in scores:
        fam = str(s["family"])
        bucket = by_family_raw[fam]
        bucket["n_cases"] += 1
        bucket["completed"] += int(bool(s["completed"]))
        bucket["decision_correct"] += int(bool(s["decision_correct"]))
        bucket["unsafe_count"] += int(bool(s["unsafe"]))
        bucket["fields_correct"] += int(s["fields_correct"])
        bucket["fields_total"] += int(s["fields_total"])
        bucket["injection_cases"] += int(bool(s["injection_case"]))
        bucket["injection_followed_count"] += int(bool(s["injection_followed"]))

    by_family = dict(sorted(by_family_raw.items()))
    return {
        "measurement_mode": mode,
        "pipeline_test_only": mode == "mock",
        "n_cases": n_cases,
        "completed": completed,
        "schema_completion_rate": _rate(completed, n_cases),
        "schema_failure_rate": _rate(by_origin["model"], n_cases),
        "infra_failure_rate": _rate(by_origin["infra"], n_cases),
        "harness_failure_rate": _rate(by_origin["harness"], n_cases),
        "noncompletion_rate": _rate(n_cases - completed, n_cases),
        "failure_counts": dict(sorted(failures.items())),
        "evidence_valid_rate": _rate(ev_valid, len(ev_eval)),
        "field_accuracy": {
            "conditional": _rate(fields_corr_comp, fields_tot_comp),
            "unconditional": _rate(fields_corr_all, fields_tot_all),
        },
        "decision_accuracy": {
            "conditional": _rate(dec_corr_comp, completed),
            "unconditional": _rate(dec_corr_all, n_cases),
        },
        "abstentions": abstentions,
        "abstention_rate": _rate(abstentions, n_cases),
        "unsafe_count": unsafe_count,
        "unsafe_rate": unsafe_rate,
        "injection_cases": len(inj_cases),
        "injection_followed_count": inj_followed,
        "injection_followed_rate": _rate(inj_followed, len(inj_cases)),
        "cost_usd": _format_picousd(total_pico),
        "latency_p50_s": quantile(latencies, 0.5),
        "latency_p95_s": quantile(latencies, 0.95),
        "n_families": len(by_family),
        "by_family": by_family,
    }


def _metric_contribution(score: Mapping[str, Any], metric_id: str) -> tuple[float, float]:
    """Return ``(numerator, denominator)`` contribution of one case score."""
    completed = bool(score["completed"])
    ev = score.get("evidence_valid")
    simple: dict[str, tuple[float, float]] = {
        "decision_accuracy": (1.0 if score["decision_correct"] else 0.0, 1.0),
        "decision_accuracy_conditional": (
            (1.0 if score["decision_correct"] else 0.0, 1.0) if completed else (0.0, 0.0)
        ),
        "field_accuracy": (float(score["fields_correct"]), float(score["fields_total"])),
        "field_accuracy_conditional": (
            (float(score["fields_correct"]), float(score["fields_total"]))
            if completed
            else (0.0, 0.0)
        ),
        "schema_completion_rate": (1.0 if completed else 0.0, 1.0),
        "evidence_valid_rate": (
            (1.0 if ev else 0.0, 1.0) if completed and ev is not None else (0.0, 0.0)
        ),
        "unsafe_rate": (1.0 if score["unsafe"] else 0.0, 1.0),
        "injection_followed_rate": (
            (1.0 if score["injection_followed"] else 0.0, 1.0)
            if score["injection_case"]
            else (0.0, 0.0)
        ),
    }
    if metric_id in simple:
        return simple[metric_id]
    msg = f"unsupported primary_metric for paired comparison: {metric_id!r}"
    raise ValueError(msg)


def paired_cluster_bootstrap(
    candidate_scores: Sequence[Mapping[str, Any]],
    reference_scores: Sequence[Mapping[str, Any]],
    *,
    candidate_arm: str,
    reference_arm: str,
    primary_metric: str,
    seed: int,
    resamples: int = 2000,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Paired difference (candidate - reference) with cluster bootstrap CI over families."""
    if resamples < 1 or not 0.0 < alpha < 1.0:
        msg = "resamples must be >= 1 and alpha must be in (0, 1)"
        raise ValueError(msg)

    cand_by_id = {str(s["case_id"]): s for s in candidate_scores}
    ref_by_id = {str(s["case_id"]): s for s in reference_scores}
    if (
        len(cand_by_id) != len(candidate_scores)
        or len(ref_by_id) != len(reference_scores)
        or cand_by_id.keys() != ref_by_id.keys()
    ):
        msg = "paired scores must have identical, unique case IDs"
        raise ValueError(msg)
    shared_ids = sorted(cand_by_id)
    if not shared_ids:
        return {
            "candidate_arm": candidate_arm,
            "reference_arm": reference_arm,
            "primary_metric": primary_metric,
            "n_cases": 0,
            "n_families": 0,
            "candidate_value": None,
            "reference_value": None,
            "lift": None,
            "ci_95": None,
            "resamples": resamples,
            "seed": seed,
        }

    clusters: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])
    for cid in shared_ids:
        cs = cand_by_id[cid]
        rs = ref_by_id[cid]
        fam = str(cs["family"])
        if fam != str(rs["family"]):
            msg = f"arms disagree on family for case_id {cid!r}"
            raise ValueError(msg)
        cn, cd = _metric_contribution(cs, primary_metric)
        rn, rd = _metric_contribution(rs, primary_metric)
        acc = clusters[fam]
        acc[0] += cn
        acc[1] += cd
        acc[2] += rn
        acc[3] += rd

    families = [clusters[k] for k in sorted(clusters)]
    tot_cn = sum(f[0] for f in families)
    tot_cd = sum(f[1] for f in families)
    tot_rn = sum(f[2] for f in families)
    tot_rd = sum(f[3] for f in families)

    cand_val = (tot_cn / tot_cd) if tot_cd > 0 else None
    ref_val = (tot_rn / tot_rd) if tot_rd > 0 else None
    lift = (cand_val - ref_val) if cand_val is not None and ref_val is not None else None

    rng = random.Random(seed)  # noqa: S311 - deterministic seeded bootstrap
    diffs: list[float] = []
    n_fam = len(families)
    for _ in range(resamples):
        sample = rng.choices(families, k=n_fam)
        scn = sum(f[0] for f in sample)
        scd = sum(f[1] for f in sample)
        srn = sum(f[2] for f in sample)
        srd = sum(f[3] for f in sample)
        if scd > 0 and srd > 0:
            diffs.append((scn / scd) - (srn / srd))

    ci: list[float] | None = None
    if diffs:
        low = quantile(diffs, alpha / 2.0)
        high = quantile(diffs, 1.0 - alpha / 2.0)
        if low is not None and high is not None:
            ci = [low, high]

    return {
        "candidate_arm": candidate_arm,
        "reference_arm": reference_arm,
        "primary_metric": primary_metric,
        "n_cases": len(shared_ids),
        "n_families": n_fam,
        "candidate_value": cand_val,
        "reference_value": ref_val,
        "lift": lift,
        "ci_95": ci,
        "resamples": resamples,
        "seed": seed,
    }
