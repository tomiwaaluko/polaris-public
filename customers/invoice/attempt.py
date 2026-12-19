"""Exercise the local runner with the unrelated synthetic invoice adapter."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from adapters.invoice import get_task_spec
from polaris_runner import EngagementSpec, LocalConfig, LocalOllamaBackend

FIXTURE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    inputs = (FIXTURE / "inputs.jsonl").read_bytes()
    cases = [json.loads(line) for line in inputs.splitlines()]
    task = get_task_spec()
    backend = LocalOllamaBackend(
        EngagementSpec(
            system_prompt=task["system_prompt"], output_schema=task["response_schema"],
            pathways=frozenset({"INVOICE"}), data_class="synthetic",
        ),
        LocalConfig(compose_file=str(args.compose.resolve()), seed=42),
    )
    backend.run_case({"case_id": "warmup", "pathway": "INVOICE", "note": "Synthetic technical warm-up."})
    outputs = [backend.run_case(case) for case in cases]
    oracle_bytes = (FIXTURE / "oracle.jsonl").read_bytes()
    oracle = {answer["case_id"]: answer for line in oracle_bytes.splitlines() if (answer := json.loads(line))}
    rows = [
        {
            "case_id": output["case_id"],
            "schema_valid": output["response"] is not None,
            "exact_match": output["response"] == oracle[output["case_id"]],
            "failure": output["failure"],
        }
        for output in outputs
    ]
    report = {
        "scope": "Synthetic invoice transport reuse attempt, not a confirmatory evaluation.",
        "inputs_sha256": hashlib.sha256(inputs.replace(b"\r\n", b"\n")).hexdigest(),
        "oracle_sha256": hashlib.sha256(oracle_bytes.replace(b"\r\n", b"\n")).hexdigest(),
        "arm": "local qwen3:8b-q4_K_M",
        "case_count": len(rows),
        "schema_valid": sum(row["schema_valid"] for row in rows),
        "exact_matches": sum(row["exact_match"] for row in rows),
        "rows": rows,
        "api_spend_usd": 0,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("case_count", "schema_valid", "exact_matches")}))


if __name__ == "__main__":
    main()
