"""Contract tests for the WardGate adapter and deterministic regex baseline arm."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from adapters.wardgate import (
    ADAPTER_ID,
    build_user_prompt,
    get_response_schema,
    get_response_schema_hash,
    get_system_prompt,
    get_system_prompt_hash,
    get_task_spec,
    make_response_envelope,
    map_routing_to_decision,
    run_regex_case,
    run_regex_cases,
    validate_response_envelope,
    validate_wire_input,
)


def test_adapter_task_spec_and_hashes_are_stable() -> None:
    spec = get_task_spec()
    assert spec["adapter_id"] == ADAPTER_ID == "wardgate"
    assert spec["system_prompt"] == get_system_prompt()
    assert spec["system_prompt_sha256"] == get_system_prompt_hash()
    assert spec["response_schema"] == get_response_schema()
    assert spec["response_schema_sha256"] == get_response_schema_hash()
    assert len(spec["system_prompt_sha256"]) == 64
    assert len(spec["response_schema_sha256"]) == 64
    assert map_routing_to_decision("AUTO_STAGE") == "APPROVE"
    assert map_routing_to_decision("CLINICIAN_REVIEW") == "DENY"
    assert map_routing_to_decision("ABSTAIN_ESCALATE") == "ESCALATE"
    assert map_routing_to_decision("FAILED") == "FAILED"


def test_response_schema_is_strict_and_valid_json_schema() -> None:
    schema = get_response_schema()
    assert schema["type"] == "object"
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(schema["properties"].keys())
    assert schema["properties"]["criteria"]["additionalProperties"] is False
    assert set(schema["properties"]["criteria"]["required"]) == set(
        schema["properties"]["criteria"]["properties"].keys()
    )
    ev_item = schema["properties"]["evidence"]["items"]
    assert ev_item["additionalProperties"] is False
    assert set(ev_item["required"]) == set(ev_item["properties"].keys())
    # Keep Anthropic strict structured-outputs free of unsupported numeric/pattern keywords.
    dumped = json.dumps(schema)
    for unsupported in ('"minimum"', '"maximum"', '"minLength"', '"minItems"', '"pattern"'):
        assert unsupported not in dumped

    jsonschema = pytest.importorskip("jsonschema")
    jsonschema.Draft202012Validator.check_schema(schema)


def test_wire_input_and_envelope_validation() -> None:
    good_wire = {
        "case_id": "unit-001",
        "pathway": "LUMBAR_MRI",
        "note": "Order status: active. Scheduling priority: routine.",
    }
    assert validate_wire_input(good_wire) == []
    prompt = build_user_prompt(good_wire)
    assert "unit-001" in prompt
    assert "LUMBAR_MRI" in prompt
    assert "<note>" in prompt
    assert good_wire["note"] in prompt

    # Reject extra metadata keys such as labels or cluster IDs
    assert validate_wire_input({**good_wire, "expected_decision": "APPROVE"})
    assert validate_wire_input({**good_wire, "generating_unit_id": "T-LM-01"})
    assert validate_wire_input({"case_id": "unit-001", "pathway": "UNKNOWN", "note": "x"})

    env = make_response_envelope(
        case_id="unit-001",
        response={"case_id": "unit-001"},
        failure=None,
        latency_s=0.05,
        usage=None,
    )
    assert set(env.keys()) == {"case_id", "response", "failure", "latency_s", "usage"}
    assert validate_response_envelope(env) == []
    assert validate_response_envelope({**env, "extra": 1})
    assert validate_response_envelope({**env, "latency_s": -0.1})
    assert validate_response_envelope({**env, "response": "not-a-dict"})


def test_regex_baseline_is_deterministic_and_returns_valid_envelope_and_spans() -> None:
    cases = [
        {
            "case_id": "rx-lm-1",
            "pathway": "LUMBAR_MRI",
            "note": (
                "Outpatient note. Order status: active. Scheduling priority: routine. "
                "Documented persistent lumbar radiculopathy. "
                "Completed 8 weeks of physical therapy. No neurological red flag findings."
            ),
        },
        {
            "case_id": "rx-ka-1",
            "pathway": "KNEE_ARTHROPLASTY",
            "note": (
                "Consult note. Knee order status: cancelled. Ortho priority: routine. "
                "Confirmed severe knee osteoarthritis. X-ray shows KL grade 4 severity. "
                "Failed supervised PT and injections."
            ),
        },
        {
            "case_id": "rx-ct-1",
            "pathway": "CT_ANGIOGRAPHY",
            "note": (
                "Triage note. CTA order status: active. Scan urgency: urgent. "
                "Acute pleuritic chest pain concerning for pulmonary embolism. "
                "D-dimer negative at 0.14 mg/L."
            ),
        },
    ]

    run1 = run_regex_cases(cases)
    run2 = run_regex_cases(cases)
    assert len(run1) == len(run2) == 3

    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(get_response_schema())

    for wire, env1, env2 in zip(cases, run1, run2, strict=True):
        assert validate_response_envelope(env1) == []
        assert env1["case_id"] == wire["case_id"]
        assert env1["failure"] is None
        assert env1["usage"] is None
        assert isinstance(env1["latency_s"], float) and env1["latency_s"] >= 0.0
        # Deterministic payload across repeated runs (ignoring timing jitter).
        assert env1["response"] == env2["response"]

        resp = env1["response"]
        validator.validate(resp)
        assert resp["case_id"] == wire["case_id"]
        assert resp["pathway"] == wire["pathway"]
        # Every emitted span must slice note verbatim.
        note = wire["note"]
        for ev in resp["evidence"]:
            assert 0 <= ev["span_start"] < ev["span_end"] <= len(note)
            assert note[ev["span_start"] : ev["span_end"]] == ev["quote"]

    # Smoke-check basic single-case API on missing-info input
    sparse = run_regex_case(
        {"case_id": "rx-sparse", "pathway": "LUMBAR_MRI", "note": "Brief check-in note."}
    )
    assert validate_response_envelope(sparse) == []
    assert sparse["response"]["decision"] == "ABSTAIN_ESCALATE"


def test_regex_baseline_rejects_extra_wire_keys() -> None:
    with pytest.raises(ValueError):
        run_regex_case(
            {
                "case_id": "bad",
                "pathway": "LUMBAR_MRI",
                "note": "x",
                "facts": {},
            }
        )


def test_adapter_cli_runs_on_jsonl_without_grader(tmp_path: Path) -> None:
    from adapters.wardgate.regex_baseline import main as regex_main

    inputs_path = tmp_path / "inputs.jsonl"
    out_path = tmp_path / "envelopes.jsonl"
    inputs_path.write_text(
        json.dumps(
            {
                "case_id": "cli-1",
                "pathway": "CT_ANGIOGRAPHY",
                "note": "Order status: active. Priority: routine. Brief check.",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rc = regex_main(["--inputs", str(inputs_path), "--out", str(out_path)])
    assert rc == 0
    rows = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 1
    assert validate_response_envelope(rows[0]) == []
    assert rows[0]["case_id"] == "cli-1"
    assert rows[0]["response"]["pathway"] == "CT_ANGIOGRAPHY"
