"""Run the synthetic invoice cases through the kit's transport, local arm only.

It reads only the inputs file and writes one envelope per case; grading happens on the
customer side, so the answers never reach this module or a model request.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from adapters.invoice import get_task_spec
from polaris_runner import EngagementSpec, LocalConfig, LocalOllamaBackend

PATHWAY = "INVOICE"


def engagement() -> EngagementSpec:
    task = get_task_spec()
    return EngagementSpec(
        system_prompt=task["system_prompt"], output_schema=task["response_schema"],
        pathways=frozenset({PATHWAY}), data_class="synthetic",
    )


def run_cases(backend: Any, cases: list[dict]) -> list[dict]:  # noqa: ANN401 - any kit Backend
    backend.run_case({"case_id": "warmup", "pathway": PATHWAY, "note": "Synthetic technical warm-up."})
    return [backend.run_case(case) for case in cases]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--compose", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.inputs.read_text(encoding="utf-8").splitlines() if line.strip()]
    backend = LocalOllamaBackend(engagement(), LocalConfig(compose_file=str(args.compose.resolve()), seed=42))
    envelopes = run_cases(backend, cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(envelopes, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"cases": len(envelopes), "failures": sum(e["failure"] is not None for e in envelopes)}))


if __name__ == "__main__":
    main()
