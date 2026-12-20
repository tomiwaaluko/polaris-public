import hashlib
import json
from types import SimpleNamespace

import pytest

from analysis import run_heldout as rh
from analysis import stage_b
from analysis.confirmatory import AMENDMENT_HEADING, G4_WAIVED_LABEL, PREREG_V2_ID, WAIVED_AUDIT
from analysis.memo import decision
from analysis.paired import compare

COMMIT = "a" * 40
WAIVER = "b" * 40
AUDIT = {**WAIVED_AUDIT, "case_count": 30, "threshold": 0.8}
APPROVAL = "Option B approved on 2026-12-20"
SONNET = {"cache": "5m", "effort": "low", "input_token_bound": None, "max_tokens": 1024,
          "model": "claude-sonnet-5-5", "thinking": "adaptive", "timeout_s": 120.0}


def prereg_read(commit: str) -> str:
    return f"{AMENDMENT_HEADING}\n{PREREG_V2_ID}\n{G4_WAIVED_LABEL}" if commit == WAIVER else "no amendment"


def make_record(**overrides) -> dict:
    return {
        "status": stage_b.FROZEN_STATUS, "approval": APPROVAL,
        "label_gate": "WAIVED", "human_audit_passed": False, "label_status": G4_WAIVED_LABEL,
        "g4_waiver_commit": WAIVER, "stage_a": {"v1_freeze_commit": "cc67a2d"},
        "candidate": "sonnet", "heldout_configurations": ["sonnet", "haiku", "local", "regex"],
        "minimum_lift_D_per_100": 121.5, "minimum_lift_D_sensitivity_per_100": {"20_5_1": 120.0, "5_5_1": 125.0},
        "frozen_configurations": {"sonnet": {"config": SONNET, "sha256": "unused"}},
        "selection_trace": {"sonnet": {"p95_seconds": 7.68}},
        "sizing": {"smallest_detectable_lift_per_100": 41.2}, "secondary_family_k": 5,
        "heldout_draw": {"templates": {"P0": ["T-00", "T-01"], "P1": ["T-02"]}},
        "cases_per_template": {"heldout": 2},
        **overrides,
    }


def committed(record: dict, addendum: str | None = None):
    files = {rh.RECORD: json.dumps(record),
             rh.ADDENDUM: addendum if addendum is not None else f"{record['status']}\nTomiwa: {record['approval']}"}
    return lambda commit, path: files[path]


def test_g5_accepts_only_a_committed_frozen_addendum_with_a_verified_waiver(tmp_path):
    audit = tmp_path / "audit.json"
    audit.write_bytes(json.dumps(AUDIT).encode())
    digest = hashlib.sha256(audit.read_bytes()).hexdigest()
    record = make_record(human_audit_result_sha256=digest)

    def verify(commit, rec, addendum=None):
        return rh.verify_stage_b(commit, read=committed(rec, addendum), prereg_read=prereg_read, audit_path=audit)

    assert verify(COMMIT, record) == record
    with pytest.raises(ValueError, match="40-character"):
        verify("abc123", record)
    with pytest.raises(ValueError, match="not an approved freeze"):
        verify(COMMIT, make_record(status=stage_b.DRAFT_STATUS, approval=None))
    with pytest.raises(ValueError, match="does not match"):
        verify(COMMIT, record, "stale text")
    with pytest.raises(ValueError, match="neither passed nor waived"):
        verify(COMMIT, make_record(g4_waiver_commit="c" * 40, human_audit_result_sha256=digest))
    audit.write_bytes(json.dumps({**AUDIT, "note": "edited"}).encode())
    with pytest.raises(ValueError, match="audit result file differs"):
        verify(COMMIT, record)


def test_guard_covers_every_path_a_held_out_action_executes():
    assert {"analysis", "polaris_runner", "pyproject.toml", "uv.lock", "grader", "adapters",
            "customers/wardgate"} <= set(rh.TRACKED_CLEAN)
    assert {"analysis", "polaris_runner"} <= set(rh.NO_UNTRACKED)


def test_only_drawn_templates_run_and_each_needs_its_full_case_count():
    clusters = [{"case_id": f"ho-{t}-{c}", "generating_unit_id": f"T-0{t}"} for t in range(4) for c in range(2)]
    inputs = [{"case_id": row["case_id"], "pathway": "P", "note": "n"} for row in clusters]
    chosen = rh.drawn_cases(make_record(), inputs, clusters)
    assert [row["case_id"] for row in chosen] == [f"ho-{t}-{c}" for t in range(3) for c in range(2)]
    with pytest.raises(ValueError, match="every drawn template"):
        rh.drawn_cases(make_record(), inputs[1:], clusters)


def test_one_batch_in_flight_and_candidate_repeats_first(tmp_path):
    def ledger(*rows):
        return SimpleNamespace(reservations=lambda: [SimpleNamespace(kind=k, state=s) for k, s in rows])

    record = make_record()
    rh.check_order("sonnet", record, ledger(("sync", "reserved"), ("batch", "settled")), tmp_path)
    with pytest.raises(ValueError, match="holds a reservation"):
        rh.check_order("sonnet", record, ledger(("batch", "submitted")), tmp_path)
    with pytest.raises(ValueError, match="all 3 sonnet repeats"):
        rh.check_order("haiku", record, ledger(), tmp_path)
    for n in (1, 2, 3):
        (tmp_path / "sonnet" / f"repeat-{n}").mkdir(parents=True)
        (tmp_path / "sonnet" / f"repeat-{n}" / "envelopes.json").write_text("[]")
    rh.check_order("haiku", record, ledger(), tmp_path)


def test_local_pin_is_read_at_run_time_and_must_match():
    outputs = {"ps": "abc\n", "inspect": "ollama/ollama:0.40.21@sha256:80\n",
               "exec": "NAME ID SIZE MODIFIED\nqwen3:8b-q4_K_M 500a1f067a9f 5.2 GB 9 days ago\n"}

    def run(command, **_):
        key = "ps" if "ps" in command else "inspect" if "inspect" in command else "exec"
        return SimpleNamespace(stdout=outputs[key])

    config = {"compose_file": "C:/compose.yml", "service": "ollama", "model": "qwen3:8b-q4_K_M"}
    observed = rh.observe_local_pin(config, run=run)
    assert observed == {"ollama_image": "ollama/ollama:0.40.21@sha256:80", "model_list_id": "500a1f067a9f"}
    pin = {"ollama_image": "ollama/ollama:0.40.21@sha256:80", "model_id": "qwen3:8b-q4_K_M, ollama list id 500a1f067a9f"}
    rh.check_local_pin(pin, observed)
    with pytest.raises(ValueError, match="differs from the Stage B pin"):
        rh.check_local_pin({**pin, "ollama_image": "ollama/ollama:0.41.0"}, observed)


def scored(weight: int, status: str = "COMPLETE") -> dict:
    usage = {"model": "claude-sonnet-5-5", "input_tokens": 1000, "output_tokens": 500, "inference_geo": "global",
             "cache_creation_5m_input_tokens": 0, "cache_creation_1h_input_tokens": 0, "cache_read_input_tokens": 0}
    return {
        "status": status, "weighted_error_per_100": 100 * weight,
        "grades": [
            {"case_id": f"ho-{t:02d}-{c}", "generating_unit_id": f"T-{t:02d}", "stratum": f"P{t % 3}",
             "expected_decision": "ESCALATE", "weighted_error": weight, "error_category": "correct",
             "sensitivity_weights": {"20_5_1": weight, "5_5_1": weight}, "usage": usage}
            for t in range(30) for c in range(4)
        ],
    }


def test_held_out_metrics_stay_sealed_until_every_repeat_and_then_feed_the_memo(monkeypatch):
    monkeypatch.setattr(rh, "SEED", 1)
    record = make_record()
    passes = {"sonnet": [scored(1)] * 3, "haiku": [scored(5)] * 3, "local": [scored(5)] * 3, "regex": [scored(3)]}
    with pytest.raises(ValueError, match="stay sealed"):
        rh.summarize(record, {**passes, "haiku": passes["haiku"][:2]}, stage_b_commit=COMMIT, fixture_sha256="f")
    summary = rh.summarize(record, passes, stage_b_commit=COMMIT, fixture_sha256="f")
    assert summary["heldout_status"] == "COMPLETE"
    assert summary["primary_comparison"]["lift_per_100"] == pytest.approx(400)
    assert summary["standard_cost_per_1000"] == pytest.approx(7.0)
    assert len(summary["measurements"]["secondary_family"]["comparisons"]) == 5
    assert summary["measurements"]["decision_flips_under_weights"] == []
    outcome, recommendation, _ = decision(summary, verify_commit=lambda commit: commit == WAIVER)
    assert outcome == "BACKSTOP NOT ESTABLISHED"
    assert "Do not pilot" in recommendation
    failed = {**scored(1, "CANNOT-MEASURE"), "reason": "unresolved infrastructure failures (9/120) exceed 2%"}
    broken = rh.summarize(record, {**passes, "sonnet": [failed] * 3},
                          stage_b_commit=COMMIT, fixture_sha256="f")
    assert broken["heldout_status"] == "CANNOT-MEASURE"
    assert broken["reason"] == "sonnet: unresolved infrastructure failures (9/120) exceed 2%"


def test_only_the_drawn_cases_fact_records_reach_the_scorer():
    cases = [{"case_id": "ho-1"}, {"case_id": "ho-2"}]
    facts = [{"case_id": f"ho-{n}"} for n in range(1, 5)]
    assert rh.matching_facts(cases, facts) == facts[:2]
    with pytest.raises(ValueError, match="exactly one fact record"):
        rh.matching_facts(cases, facts[1:])


def test_runner_and_stage_b_hash_a_frozen_configuration_the_same_way():
    spec = rh.engagement()
    manifest = {"config": SONNET, "prompt_sha256": spec.prompt_sha256, "schema_sha256": spec.schema_sha256}
    digest = stage_b._config_hash(manifest)
    assert rh.config_hash(SONNET, spec) == digest
    record = make_record(frozen_configurations={"sonnet": {"config": SONNET, "sha256": digest}},
                         heldout_configurations=["sonnet", "local", "regex"],
                         local_pin={"config": {"compose_file": "C:/x"}})
    assert rh.arms(record, spec)["sonnet"]["repeats"] == 3
    changed = {"sonnet": {"config": {**SONNET, "max_tokens": 3072}, "sha256": digest}}
    with pytest.raises(ValueError, match="differs from Stage B"):
        rh.arms(make_record(frozen_configurations=changed, heldout_configurations=["sonnet"]), spec)


def test_bonferroni_alpha_widens_only_the_lift_interval():
    noisy = scored(2)
    for i, row in enumerate(noisy["grades"]):
        row["weighted_error"] = i % 7
    default = compare([scored(2)], [noisy], seed=1, resamples=500)
    assert compare([scored(2)], [noisy], seed=1, resamples=500, alpha=0.05) == default
    narrow, wide = default["lift_interval_per_100"], compare(
        [scored(2)], [noisy], seed=1, resamples=500, alpha=0.01)["lift_interval_per_100"]
    assert wide[0] <= narrow[0] and wide[1] >= narrow[1]
