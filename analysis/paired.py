"""Paired synthetic-evaluation statistics with template-level resampling."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Iterable
from statistics import fmean
from typing import Any


def quantile(values: Iterable[float], probability: float) -> float:
    """Return the linearly interpolated empirical quantile."""
    ordered = sorted(values)
    if not ordered or not 0 <= probability <= 1:
        raise ValueError("Quantiles require samples and a probability between zero and one")
    index = (len(ordered) - 1) * probability
    lower = math.floor(index)
    return ordered[lower] + (ordered[math.ceil(index)] - ordered[lower]) * (index - lower)


def false_approval_upper(events: int, templates: int, alpha: float = 0.025) -> float:
    """Invert the Bernoulli Chernoff lower-tail bound over independent templates."""
    if templates < 1 or not 0 <= events <= templates or not 0 < alpha < 1:
        raise ValueError("Invalid template counts or tail probability")
    if events == 0:
        return -math.expm1(math.log(alpha) / templates)
    if events == templates:
        return 1.0
    observed = events / templates
    target = -math.log(alpha) / templates
    lower, upper = observed, 1.0
    for _ in range(52):
        mid = (lower + upper) / 2
        if mid in (lower, upper):
            break
        divergence = (
            observed * math.log(observed / mid)
            + (1 - observed) * math.log((1 - observed) / (1 - mid))
        )
        if divergence < target:
            lower = mid
        else:
            upper = mid
    return upper


def _index(passes: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    if not passes:
        raise ValueError("No complete scored passes")
    indexed: dict[str, list[dict[str, Any]]] = {}
    for run in passes:
        if run["status"] != "COMPLETE" or not run["grades"]:
            raise ValueError("A comparison requires complete, nonempty passes")
        grades = {row["case_id"]: row for row in run["grades"]}
        if len(grades) != len(run["grades"]) or (indexed and indexed.keys() != grades.keys()):
            raise ValueError("Each repeat must have exactly the same case IDs")
        for case_id, grade in grades.items():
            indexed.setdefault(case_id, []).append(grade)
    return indexed


def compare(
    baseline_passes: list[dict[str, Any]],
    candidate_passes: list[dict[str, Any]],
    *,
    seed: int,
    resamples: int = 10_000,
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Use the same template resamples for the weighted lift and false-approval delta.

    ``alpha`` sets only the two-sided lift interval (0.05 / k for the secondary family);
    the false-approval bounds keep their pre-registered levels."""
    if seed is None:
        raise ValueError(
            "the recorded analysis seed is withheld from this release; pass an explicit seed"
        )
    baseline, candidate = _index(baseline_passes), _index(candidate_passes)
    if baseline.keys() != candidate.keys() or resamples < 1 or not 0 < alpha < 1:
        raise ValueError("A paired comparison requires identical case IDs, a resample and a valid level")

    clusters: dict[tuple[str, str], list[tuple[float, float, bool]]] = defaultdict(list)
    template_strata: dict[str, str] = {}
    for case in sorted(baseline):
        reference, treatment = baseline[case], candidate[case]
        identities = {
            (row["stratum"], row["generating_unit_id"], row["expected_decision"])
            for row in (*reference, *treatment)
        }
        if len(identities) != 1:
            raise ValueError(f"Arms or repeats disagree on oracle or template metadata for {case}")
        stratum, template, _ = identities.pop()
        if not stratum or not template or template_strata.setdefault(template, stratum) != stratum:
            raise ValueError("Template IDs must be present and confined to one stratum")
        reference_events = [row["error_category"] == "false_approval" for row in reference]
        treatment_events = [row["error_category"] == "false_approval" for row in treatment]
        clusters[stratum, template].append((
            fmean(row["weighted_error"] for row in reference)
            - fmean(row["weighted_error"] for row in treatment),
            fmean(treatment_events) - fmean(reference_events),
            any(treatment_events),
        ))

    if len({len(rows) for rows in clusters.values()}) != 1:
        raise ValueError("The frozen design requires the same number of cases per template")
    strata: dict[str, list[tuple[float, float]]] = defaultdict(list)
    events = 0
    for (stratum, _), rows in sorted(clusters.items()):
        strata[stratum].append((fmean(row[0] for row in rows), fmean(row[1] for row in rows)))
        events += any(row[2] for row in rows)
    pool = [pair for members in strata.values() for pair in members]
    rng = random.Random(seed)
    lift_samples = []
    approval_samples = []
    for _ in range(resamples):
        replicate = [pair for members in strata.values() for pair in rng.choices(members, k=len(members))]
        lift_samples.append(100 * fmean(pair[0] for pair in replicate))
        approval_samples.append(fmean(pair[1] for pair in replicate))
    rare_upper = false_approval_upper(events, len(pool))
    bootstrap_upper = quantile(approval_samples, 0.975)
    return {
        "case_count": len(candidate),
        "template_count": len(pool),
        "templates_by_stratum": {name: len(members) for name, members in sorted(strata.items())},
        "resamples": resamples,
        "seed": seed,
        "lift_per_100": 100 * fmean(pair[0] for pair in pool),
        "lift_interval_per_100": [quantile(lift_samples, p) for p in (alpha / 2, 1 - alpha / 2)],
        "false_approval_delta": fmean(pair[1] for pair in pool),
        "candidate_templates_with_false_approval": events,
        "false_approval_bootstrap_upper": bootstrap_upper,
        "false_approval_template_upper": rare_upper,
        "false_approval_upper": max(rare_upper, bootstrap_upper),
    }
