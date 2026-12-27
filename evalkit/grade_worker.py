"""Isolated grader worker process.

This module is the ONLY place in ``evalkit`` that opens and parses ``oracle.jsonl``.
It is invoked as a separate subprocess (``python -I ...``) by ``evalkit.pipeline``,
writes ``scores.jsonl`` containing ``CaseScore`` dictionaries, and never prints
oracle labels to stdout or stderr.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from dataclasses import asdict, fields, is_dataclass
from pathlib import Path
from typing import Any


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped:
                rows.append(json.loads(stripped))
    return rows


def _index_by_case_id(rows: list[dict[str, Any]], label: str) -> dict[str, dict[str, Any]]:
    indexed: dict[str, dict[str, Any]] = {}
    for row in rows:
        cid = row.get("case_id")
        if not isinstance(cid, str) or not cid:
            msg = f"{label} entry missing string case_id"
            raise ValueError(msg)
        if cid in indexed:
            msg = f"duplicate case_id {cid!r} in {label}"
            raise ValueError(msg)
        indexed[cid] = row
    return indexed


def _to_score_dict(raw: object, case_score_cls: type[Any]) -> dict[str, Any]:
    expected_fields = {f.name for f in fields(case_score_cls)}
    if is_dataclass(raw) and not isinstance(raw, type):
        data = asdict(raw)
    elif isinstance(raw, Mapping):
        if set(raw.keys()) != expected_fields:
            missing = sorted(expected_fields - set(raw.keys()))
            extra = sorted(set(raw.keys()) - expected_fields)
            msg = f"scorer dict keys mismatch CaseScore (missing={missing}, extra={extra})"
            raise ValueError(msg)
        validated = case_score_cls(**raw)
        data = asdict(validated)
    else:
        msg = f"scorer returned unsupported type: {type(raw).__name__}"
        raise TypeError(msg)
    # Normalize detail mapping to a plain dict for JSON serialization.
    detail = data.get("detail")
    data["detail"] = dict(detail) if isinstance(detail, Mapping) else {}
    return data


def _write_jsonl_atomic(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    content = "".join(
        json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
        for row in rows
    )
    tmp.write_bytes(content.encode("utf-8"))
    tmp.replace(path)


def grade_file(
    *,
    workload_name: str,
    split_dir: Path,
    outputs_path: Path,
    out_path: Path,
    scorer_module: str | None = None,
) -> int:
    """Score every record in ``outputs_path`` against ``split_dir/oracle.jsonl``."""
    # Imported after main() inserts --root onto sys.path for `python -I`.
    from evalkit.registry import load_scorer  # noqa: PLC0415
    from evalkit.workload import CaseScore  # noqa: PLC0415

    scorer = load_scorer(workload_name, module_path_override=scorer_module)
    cases = _index_by_case_id(_read_jsonl(split_dir / "cases.jsonl"), "cases.jsonl")
    oracles = _index_by_case_id(_read_jsonl(split_dir / "oracle.jsonl"), "oracle.jsonl")
    outputs = _read_jsonl(outputs_path)

    scores: list[dict[str, Any]] = []
    for output in outputs:
        case_id = output.get("case_id")
        arm = output.get("arm")
        if case_id not in cases:
            msg = f"output references unknown case_id {case_id!r}"
            raise ValueError(msg)
        if case_id not in oracles:
            msg = f"missing oracle record for case_id {case_id!r}"
            raise ValueError(msg)
        try:
            raw_score = scorer.score(cases[case_id], output, oracles[case_id])
            score_dict = _to_score_dict(raw_score, CaseScore)
        except Exception as exc:  # noqa: BLE001 - never leak oracle data in tracebacks
            msg = f"scorer failed for arm={arm!r} case_id={case_id!r}: {type(exc).__name__}"
            raise RuntimeError(msg) from None
        if score_dict["case_id"] != case_id or score_dict["arm"] != arm:
            msg = f"scorer identity mismatch for arm={arm!r} case_id={case_id!r}"
            raise ValueError(msg)
        scores.append(score_dict)

    _write_jsonl_atomic(out_path, scores)
    return len(scores)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Isolated Polaris grader worker.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root for sys.path")
    parser.add_argument("--workload", required=True, help="Registered workload name")
    parser.add_argument("--split-dir", type=Path, required=True, help="Split directory path")
    parser.add_argument("--outputs", type=Path, required=True, help="Path to outputs.jsonl")
    parser.add_argument("--out", type=Path, required=True, help="Destination scores.jsonl path")
    parser.add_argument(
        "--scorer-module",
        default=None,
        help="Optional explicit scorer module path (for test workloads)",
    )
    args = parser.parse_args(argv)

    if args.root is not None:
        root_str = str(args.root.resolve())
        if root_str not in sys.path:
            sys.path.insert(0, root_str)

    try:
        count = grade_file(
            workload_name=args.workload,
            split_dir=args.split_dir,
            outputs_path=args.outputs,
            out_path=args.out,
            scorer_module=args.scorer_module,
        )
    except Exception as exc:  # noqa: BLE001 - report redacted error type only, never labels
        sys.stderr.write(
            json.dumps({"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}) + "\n"
        )
        return 1

    sys.stdout.write(json.dumps({"ok": True, "worker_pid": os.getpid(), "scored": count}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
