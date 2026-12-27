"""``python -m polaris_skills``: validate one artifact or check every skill.

Exit codes: 0 valid, 1 a rule is broken, 2 the command could not run.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from polaris_skills.artifact import ArtifactError, load_artifact
from polaris_skills.lint import check_all
from polaris_skills.rules import Issue
from polaris_skills.validation import SKILL_NAMES, format_issue, printable, validate


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m polaris_skills")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("validate", help="validate one artifact file")
    one.add_argument("skill", choices=SKILL_NAMES)
    one.add_argument("file", type=Path)
    commands.add_parser("check-all", help="lint every skill, its schema and its examples")
    args = parser.parse_args(argv)

    if args.command == "check-all":
        problems = [printable(p) for p in check_all()]
        subject = f"{len(SKILL_NAMES)} skills"
    else:
        name = printable(str(args.file))
        subject = f"{args.skill} {name}"
        try:
            problems = validate(args.skill, load_artifact(args.file))
        except ArtifactError as exc:
            problems = [format_issue(Issue(exc.code, "$", str(exc)))]
        except OSError as exc:
            sys.stderr.write(f"cannot read {name}: {type(exc).__name__}\n")
            return 2
    verdict = "INVALID" if problems else "OK"
    sys.stdout.write("\n".join([*problems, f"{verdict} {subject}"]) + "\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
