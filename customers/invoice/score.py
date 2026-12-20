"""Grade invoice envelopes against the hand-written answers: schema validity and exact match per case."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

FIXTURE = Path(__file__).resolve().parent


def _rows(data: bytes) -> list[dict]:
    return [json.loads(line) for line in data.splitlines() if line.strip()]


def grade(envelopes: list[dict], answers: list[dict]) -> dict[str, Any]:
    """One row per answer; a response missing for any case, or an extra one, is refused."""
    by_case = {e["case_id"]: e for e in envelopes if e["case_id"] != "warmup"}
    expected = {a["case_id"]: a for a in answers}
    if by_case.keys() != expected.keys():
        raise ValueError("Envelopes and answers must cover exactly the same case IDs")
    rows = [
        {"case_id": case_id, "schema_valid": by_case[case_id]["response"] is not None,
         "exact_match": by_case[case_id]["response"] == expected[case_id],
         "failure": by_case[case_id]["failure"]}
        for case_id in sorted(expected)
    ]
    return {"case_count": len(rows), "schema_valid": sum(r["schema_valid"] for r in rows),
            "exact_matches": sum(r["exact_match"] for r in rows), "rows": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--envelopes", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=FIXTURE / "result.json")
    args = parser.parse_args()
    inputs, answers = (FIXTURE / "inputs.jsonl").read_bytes(), (FIXTURE / "oracle.jsonl").read_bytes()
    graded = grade(json.loads(args.envelopes.read_text(encoding="utf-8")), _rows(answers))
    report = {
        "scope": "Synthetic invoice transport reuse attempt on the F4 base, not a confirmatory evaluation.",
        "preregistration": "prereg-2026-12-19-invoice-reuse-v2",
        "inputs_sha256": hashlib.sha256(inputs.replace(b"\r\n", b"\n")).hexdigest(),
        "oracle_sha256": hashlib.sha256(answers.replace(b"\r\n", b"\n")).hexdigest(),
        "harness_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=FIXTURE, text=True).strip(),
        "arm": "local qwen3:8b-q4_K_M, seed 42",
        "api_spend_usd": 0,
        **graded,
    }
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("case_count", "schema_valid", "exact_matches")}))


if __name__ == "__main__":
    main()
