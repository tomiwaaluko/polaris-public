"""CLI entrypoint for the sealed WardGate grader."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from grader.calibration import evaluate_audit_gate, verify_decoys
from grader.scorer import derive_oracle_records, score_pass


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _write_json(path: Path | None, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(text, end="")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dec = sub.add_parser("verify-decoys", help="Verify grader against decoy calibration set")
    p_dec.add_argument("--decoys", type=Path, default=Path("grader/decoys/decoys.jsonl"))
    p_dec.add_argument("--out", type=Path, default=None)

    p_ora = sub.add_parser("derive-oracle", help="Derive oracle labels from seeded facts.jsonl")
    p_ora.add_argument("--facts", type=Path, required=True)
    p_ora.add_argument("--out", type=Path, required=True)

    p_score = sub.add_parser("score", help="Score runner response envelopes against inputs and facts")
    p_score.add_argument("--inputs", type=Path, required=True)
    p_score.add_argument("--facts", type=Path, required=True)
    p_score.add_argument("--envelopes", type=Path, required=True)
    p_score.add_argument("--out", type=Path, default=None)

    p_kap = sub.add_parser("kappa", help="Compute Cohen's kappa for a completed human audit JSONL")
    p_kap.add_argument("--oracle", type=Path, required=True)
    p_kap.add_argument("--human-audit", type=Path, required=True)
    p_kap.add_argument("--min-cases", type=int, default=30)
    p_kap.add_argument("--threshold", type=float, default=0.8)

    args = parser.parse_args(argv)
    if args.cmd == "verify-decoys":
        report = verify_decoys(args.decoys)
        _write_json(args.out, report)
        return 0 if report["status"] == "PASS" else 1

    if args.cmd == "derive-oracle":
        facts = _load_jsonl(args.facts)
        oracle = derive_oracle_records(facts)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            "\n".join(json.dumps(row, sort_keys=True) for row in oracle) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({"derived_count": len(oracle), "out": str(args.out)}))
        return 0

    if args.cmd == "score":
        calibration = verify_decoys(Path(__file__).resolve().parent / "decoys" / "decoys.jsonl")
        if calibration["status"] != "PASS":
            _write_json(args.out, {"status": "CANNOT-MEASURE", "reason": "Grader calibration failed"})
            return 1
        inputs = _load_jsonl(args.inputs)
        facts = _load_jsonl(args.facts)
        envelopes = _load_jsonl(args.envelopes)
        report = score_pass(inputs, facts, envelopes)
        _write_json(args.out, report)
        return 0 if report["status"] == "COMPLETE" else 1

    if args.cmd == "kappa":
        oracle_by_id = {row["case_id"]: row["expected_decision"] for row in _load_jsonl(args.oracle)}
        human_rows = _load_jsonl(args.human_audit)
        o_labels: list[str] = []
        h_labels: list[str] = []
        seen: set[str] = set()
        for row in human_rows:
            cid = row["case_id"]
            if cid not in oracle_by_id or cid in seen:
                print(f"ERROR: unknown or repeated audit case {cid}", file=sys.stderr)
                return 1
            if row.get("human_decision") is None:
                print(f"ERROR: human_decision missing for {cid}", file=sys.stderr)
                return 1
            o_labels.append(str(oracle_by_id[cid]))
            h_labels.append(str(row["human_decision"]))
            seen.add(cid)
        report = evaluate_audit_gate(
            o_labels, h_labels, min_cases=args.min_cases, threshold=args.threshold
        )
        _write_json(None, report)
        return 0 if report["passed"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
