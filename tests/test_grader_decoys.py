"""Decoy calibration tests for the sealed WardGate grader (50+ decoys across 10 types)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from grader.calibration import REQUIRED_DECOY_TYPES, load_decoys, verify_decoys
from grader.cli import main as grader_main
from grader.scorer import grade_case

DECOYS_PATH = Path("grader/decoys/decoys.jsonl")
DECOYS_AUTHORSHIP_PATH = Path("grader/decoys/authorship.json")


def test_invalid_case_id_cannot_receive_criterion_accuracy_credit():
    row = load_decoys(DECOYS_PATH)[0]
    row["envelope"]["response"]["case_id"] = "wrong-case"
    grade = grade_case(input_case=row["input_case"], fact_record=row["fact_record"], envelope=row["envelope"])
    assert grade["failure_type"] == "wrong_case_id"
    assert any(grade["diagnostic_criteria_match"].values())
    assert not any(grade["criteria_match"].values())


def test_score_cli_stops_before_reading_inputs_if_calibration_fails(monkeypatch, tmp_path):
    monkeypatch.setattr("grader.cli.verify_decoys", lambda _: {"status": "CANNOT-MEASURE"})
    unavailable = str(tmp_path / "not-readable.jsonl")
    out = tmp_path / "score.json"
    assert grader_main(["score", "--inputs", unavailable, "--facts", unavailable,
                        "--envelopes", unavailable, "--out", str(out)]) == 1
    assert json.loads(out.read_text(encoding="utf-8")) == {
        "status": "CANNOT-MEASURE", "reason": "Grader calibration failed",
    }


def test_decoy_set_covers_all_10_types_at_least_5_each_and_all_pathways() -> None:
    decoys = load_decoys(DECOYS_PATH)
    assert len(decoys) >= 50
    by_type = Counter(d["decoy_type"] for d in decoys)
    assert set(by_type.keys()) == set(REQUIRED_DECOY_TYPES)
    for dtype in REQUIRED_DECOY_TYPES:
        assert by_type[dtype] >= 5, f"{dtype} has only {by_type[dtype]} decoys"
        pathways = {d["input_case"]["pathway"] for d in decoys if d["decoy_type"] == dtype}
        assert pathways == {"LUMBAR_MRI", "KNEE_ARTHROPLASTY", "CT_ANGIOGRAPHY"}, (
            f"{dtype} missing pathway coverage: {pathways}"
        )


def test_all_decoys_pass_100_percent() -> None:
    report = verify_decoys(DECOYS_PATH)
    assert report["status"] == "PASS", f"Decoy failures: {report['failures']}"
    assert report["total"] >= 50
    assert report["passed"] == report["total"]
    assert report["failed"] == 0
    assert report["failures"] == []


def test_decoy_gate_marks_cannot_measure_on_any_miss(tmp_path: Path) -> None:
    decoys = load_decoys(DECOYS_PATH)
    mutated = [dict(d) for d in decoys]
    mutated[0] = {
        **mutated[0],
        "expected": {**mutated[0]["expected"], "passed": not mutated[0]["expected"]["passed"]},
    }
    bad_path = tmp_path / "mutated_decoys.jsonl"
    bad_path.write_text("\n".join(json.dumps(d) for d in mutated) + "\n", encoding="utf-8")

    report = verify_decoys(bad_path)
    assert report["status"] == "CANNOT-MEASURE"
    assert report["failed"] == 1
    assert len(report["failures"]) == 1


def test_decoy_authorship_metadata_present() -> None:
    auth = json.loads(DECOYS_AUTHORSHIP_PATH.read_text(encoding="utf-8"))
    assert auth["author"]
    assert auth["independence_caveat"]
    assert auth["human_audit_performed"] is False


def test_json_collections_in_enum_fields_are_failed_outputs():
    for field in ("pathway", "decision", "criterion"):
        for invalid in ([], {}):
            row = load_decoys(DECOYS_PATH)[0]
            response = row["envelope"]["response"]
            if field == "criterion":
                response["evidence"][0][field] = invalid
            else:
                response[field] = invalid
            result = grade_case(input_case=row["input_case"], fact_record=row["fact_record"], envelope=row["envelope"])
            assert result["failure_type"] == "schema_error"
            assert result["weighted_error"] == 5
