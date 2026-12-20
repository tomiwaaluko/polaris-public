"""F5 reuse check: every path changed since the F4 base sits in the invoice folders or is a declared exception.

Declared exceptions and kit-code changes are reported with their changed-line counts.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

CONFIG = Path(__file__).with_name("reuse_exceptions.json")


def classify(numstat: list[tuple[int, int, str]], config: dict[str, Any]) -> dict[str, Any]:
    allowed, exceptions = tuple(config["allowed_prefixes"]), config["exceptions"]
    inside, declared, undeclared = [], {}, []
    for added, deleted, path in numstat:
        if path.startswith(allowed):
            inside.append(path)
        elif path in exceptions:
            declared[path] = {"lines_changed": added + deleted, "reason": exceptions[path]}
        else:
            undeclared.append({"path": path, "lines_changed": added + deleted})
    outside = [(path, row["lines_changed"]) for path, row in declared.items()]
    outside += [(row["path"], row["lines_changed"]) for row in undeclared]
    return {
        "passed": not undeclared,
        "paths_inside_customer_folders": len(inside),
        "declared_exceptions": declared,
        "undeclared_paths": undeclared,
        "lines_changed_outside_customer_folders": sum(n for _, n in outside),
        "kit_code_lines_changed": sum(n for path, n in outside if path.endswith(".py")),
    }


def numstat(base: str, head: str) -> list[tuple[int, int, str]]:
    out = subprocess.run(["git", "diff", "--numstat", f"{base}..{head}"], check=True,
                         capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        added, deleted, path = line.split("\t", 2)
        rows.append((int(added) if added != "-" else 0, int(deleted) if deleted != "-" else 0, path))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", help="Defaults to the F4 base recorded in reuse_exceptions.json")
    parser.add_argument("--head", default="HEAD")
    args = parser.parse_args()
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    base = args.base or config["f4_base"]
    if subprocess.run(["git", "merge-base", "--is-ancestor", base, args.head]).returncode:
        sys.exit(f"The F4 base {base} is not an ancestor of {args.head}")
    result = {"base": base, "head": args.head, **classify(numstat(base, args.head), config)}
    print(json.dumps(result, indent=2, sort_keys=True))
    if not result["passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
