"""Draft the Stage B addendum from dev artifacts. It renders and opens no held-out case.

Every value comes from a Stage A rule applied to dev results, the committed fixture
manifest's sealed template registry, and the spend ledger opened read-only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sqlite3
import subprocess
from collections import defaultdict
from collections.abc import Callable
from decimal import Decimal
from pathlib import Path
from statistics import NormalDist, fmean, stdev
from typing import Any

from adapters.wardgate import get_task_spec
from analysis.confirmatory import (
    AUDIT_RESULT as AUDIT_RESULT_PATH,
    CLASSES,
    choose_candidate,
    label_gate,
    load_audit_result,
    select_templates,
)
from analysis.dev_summary import cost_at_standard_price
from analysis.paired import compare, false_approval_upper, quantile
from polaris_runner import ClaudeBackend, ClaudeConfig, EngagementSpec
from polaris_runner.contract import validate_case
from polaris_runner.pricing import PICO_PER_USD, worst_case_picousd

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / ".polaris"
MANIFEST = ROOT / "customers" / "wardgate" / "manifest.json"
DEV_INPUTS = ROOT / "customers" / "wardgate" / "data" / "dev" / "inputs.jsonl"
# The recorded selection/draw/analysis seed value is withheld from this release;
# see the manifest's public_release note. Re-running these analyses requires the
# private development repository.
SEED: int | None = None
REPEATS = 3
K_MIN_PER_PATHWAY = 10
MARGIN = 1.25
CEILING_USD = Decimal(10)
PRE_F4_LIMIT = 6.0
DEV_CASES = 72
RAISED_MAX_TOKENS = 3072
FROZEN_STATUS = "FROZEN: Stage B approved by Tomiwa; G5 is met once this file is committed"
DRAFT_STATUS = "DRAFT: not committed; G5 not met"
POWER_TARGET = 0.8
Z_SUM_SQUARED = (NormalDist().inv_cdf(0.975) + NormalDist().inv_cdf(0.80)) ** 2
MODELS = {"haiku": "claude-haiku-5-5", "sonnet": "claude-sonnet-5-5", "opus": "claude-opus-5-5"}
# (run folder, latency folder, base model). The cache-off F3 batch measures cost only.
CONFIGURATIONS = {
    "haiku": ("f2/haiku", "latency", "haiku"),
    "sonnet": ("f2/sonnet", "latency", "sonnet"),
    "opus": ("f2/opus", "latency", "opus"),
    "haiku-cap-3072": ("f3/cap-3072/haiku", "latency-restart", "haiku"),
}
RUN_FIELDS = ("fixture_sha256", "prompt_sha256", "schema_sha256", "config")


def _gamma_p(a: float, x: float) -> float:
    """Regularized lower incomplete gamma function P(a, x)."""
    if x <= 0:
        return 0.0
    scale = math.exp(-x + a * math.log(x) - math.lgamma(a))
    if x < a + 1:
        term = total = 1 / a
        n = a
        while abs(term) > abs(total) * 1e-16:
            n += 1
            term *= x / n
            total += term
        return total * scale
    tiny = 1e-300
    b, c = x + 1 - a, 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 10_000):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        h *= d * c
        if abs(d * c - 1) < 1e-16:
            break
    return 1 - scale * h


def chi2_quantile(probability: float, df: int) -> float:
    if not 0 < probability < 1 or df < 1:
        raise ValueError("A chi-square quantile needs 0 < p < 1 and at least one degree of freedom")
    low, high = 0.0, float(df)
    while _gamma_p(df / 2, high / 2) < probability:
        high *= 2
    for _ in range(200):
        middle = (low + high) / 2
        low, high = (middle, high) if _gamma_p(df / 2, middle / 2) < probability else (low, middle)
    return (low + high) / 2


def upper_sd(values: list[float]) -> tuple[float, float]:
    """The spread and its one-sided 80% upper confidence limit."""
    spread = stdev(values)
    k = len(values)
    return spread, spread * math.sqrt((k - 1) / chi2_quantile(0.20, k - 1))


def template_means(
    baseline: list[dict[str, Any]], candidate: list[dict[str, Any]],
) -> dict[str, list[float]]:
    """Per-template mean of (baseline - candidate) weighted error per 100, by stratum."""
    cases: dict[str, dict[str, list[dict]]] = defaultdict(lambda: {"base": [], "cand": []})
    for side, passes in (("base", baseline), ("cand", candidate)):
        for run in passes:
            for row in run["grades"]:
                cases[row["case_id"]][side].append(row)
    templates: dict[tuple[str, str], list[float]] = defaultdict(list)
    for rows in cases.values():
        first = rows["base"][0]
        templates[first["stratum"], first["generating_unit_id"]].append(
            100 * (fmean(r["weighted_error"] for r in rows["base"])
                   - fmean(r["weighted_error"] for r in rows["cand"]))
        )
    strata: dict[str, list[float]] = defaultdict(list)
    for (stratum, _), values in sorted(templates.items()):
        strata[stratum].append(fmean(values))
    return dict(strata)


def allocate(total: int, capacity: dict[str, int]) -> dict[str, int]:
    """Split templates across strata in proportion to capacity, largest remainder first."""
    whole = sum(capacity.values())
    shares = {key: total * size / whole for key, size in capacity.items()}
    counts = {key: math.floor(share) for key, share in shares.items()}
    for key in sorted(shares, key=lambda key: (-(shares[key] - counts[key]), key))[:total - sum(counts.values())]:
        counts[key] += 1
    return counts


def formula_k(s_up: float, minimum_lift: float) -> int:
    return 0 if s_up == 0 else math.ceil(Z_SUM_SQUARED * s_up**2 / minimum_lift**2)


def simulated_power(
    strata: dict[str, list[float]], k: int, minimum_lift: float, *,
    seed: int, sims: int = 1000, resamples: int = 10_000,
) -> float:
    """Share of simulated studies, shifted to a true lift of D, whose interval clears zero."""
    if seed is None:
        raise ValueError(
            "the recorded analysis seed is withheld from this release; pass an explicit seed"
        )
    allocation = allocate(k, {key: len(values) for key, values in strata.items()})
    shift = minimum_lift - fmean(value for values in strata.values() for value in values)
    rng = random.Random(seed)
    hits = 0
    for _ in range(sims):
        drawn = [
            [rng.choice(strata[key]) + shift for _ in range(count)]
            for key, count in allocation.items() if count
        ]
        samples = [
            sum(sum(rng.choices(values, k=len(values))) for values in drawn) / k
            for _ in range(resamples)
        ]
        hits += quantile(samples, 0.025) > 0
    return hits / sims


def k_lift(strata: dict[str, list[float]], minimum_lift: float, limit: int) -> dict[str, Any]:
    pooled = [value for values in strata.values() for value in values]
    spread, s_up = upper_sd(pooled)
    start = formula_k(s_up, minimum_lift)
    if start == 0:
        return {"s": spread, "s_up": s_up, "formula_k": 0, "k_lift": 0, "power_trace": {}}
    trace = {}
    for k in range(max(start, len(strata)), limit + 1):
        trace[k] = simulated_power(strata, k, minimum_lift, seed=SEED)
        if trace[k] >= POWER_TARGET:
            return {"s": spread, "s_up": s_up, "formula_k": start, "k_lift": k, "power_trace": trace}
    return {"s": spread, "s_up": s_up, "formula_k": start, "k_lift": None, "power_trace": trace,
            "note": f"80% power not reached at or below {limit} templates"}


def k_fa(pi_hat: float, limit: int = 20_000) -> int | None:
    """Backstop sizing; None means unattainable within the dev estimate."""
    zero_event = next(k for k in range(1, limit) if false_approval_upper(0, k) < 0.02)
    if pi_hat == 0:
        return zero_event
    if pi_hat >= 0.02:
        return None
    for k in range(zero_event, limit + 1):
        log_pmf = [
            math.lgamma(k + 1) - math.lgamma(e + 1) - math.lgamma(k - e + 1)
            + e * math.log(pi_hat) + (k - e) * math.log1p(-pi_hat)
            for e in range(k + 1)
        ]
        if sum(math.exp(v) for e, v in enumerate(log_pmf) if false_approval_upper(e, k) < 0.02) >= 0.8:
            return k
    return None


def plan_heldout(
    *, candidate: str, costs: dict[str, float], secondary: list[str], opus: str | None,
    k_run: int, k_opus: int, k_min: int, remaining_usd: float, cases_per_template: int,
) -> dict[str, Any]:
    """Apply the Stage A held-out spend reductions in their fixed order."""
    arms = list(secondary)
    trace: list[str] = []
    per_template = cases_per_template * REPEATS

    def projected() -> float:
        opus_part = k_opus * costs[opus] if opus and k_opus else 0.0
        return per_template * (k_run * (costs[candidate] + sum(costs[a] for a in arms)) + opus_part)

    def fits() -> bool:
        return MARGIN * projected() <= remaining_usd

    if not fits() and opus and k_opus > k_min:
        k_opus = k_min
        trace.append(f"Shrank the Opus subset to K_min = {k_min}.")
    if not fits() and opus and k_opus:
        k_opus = 0
        trace.append("Dropped Opus from held-out: not scored on held-out: budget.")
    while not fits() and arms:
        dropped = max(arms, key=lambda arm: costs[arm])
        arms.remove(dropped)
        trace.append(f"Dropped {dropped} from held-out: not scored on held-out: budget.")
    while not fits() and k_run > k_min:
        k_run -= 1
        trace.append(f"Reduced K_run to {k_run}.")
    return {
        "status": "FITS" if fits() else "NOT RUN",
        "k_afford": k_run, "k_opus": k_opus if opus else None,
        "paid_arms": [candidate, *arms, *([opus] if opus and k_opus else [])],
        "projected_usd": projected(), "projected_with_margin_usd": MARGIN * projected(),
        "remaining_usd": remaining_usd, "reductions": trace,
    }


def committed_dev_files(commit: str) -> dict[str, str]:
    text = subprocess.run(
        ["git", "show", f"{commit}:customers/wardgate/manifest.json"], cwd=ROOT, check=True,
        capture_output=True, encoding="utf-8",
    ).stdout
    return json.loads(text)["splits"]["dev"]["files"]


def check_repeats(
    name: str, manifests: list[dict], dev_files: dict[str, str],
    read: Callable[[str], dict[str, str]] = committed_dev_files,
) -> None:
    """Every repeat of a configuration must send the same request on the same dev files.

    The whole-manifest hash changes when fixture code outside rendering changes, so the
    dev split's file hashes at each repeat's harness commit are compared instead.
    """
    for manifest in manifests:
        if any(manifest[key] != manifests[0][key] for key in ("prompt_sha256", "schema_sha256", "config")):
            raise ValueError(f"{name}: repeats differ in prompt, schema or configuration")
        if read(manifest["harness_commit"]) != dev_files:
            raise ValueError(f"{name}: a repeat ran on dev files that differ from the split of record")


def best_iterations(configs: dict[str, dict[str, Any]]) -> dict[str, str]:
    """Each model's frozen configuration: its complete dev iteration with the fewest weighted errors."""
    best: dict[str, tuple[float, str]] = {}
    for name, row in configs.items():
        if len(row["passes"]) != REPEATS:
            continue
        score = (fmean(p["weighted_error_per_100"] for p in row["passes"]), name)
        best[row["base"]] = min(best.get(row["base"], score), score)
    return {base: name for base, (_, name) in sorted(best.items())}


class _NoClient:
    max_retries = 0  # ClaudeBackend checks this; sizing a reserve makes no call


def request_reserves(config: dict[str, Any], cases: list[dict]) -> list[int]:
    """The harness's own per-request batch reservation, in pico-USD, for each case."""
    spec = get_task_spec()
    engagement = EngagementSpec(
        system_prompt=spec["system_prompt"], output_schema=spec["response_schema"],
        pathways=frozenset(spec["pathways"]), data_class="synthetic",
    )
    claude = ClaudeConfig(**config)
    backend = ClaudeBackend(_NoClient(), engagement, None, claude)
    return [
        worst_case_picousd(claude.model, input_token_bound=backend.input_token_bound(validate_case(case)),
                           max_tokens=claude.max_tokens, batch=True, cache=claude.cache)
        for case in cases
    ]


def draw_coverage(draw: dict[str, list[str]], registry: dict[str, dict[str, list[str]]]) -> dict[str, Any]:
    """Templates per scoring class in each pathway's draw; the rule needs at least two of each."""
    counts = {
        pathway: {label: sum(label in registry[pathway][t] for t in ids) for label in CLASSES}
        for pathway, ids in draw.items()
    }
    return {"templates_per_class": counts,
            "meets_two_per_class": all(n >= 2 for row in counts.values() for n in row.values())}


def budget_path(remaining_usd: float, steps: list[tuple[str, float, float]]) -> dict[str, Any]:
    """Walk batches in submission order, one in flight at a time.

    Each step is (label, reserve, expected cost). The expected walk settles each batch at
    its measured dev cost; the worst-case walk settles it at its full reserve, the most
    the ledger lets it charge, and reports the first batch the ledger would refuse.
    """
    expected = worst = remaining_usd
    refused = None
    spent, peak, peak_step = 0.0, 0.0, None
    for label, reserve, cost in steps:
        if reserve > expected:
            raise ValueError(f"{label} does not fit even at measured cost")
        if spent + reserve > peak:
            peak, peak_step = spent + reserve, label
        expected -= cost
        spent += cost
        if refused is None:
            if reserve > worst:
                refused = label
            else:
                worst -= reserve
    return {"expected_remaining_usd": expected, "worst_case_first_refused": refused,
            "worst_case_remaining_usd": worst, "peak_commitment_usd": peak, "peak_step": peak_step}


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _passes(folder: Path) -> tuple[list[dict], list[dict]]:
    passes, manifests = [], []
    for repeat in range(1, REPEATS + 1):
        score = folder / f"repeat-{repeat}" / "score.json"
        if score.is_file() and _load(score).get("status") == "COMPLETE":
            passes.append(_load(score))
            manifests.append(_load(folder / f"repeat-{repeat}" / "manifest.json"))
    return passes, manifests


def _ledger(path: Path) -> dict[str, Any]:
    pico = Decimal(10) ** 12
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        spent, held = (
            Decimal(conn.execute(query).fetchone()[0]) / pico for query in (
                "SELECT COALESCE(SUM(actual_picousd), 0) FROM reservations WHERE state = 'settled'",
                "SELECT COALESCE(SUM(reserved_picousd), 0) FROM reservations "
                "WHERE state IN ('reserved', 'submitted', 'ambiguous')",
            )
        )
        held_rows = [
            {"kind": kind, "state": state, "reserved_usd": str(Decimal(reserved) / pico)}
            for kind, state, reserved in conn.execute(
                "SELECT kind, state, reserved_picousd FROM reservations "
                "WHERE state IN ('reserved', 'submitted', 'ambiguous') ORDER BY rowid")
        ]
        batch_reserves = [
            {"model": model, "reserved_usd": str(Decimal(reserved) / pico), "reserved_picousd": reserved,
             "requests": requests}
            for model, reserved, requests in conn.execute(
                "SELECT r.model, r.reserved_picousd, COUNT(b.custom_id) FROM reservations r "
                "JOIN batch_requests b USING (reservation_id) WHERE r.kind = 'batch' "
                "GROUP BY r.reservation_id ORDER BY r.rowid")
        ]
    finally:
        conn.close()
    return {"spent_usd": str(spent), "held_usd": str(held), "remaining_usd": str(CEILING_USD - spent - held),
            "held_reservations": held_rows, "batch_reserves": batch_reserves}


def _hardest_criterion(passes: list[dict]) -> dict[str, Any]:
    correct: dict[str, list[bool]] = defaultdict(list)
    approvals: dict[str, int] = defaultdict(int)
    for run in passes:
        for row in run["grades"]:
            for criterion, matched in row["criteria_match"].items():
                correct[criterion].append(bool(matched))
                approvals[criterion] += row["error_category"] == "false_approval" and not matched
    accuracy = {criterion: fmean(values) for criterion, values in correct.items()}
    best = min((accuracy[c], -approvals[c]) for c in accuracy)
    tied = sorted(c for c in accuracy if (accuracy[c], -approvals[c]) == best)
    return {"criterion": tied[0] if len(tied) == 1 else None, "tied": tied,
            "pooled_field_accuracy": accuracy, "false_approvals_with_criterion_wrong": dict(approvals)}


def _config_hash(manifest: dict) -> str:
    frozen = {key: manifest[key] for key in ("config", "prompt_sha256", "schema_sha256")}
    return hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()


def compute(
    waiver_commit: str | None, local_observed: dict[str, str] | None = None, approval: str | None = None,
    chosen_option: str | None = None,
) -> dict[str, Any]:
    gate = label_gate(load_audit_result(), waiver_commit)
    if approval and gate["label_gate"] not in ("PASSED", "WAIVED"):
        raise ValueError("A Stage B freeze needs a passed audit or a verified G4 waiver")
    manifest = _load(MANIFEST)
    dev_files = manifest["splits"]["dev"]["files"]
    dev_cases = [json.loads(line) for line in DEV_INPUTS.read_text(encoding="utf-8").splitlines() if line]
    local, local_manifests = _passes(RUNS / "f2" / "local")
    check_repeats("local", local_manifests, dev_files)
    local_manifest = local_manifests[0]
    regex, _ = _passes(RUNS / "f2" / "regex")
    configs: dict[str, dict[str, Any]] = {}
    for name, (folder, latency_folder, model) in CONFIGURATIONS.items():
        passes, run_manifests = _passes(RUNS / folder)
        if run_manifests:
            check_repeats(name, run_manifests, dev_files)
        run_manifest = run_manifests[0] if run_manifests else None
        timing = RUNS / folder / latency_folder
        p95 = None
        if (timing / "score.json").is_file() and run_manifest:
            score, timing_manifest = _load(timing / "score.json"), _load(timing / "manifest.json")
            if score.get("status") == "COMPLETE" and all(
                timing_manifest.get(key) == run_manifest[key] for key in RUN_FIELDS
            ):
                p95 = score["p95_seconds"]
        rows = [row for run in passes for row in run["grades"]]
        configs[name] = {
            "expected_repeats": REPEATS, "passes": passes, "p95_seconds": p95,
            "standard_cost_per_1000": cost_at_standard_price(rows, MODELS[model]) if rows else None,
            "batch_cost_per_case_usd": sum(p["api_cost_usd"] for p in passes) / max(1, len(rows)),
            "model": MODELS[model], "base": model, "manifest": run_manifest,
            "truncation_rate": fmean(row["failure_type"] == "model:truncated" for row in rows) if rows else None,
        }
    candidate = choose_candidate(configs, seed=SEED)
    local_mean = fmean(p["weighted_error_per_100"] for p in local)
    minimum_lift = 0.25 * local_mean
    trace = {}
    for name, row in configs.items():
        complete = len(row["passes"]) == REPEATS
        trace[name] = {
            "complete_repeats": len(row["passes"]), "expected_repeats": REPEATS,
            "dev_weighted_errors_per_100": fmean(p["weighted_error_per_100"] for p in row["passes"]) if complete else None,
            "standard_cost_per_1000": row["standard_cost_per_1000"], "p95_seconds": row["p95_seconds"],
            "truncation_rate": row["truncation_rate"],
            "selection": "candidate" if name == candidate else ("eligible" if complete else "excluded: incomplete dev repeats"),
        }
        if complete and name != candidate:
            trace[name]["paired_vs_candidate_per_100"] = compare(
                configs[candidate]["passes"], row["passes"], seed=SEED)["lift_interval_per_100"]

    k_pool_p = manifest["splits"]["heldout"]["templates_per_pathway"]
    k_pool = sum(k_pool_p.values())
    k_min = K_MIN_PER_PATHWAY * len(k_pool_p)
    cases_per_template = manifest["splits"]["heldout"]["cases_per_template"]
    primary = compare(local, configs[candidate]["passes"], seed=SEED)
    pi_hat = primary["candidate_templates_with_false_approval"] / primary["template_count"]
    lift = k_lift(template_means(local, configs[candidate]["passes"]), minimum_lift, k_pool)
    fa = k_fa(pi_hat)
    lift_need = lift["k_lift"] if lift["k_lift"] is not None else k_pool + 1
    k_target = max(lift_need, fa, k_min) if fa is not None and fa <= k_pool else max(lift_need, k_min)
    k_run_cap = min(k_target, k_pool)

    arms = best_iterations(configs)
    base_secondary = [arms[n] for n in ("haiku", "sonnet") if n in arms and n != configs[candidate]["base"]]
    opus = None if configs[candidate]["base"] == "opus" else "opus"
    opus_size: dict[str, Any] = {}
    if opus:
        opus_passes = configs["opus"]["passes"]
        _, s_opus_up = upper_sd([v for vs in template_means(local, opus_passes).values() for v in vs])
        required = max(k_min, math.ceil((1.96 * s_opus_up / minimum_lift) ** 2))
        opus_size = {"s_opus_up": s_opus_up, "k_opus_req": required,
                     "dev_repeats_used": len(opus_passes), "k_opus_initial": min(required, k_run_cap)}
    ledger = _ledger(RUNS / "overnight.sqlite3")
    costs = {name: row["batch_cost_per_case_usd"] for name, row in configs.items()}
    plan = plan_heldout(
        candidate=candidate, costs=costs, secondary=base_secondary, opus=opus,
        k_run=k_run_cap, k_opus=opus_size.get("k_opus_initial", 0), k_min=k_min,
        remaining_usd=float(ledger["remaining_usd"]), cases_per_template=cases_per_template,
    )
    k_run = min(k_target, k_pool, plan["k_afford"])
    allocation = allocate(k_run, k_pool_p)
    registry = manifest["splits"]["heldout"]["template_scoring_classes"]
    draw = (
        {p: select_templates(registry[p], allocation[p], seed=SEED) for p in sorted(registry)}
        if k_run < k_pool else {p: sorted(registry[p]) for p in sorted(registry)}
    )
    binding = [cap for cap, value in (("pool", k_pool), ("budget", plan["k_afford"])) if value < k_target]
    s_up = lift["s_up"]
    scored_arms = [*plan["paid_arms"], "local", "regex"]
    remaining = float(ledger["remaining_usd"])
    committed = float(CEILING_USD) - remaining
    room = PRE_F4_LIMIT - committed
    heldout_requests = k_run * cases_per_template
    dev_reserve = {
        name: [r / PICO_PER_USD for r in request_reserves(row["manifest"]["config"], dev_cases)]
        for name, row in configs.items() if row["manifest"]
    }
    reserve = {
        arm: {"dev_batch_usd": sum(dev_reserve[arm]),
              "heldout_batch_estimate_usd": heldout_requests * fmean(dev_reserve[arm]),
              "heldout_batch_at_dev_max_usd": heldout_requests * max(dev_reserve[arm])}
        for arm in plan["paid_arms"]
    }
    unfinished = {
        name: {
            "missing_repeats": REPEATS - len(row["passes"]),
            "reserve_per_repeat_usd": sum(dev_reserve[name]),
            "measured_cost_per_repeat_usd": row["batch_cost_per_case_usd"] * DEV_CASES,
            "pre_f4_room_usd": room,
            "fits": sum(dev_reserve[name]) <= room,
        }
        for name, row in configs.items() if 0 < len(row["passes"]) < REPEATS
    }
    raised = {
        name: {
            "truncation_rate": row["truncation_rate"],
            "reserve_per_repeat_usd": sum(request_reserves(
                {**row["manifest"]["config"], "max_tokens": RAISED_MAX_TOKENS}, dev_cases)) / PICO_PER_USD,
            "pre_f4_room_usd": room,
        }
        for name, row in configs.items()
        if row["manifest"] and row["truncation_rate"] > 0.01 and row["manifest"]["config"]["max_tokens"] < RAISED_MAX_TOKENS
        and not any(
            other["base"] == row["base"] and other["manifest"]
            and other["manifest"]["config"]["max_tokens"] >= RAISED_MAX_TOKENS
            for other in configs.values()
        )
    }
    recomputed = {
        sum(request_reserves(_load(path)["config"], dev_cases))
        for path in RUNS.glob("f[23]/**/repeat-1/manifest.json")
        if str(_load(path)["config"].get("model", "")).startswith("claude-")
    }
    formula_check = {
        "batches": len(ledger["batch_reserves"]),
        "matched": sum(b["reserved_picousd"] in recomputed for b in ledger["batch_reserves"]),
    }
    per_template_runs = cases_per_template * REPEATS
    steps = [
        (f"{arm} held-out repeat {n}", reserve[arm]["heldout_batch_estimate_usd"],
         configs[arm]["batch_cost_per_case_usd"] * heldout_requests)
        for arm in plan["paid_arms"] for n in range(1, REPEATS + 1)
    ]
    path = budget_path(remaining, steps)
    candidate_reserve = reserve[candidate]["heldout_batch_estimate_usd"]
    path["candidate_last_repeat_fits_if_each_earlier_repeat_costs_at_most_usd"] = (
        (remaining - candidate_reserve) / (REPEATS - 1))
    completion = {}
    for name, row in unfinished.items():
        if not row["fits"]:
            continue
        base = configs[name]["base"]
        swapped = [name if configs[a]["base"] == base else a for a in [candidate, *base_secondary]]
        if name not in swapped:
            swapped.append(name)
        per_template = per_template_runs * sum(costs[a] for a in swapped)
        completion[name] = {
            "dev_cost_usd": row["measured_cost_per_repeat_usd"] * row["missing_repeats"],
            "dev_reserve_usd": row["reserve_per_repeat_usd"] * row["missing_repeats"],
            "paid_arms": swapped,
            "projected_usd": {k: k * per_template for k in (k_min, k_pool)},
            "opus_still_dropped": all(
                MARGIN * (k * per_template + k_min * per_template_runs * costs["opus"])
                > remaining - row["measured_cost_per_repeat_usd"] * row["missing_repeats"]
                for k in (k_min, k_pool)
            ),
        }
    if approval and completion and not chosen_option:
        raise ValueError("A freeze with an unfinished but affordable iteration must name the chosen option")
    return {
        **gate,
        "status": FROZEN_STATUS if approval else DRAFT_STATUS,
        "approval": approval,
        "chosen_option": chosen_option,
        "human_audit_result_sha256": hashlib.sha256(AUDIT_RESULT_PATH.read_bytes()).hexdigest(),
        "unfinished_dev_configurations": unfinished,
        "raised_max_tokens_not_run": raised,
        "completion_option": completion,
        "budget_path": path,
        "reserve_formula_check": formula_check,
        "draw_coverage": draw_coverage(draw, registry),
        "arm_configurations": arms,
        "stage_a": {"v1_freeze_commit": "cc67a2d", "v2_amendment_commit": waiver_commit},
        "human_audit": _load(AUDIT_RESULT_PATH),
        "local_dev_weighted_errors_per_100": local_mean, "minimum_lift_D_per_100": minimum_lift,
        "minimum_lift_D_sensitivity_per_100": {
            key: 0.25 * fmean(100 * fmean(g["sensitivity_weights"][key] for g in p["grades"]) for p in local)
            for key in local[0]["grades"][0]["sensitivity_weights"]
        },
        "candidate": candidate, "selection_trace": trace, "selection_seed": SEED,
        "candidate_vs_local_dev": primary,
        "hardest_criterion": _hardest_criterion(
            [p for name in ("haiku", "sonnet", "opus") for p in configs[name]["passes"]]),
        "sizing": {
            **{key: value for key, value in lift.items()}, "pi_hat": pi_hat, "k_fa": fa,
            "k_min": k_min, "k_pool": k_pool, "k_pool_per_pathway": k_pool_p,
            "k_target": k_target, "k_afford": plan["k_afford"], "k_run": k_run,
            "k_run_per_pathway": allocation, "binding_caps": binding,
            "smallest_detectable_lift_per_100": 2.80 * s_up / math.sqrt(k_run),
            "smallest_false_approval_margin": false_approval_upper(0, k_run),
        },
        "heldout_draw": {"seed": SEED, "templates": draw},
        "opus": {**opus_size, "k_opus": plan["k_opus"],
                 "half_width_per_100": 1.96 * opus_size["s_opus_up"] / math.sqrt(plan["k_opus"])
                 if opus and plan["k_opus"] else None},
        "frozen_configurations": {
            name: {"sha256": _config_hash(row["manifest"]), "config": row["manifest"]["config"]}
            for name, row in configs.items() if row["manifest"]
        },
        "local_pin": {"config": local_manifest["config"], "harness_commit": local_manifest["harness_commit"],
                      "draft_pr25_commit": None,
                      **(local_observed or {"ollama_image": None, "model_id": None})},
        "heldout_configurations": scored_arms,
        "secondary_family_k": math.comb(len(scored_arms), 2) - 1,
        "cases_per_template": {"dev": manifest["splits"]["dev"]["cases_per_template"],
                               "heldout": cases_per_template},
        "projection": {**plan, "dev_batch_cost_per_case_usd": {a: costs[a] for a in plan["paid_arms"]},
                       "reserve_per_repeat_usd": reserve, "heldout_requests_per_batch": heldout_requests},
        "ledger": ledger,
        "price_snapshot_date": "2026-12-19",
        "fixture_hashes": {split: manifest["splits"][split]["files"] for split in ("dev", "heldout", "reserve")},
        "regex_dev_weighted_errors_per_100": regex[0]["weighted_error_per_100"] if regex else None,
    }


def _usd(value: float | str) -> str:
    return f"${float(value):.4f}"


def _approval_section(r: dict[str, Any]) -> list[str]:
    """The decisions only Tomiwa can make, with the amounts each one commits."""
    p, led, trace = r["projection"], r["ledger"], r["selection_trace"]
    cand = trace[r["candidate"]]
    remaining = float(led["remaining_usd"])
    path = r["budget_path"]
    spend_scope = (
        f"Projected held-out spend is {_usd(p['projected_usd'])}, {_usd(p['projected_with_margin_usd'])} with the "
        "1.25 margin; that is a projection, not a stop. The bound is the $10.00 hard cap, so F4 can charge at "
        f"most {_usd(remaining)}. Reservations need more room than the projection: at measured cost, the "
        f"commitment peaks at {_usd(path['peak_commitment_usd'])} (spend so far plus the batch in flight) when "
        f"{path['peak_step']} is reserved."
    )
    if r["approval"]:
        lines = ["## Approval record", "", f"Tomiwa, verbatim: \"{r['approval']}\"", ""]
        if r["chosen_option"]:
            lines += [f"Chosen option: {r['chosen_option']}", ""]
        lines += [
            f"- **Deviation:** `{name}` stays at {REPEATS - row['missing_repeats']} of {REPEATS} dev repeats "
            f"although finishing it fit under the pre-F4 limit (reserve {_usd(row['reserve_per_repeat_usd'])} "
            f"each against {_usd(row['pre_f4_room_usd'])}). No further tuning; the memo lists this."
            for name, row in r["unfinished_dev_configurations"].items() if row["fits"]
        ]
        return [*lines, f"- **Spend scope:** {spend_scope}", ""]
    lines = ["## Approval needed from Tomiwa", ""]
    options = r["completion_option"]
    number = 1
    for name, row in options.items():
        unfinished = r["unfinished_dev_configurations"][name]
        low, high = (row["projected_usd"][k] for k in sorted(row["projected_usd"], key=int))
        haiku = r["arm_configurations"].get("haiku")
        lines += [
            f"{number}. **Candidate freeze: choose A or B.** `{name}` has "
            f"{REPEATS - unfinished['missing_repeats']} of {REPEATS} dev repeats, so the committed rule "
            "cannot consider it.",
            f"   - **A. Finish `{name}` on dev first.** {unfinished['missing_repeats']} paid dev batches "
            f"(dev split only, one at a time): measured {_usd(unfinished['measured_cost_per_repeat_usd'])} "
            f"each, {_usd(row['dev_cost_usd'])} in total; the ledger reserves "
            f"{_usd(unfinished['reserve_per_repeat_usd'])} each against {_usd(unfinished['pre_f4_room_usd'])} "
            "left under the $6.00 pre-F4 limit. Then rerun this script and let the committed rule pick. "
            f"If the iteration completes, the paid held-out arms are {', '.join(f'`{a}`' for a in row['paid_arms'])} "
            f"(either may be the candidate): projected {_usd(low)} at {sorted(row['projected_usd'], key=int)[0]} "
            f"templates, {_usd(high)} at {sorted(row['projected_usd'], key=int)[-1]}"
            + ("; Opus stays dropped." if row["opus_still_dropped"] else "."),
            f"   - **B. Freeze now.** Candidate `{r['candidate']}` "
            f"({cand['dev_weighted_errors_per_100']:.2f} weighted errors per 100, {cand['truncation_rate']:.1%} "
            "of dev outputs truncated). "
            + (f"Haiku is scored as `{haiku}` ({trace[haiku]['truncation_rate']:.1%} truncated), its best "
               "complete iteration. " if haiku and haiku != r["candidate"] else "")
            + f"Projected held-out spend {_usd(p['projected_usd'])}.",
            "   - **Policy pointer.** The pre-registration runs every configuration 3 times and says no run "
            "is shortened to fit (Noise floor; Development shortfall rule), and A fits the pre-F4 limit. "
            f"B applies the committed selection rule but leaves `{name}` at "
            f"{REPEATS - unfinished['missing_repeats']} of {REPEATS} repeats, which the memo lists as a deviation. "
            "Agent recommendation: A. Not decided.",
        ]
        number += 1
    a_total = [row["dev_cost_usd"] + MARGIN * max(row["projected_usd"].values()) for row in options.values()]
    lines += [
        f"{number}. **Go-ahead for held-out inference** once the chosen option is applied and the frozen "
        "version of this file is committed (G5). Planned held-out spend with the 1.25 margin: "
        f"{_usd(p['projected_with_margin_usd'])} under B"
        + (f", at most {_usd(max(a_total))} under A including its dev batches" if a_total else "")
        + f". {spend_scope}",
        f"{number + 1}. **Live API credit.** Confirm the Console balance or spend limit is at least "
        f"{_usd(remaining)}; then no credit stop can interrupt a pass. The live limit has never been "
        "confirmed.",
        "",
    ]
    return lines


def _settled_section(r: dict[str, Any]) -> list[str]:
    """Items the pre-registration or the measurements already decide."""
    p, hard, pin, path = r["projection"], r["hardest_criterion"], r["local_pin"], r["budget_path"]
    lines = ["## Settled by the pre-registration (no decision needed)", ""]
    for name, row in r["unfinished_dev_configurations"].items():
        if not row["fits"]:
            lines.append(
                f"- **`{name}` cannot be completed.** It has {REPEATS - row['missing_repeats']} of {REPEATS} dev "
                f"repeats; one more reserves {_usd(row['reserve_per_repeat_usd'])} against "
                f"{_usd(row['pre_f4_room_usd'])} under the $6.00 pre-F4 limit, so the committed rule excludes it.")
    for name, row in r["raised_max_tokens_not_run"].items():
        lines.append(
            f"- **No `max_tokens` raise for `{name}`.** It truncated {row['truncation_rate']:.1%} of dev outputs, "
            f"above the 1% trigger, but one {RAISED_MAX_TOKENS:,}-token dev pass reserves "
            f"{_usd(row['reserve_per_repeat_usd'])} against {_usd(row['pre_f4_room_usd'])}. The memo lists this "
            "deviation from the truncation rule; the pre-F4 limit caused it.")
    lines += [
        "- **Opus on held-out:** " + " ".join(p["reductions"] or ["kept."]) + " It is reported from dev only.",
        "- **Each model's held-out configuration** is its complete dev iteration with the fewest weighted "
        "errors (" + ", ".join(f"{base}: `{name}`" for base, name in r["arm_configurations"].items())
        + "), the same completeness rule the candidate selection uses.",
        "- **Hardest criterion:** "
        + (f"`{hard['criterion']}`" if hard["criterion"] else
           "tie between " + ", ".join(f"`{c}`" for c in hard["tied"]))
        + f" at pooled dev field accuracy {min(hard['pooled_field_accuracy'].values()):.4f}. The false-approval "
        "tie-break cannot separate them (no false approvals). It only selects the call for the Haiku effort "
        "variant, which did not run, so nothing depends on it and the effort comparison is not reported.",
        f"- **Seeds:** {r['selection_seed']} for selection intervals, sizing simulation and the held-out draw, "
        "fixed before any Stage B number was computed (build log, 17:01 entry).",
        "- **Local 8B pin:** " + (
            f"{pin['ollama_image']}, {pin['model_id']} ({pin['provenance']}). " if pin.get("ollama_image")
            else "not recorded. ")
        + "No unmerged-draft code is used (`adapters/wardgate/spec.md`). The held-out runner reads the pin "
        "again at run time and stops if it differs.",
        "- **Held-out rendering:** after G5, `analysis/run_heldout.py render` materializes the held-out split "
        "only (not reserve) without rewriting the manifest. The rendering code is unchanged since `f1e33b0`, "
        "which produced v1 dev (`3b50857` changed only the audit exporter). If any file differs from the "
        "sealed hashes below, F4 stops.",
        f"- **Submission order:** `{r['candidate']}` repeats 1 to {REPEATS} first, then the other paid arms, "
        "one batch in flight at a time; the runner enforces both. Expected remaining after F4: "
        f"{_usd(path['expected_remaining_usd'])}. Worst case, with every batch charging its full reserve, the "
        f"ledger would refuse {path['worst_case_first_refused'] or 'nothing'}; that needs each earlier "
        f"`{r['candidate']}` repeat to cost over "
        f"{_usd(path['candidate_last_repeat_fits_if_each_earlier_repeat_costs_at_most_usd'])} against "
        f"{_usd(p['dev_batch_cost_per_case_usd'][r['candidate']] * p['heldout_requests_per_batch'])} measured. "
        "A refused repeat makes the arm \"not run: ceiling reached\".",
        "- **Held reservations:** "
        + ("; ".join(f"{h['reserved_usd']} USD ({h['kind']}, {h['state']})" for h in r["ledger"]["held_reservations"])
           or "none")
        + ". Counted against the ceiling until settled with evidence; it does not block batch submission.",
        "",
    ]
    return lines


def render_addendum(r: dict[str, Any]) -> str:
    """Markdown for the addendum. Every number comes from ``r``."""
    s, p, o, led = r["sizing"], r["projection"], r["opus"], r["ledger"]
    frozen = bool(r["approval"])
    banner = [f"> **{r['label_status']}**", ""] if r["label_gate"] == "WAIVED" else [
        f"> **Label gate (G4): {r['label_gate']}. {r['label_status']}.**", ""]
    lines = [
        f"# Stage B addendum{'' if frozen else ': approval checkpoint (DRAFT, not committed)'}", "", *banner,
        f"**Status:** {r['status']}. Generated by `analysis/stage_b.py` from the v1 dev artifacts, the "
        "committed fixture manifest and the spend ledger (read-only). No held-out or reserve case was "
        "rendered, opened or run to produce it. "
        + ("" if frozen else "Held-out inference waits for Tomiwa's go-ahead and the commit of the frozen "
           "version of this file (G5)."), "",
        *_approval_section(r), *_settled_section(r),
        "## Spend", "",
        f"Ledger: settled {_usd(led['spent_usd'])}, held {_usd(led['held_usd'])}, remaining "
        f"{_usd(led['remaining_usd'])} under the $10.00 ceiling. Projection = K_run × "
        f"{r['cases_per_template']['heldout']} cases × {REPEATS} runs × measured dev batch cost per case. "
        "A batch's reserve is the harness's bound from each request's UTF-8 length and `max_tokens`; "
        f"recomputed from dev inputs it matches {r['reserve_formula_check']['matched']} of "
        f"{r['reserve_formula_check']['batches']} recorded batch reservations exactly. Held-out notes are "
        "unread, so their reserves are estimated from dev and fixed by the ledger at submission.", "",
        "| Paid arm | Dev batch cost per case | Projected | Reserve per repeat (dev-based estimate) |",
        "|---|---|---|---|",
    ]
    per_template = r["cases_per_template"]["heldout"] * REPEATS
    for arm in p["paid_arms"]:
        cost, reserve = p["dev_batch_cost_per_case_usd"][arm], p["reserve_per_repeat_usd"][arm]
        lines.append(
            f"| `{arm}` | {_usd(cost)} | {_usd(cost * per_template * s['k_run'])} | "
            f"{_usd(reserve['heldout_batch_estimate_usd'])} ({_usd(reserve['heldout_batch_at_dev_max_usd'])} "
            "at the longest dev note) |")
    run = "uv run --locked python -m"
    held = f"{run} analysis.run_heldout"
    lines += [
        "", f"Total {_usd(p['projected_usd'])}; with the 1.25 planning margin "
        f"{_usd(p['projected_with_margin_usd'])}: **{p['status']}**. Local 8B and regex cost no API spend.",
        "", "## After approval: commands", "",
        *([f"- Option A only, per missing repeat N: `{run} analysis.run_dev haiku submit --variant cap-3072 "
           "--repeat N`, then the same with `collect` until it prints a score. Log spend after each batch."]
          if "haiku-cap-3072" in r["completion_option"] else []),
        f"- Freeze: rerun `{run} analysis.stage_b` with the same arguments plus `--approval \"<Tomiwa's words>\"` "
        "and commit `reports/stage_b/stage_b.json` with `docs/stage-b-addendum.md`. That commit is G5.",
        f"- Render: `{held} render --stage-b-commit <G5 SHA>`.",
        f"- Paid arms, one batch at a time: `{held} submit {r['candidate']} --repeat N --stage-b-commit <G5 SHA>`, "
        "then `collect` with the same arguments, for N = 1 to 3; then the other paid arms. Log spend after each.",
        f"- Free arms: `{held} scored local --repeat N --stage-b-commit <G5 SHA>` for N = 1 to 3, and "
        f"`{held} scored regex --stage-b-commit <G5 SHA>`.",
        f"- Analyze and write the memo: `{held} analyze --stage-b-commit <G5 SHA>`, then "
        f"`{run} analysis.memo .polaris/f4/summary.json reports/f4`.",
        "", "## Values required by the pre-registration", "",
        "| Item | Value |", "|---|---|",
        f"| Stage A freeze commit | v1 `{r['stage_a']['v1_freeze_commit']}`; v2 (Amendment 1) "
        f"`{r['stage_a']['v2_amendment_commit']}` |",
        f"| Human label audit | Failed: {r['human_audit']['case_count']} dev cases, kappa "
        f"{r['human_audit']['cohens_kappa']} against threshold {r['human_audit']['threshold']}, packet "
        f"`{r['human_audit']['packet_sha256'][:12]}`, fixture wardgate-synthetic-v1, 2026-12-19. Auditor role: "
        "project owner with no domain knowledge; not fully blind (AI policy summary after the first label). "
        f"G4 waived, not passed. Result file SHA-256 `{r['human_audit_result_sha256']}`; the held-out runner "
        "refuses a different file. |",
        f"| Local 8B dev weighted errors per 100 | {r['local_dev_weighted_errors_per_100']:.4f} |",
        f"| Minimum lift D (25% of the above) | {r['minimum_lift_D_per_100']:.4f} per 100 |",
        f"| s and s_up (template-level, candidate vs local) | {s['s']:.4f} and {s['s_up']:.4f} |",
        f"| π̂ (dev templates with a candidate false approval) | {s['pi_hat']:.4f} |",
        f"| K_lift (formula K {s['formula_k']}; simulated power {s['power_trace']}) | {s['k_lift']} |",
        f"| K_FA | {s['k_fa'] if s['k_fa'] is not None else 'unattainable'} |",
        f"| K_min, K_pool | {s['k_min']}, {s['k_pool']} ({s['k_pool_per_pathway']}) |",
        f"| K_target, K_afford, K_run | {s['k_target']}, {s['k_afford']}, {s['k_run']} ({s['k_run_per_pathway']}) |",
        f"| Binding cap | {', '.join(s['binding_caps']) or 'none: K_min decides'} |",
        f"| Smallest detectable lift at K_run | {s['smallest_detectable_lift_per_100']:.4f} per 100 |",
        f"| Smallest false-approval margin with zero events at K_run | {s['smallest_false_approval_margin']:.4f}"
        f" (the 0.02 margin needs {s['k_fa']} templates; the pool has {s['k_pool']}) |",
        f"| Held-out template draw seed | {r['heldout_draw']['seed']} |",
        f"| Opus | K_opus,req {o.get('k_opus_req')}, K_opus {o.get('k_opus')} (dev used "
        f"{o.get('dev_repeats_used')} of {REPEATS} repeats); "
        + (f"half-width {o['half_width_per_100']:.4f} per 100 against D |" if o.get("k_opus")
           else "not scored on held-out: budget |"),
        f"| Selected candidate | `{r['candidate']}` (trace below, seed {r['selection_seed']}) |",
        f"| Held-out configurations | {', '.join(f'`{a}`' for a in r['heldout_configurations'])} |",
        f"| k for the secondary family | {r['secondary_family_k']} |",
        f"| Cases per template, dev and held-out | {r['cases_per_template']['dev']} and "
        f"{r['cases_per_template']['heldout']} |",
        f"| Price snapshot date | {r['price_snapshot_date']} |",
        "", "## Candidate selection trace", "",
        "| Configuration | Dev repeats | Weighted errors per 100 | Standard cost per 1,000 | p95 s | "
        "Truncation | Paired interval vs candidate | Result |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for name, row in r["selection_trace"].items():
        errors = row["dev_weighted_errors_per_100"]
        interval = row.get("paired_vs_candidate_per_100")
        lines.append(
            f"| `{name}` | {row['complete_repeats']} of {row['expected_repeats']} | "
            f"{'n/a' if errors is None else f'{errors:.4f}'} | {_usd(row['standard_cost_per_1000'])} | "
            f"{row['p95_seconds']:.2f} | {row['truncation_rate']:.1%} | "
            f"{'n/a' if interval is None else f'{interval[0]:.2f} to {interval[1]:.2f}'} | {row['selection']} |"
        )
    lines += ["", "## Frozen configurations", ""]
    lines += [f"- `{name}`: `{row['sha256']}`, {json.dumps(row['config'], sort_keys=True)}"
              for name, row in r["frozen_configurations"].items()]
    pin = r["local_pin"]
    lines += [
        f"- Local 8B: {json.dumps(pin['config'], sort_keys=True)}, harness `{pin['harness_commit']}`; "
        + (f"Ollama image {pin['ollama_image']}, model {pin['model_id']}." if pin.get("ollama_image")
           else "Ollama image and model id: not recorded.")
        + " Unmerged-draft commit used: none.",
        "", "## Held-out template draw (ids only, from the sealed registry)", "",
    ]
    lines += [f"- {pathway}: {', '.join(ids)}" for pathway, ids in r["heldout_draw"]["templates"].items()]
    coverage = r["draw_coverage"]
    lines += ["", "Coverage check (templates per scoring class; at least 2 required): " + "; ".join(
        f"{pathway} " + ", ".join(f"{label} {n}" for label, n in row.items())
        for pathway, row in coverage["templates_per_class"].items()
    ) + f". {'Met' if coverage['meets_two_per_class'] else 'NOT MET'}."]
    lines += ["", "## Fixture hashes (manifest)", ""]
    for split, files in r["fixture_hashes"].items():
        lines.append(f"- {split}: " + ", ".join(f"{name} `{digest}`" for name, digest in sorted(files.items())))
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--g4-waiver-commit", help="Full SHA of the commit that adds Amendment 1")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--ollama-image", help="Observed image reference of the local Ollama server")
    parser.add_argument("--model-id", help="Observed `ollama list` id of the local model")
    parser.add_argument("--observed-note", default="observed after the dev runs, not recorded at run time")
    parser.add_argument("--approval", help="Tomiwa's recorded approval, verbatim; marks the addendum FROZEN")
    parser.add_argument("--chosen-option", help="The option the approval applies, with its consequences")
    args = parser.parse_args()
    observed = (
        {"ollama_image": args.ollama_image, "model_id": args.model_id, "provenance": args.observed_note}
        if args.ollama_image and args.model_id else None
    )
    result = json.loads(json.dumps(
        compute(args.g4_waiver_commit, observed, args.approval, args.chosen_option), default=str))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.markdown:
        args.markdown.write_text(render_addendum(result), encoding="utf-8")


if __name__ == "__main__":
    main()
