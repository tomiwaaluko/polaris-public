"""Apply a skill's schema and rules to one artifact."""

from __future__ import annotations

import json
import math
from itertools import islice
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, TypeChecker, validators
from jsonschema.exceptions import ValidationError

from polaris_skills.artifact import ArtifactError, normalize
from polaris_skills.rules import CHECKS, Issue

SKILLS_DIR = Path(__file__).resolve().parents[1] / ".claude" / "skills"
SKILL_NAMES = tuple(CHECKS)
RULES_KEYWORD = "x-polaris-rules"  # schema annotation: failed keyword -> issue code
MAX_ISSUES = 50
MAX_MESSAGE_CHARS = 300


def _is_integer(_checker: TypeChecker, value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(_checker: TypeChecker, value: object) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


# EvalPlan rejects 48.0 where it wants 48, while JSON Schema accepts it; match EvalPlan.
StrictValidator = validators.extend(
    Draft202012Validator,
    type_checker=Draft202012Validator.TYPE_CHECKER.redefine_many(
        {"integer": _is_integer, "number": _is_number}
    ),
)


def load_schema(skill_name: str, skills_dir: Path = SKILLS_DIR) -> dict[str, Any]:
    if skill_name not in CHECKS:
        msg = f"unknown skill {skill_name!r}; expected one of {list(SKILL_NAMES)}"
        raise ValueError(msg)
    return json.loads((skills_dir / skill_name / "schema.json").read_text(encoding="utf-8"))


def find_issues(skill_name: str, artifact: object, *, skills_dir: Path = SKILLS_DIR) -> list[Issue]:
    """Every broken rule, at most ``MAX_ISSUES``. Cross-field rules run on valid shapes only."""
    schema = load_schema(skill_name, skills_dir)
    try:
        data = normalize(artifact)
    except ArtifactError as exc:
        return [Issue(exc.code, "$", str(exc))]
    errors = StrictValidator(schema).iter_errors(data)
    issues = [_schema_issue(error) for error in islice(errors, MAX_ISSUES)]
    return issues or list(islice(CHECKS[skill_name](data), MAX_ISSUES))


def validate(skill_name: str, artifact: object, *, skills_dir: Path = SKILLS_DIR) -> list[str]:
    """Return one ``code at path: message`` line per broken rule; empty means valid.

    Raises ``ValueError`` for an unknown skill name, which is a caller bug.
    """
    return [format_issue(i) for i in find_issues(skill_name, artifact, skills_dir=skills_dir)]


def format_issue(issue: Issue) -> str:
    return f"{issue.code} at {printable(issue.path)}: {printable(issue.message)}"


def printable(text: str) -> str:
    """Clip and escape: messages can quote artifact text, which is untrusted."""
    clipped = text if len(text) <= MAX_MESSAGE_CHARS else text[:MAX_MESSAGE_CHARS] + "..."
    return "".join(ch if " " <= ch <= "~" else ascii(ch)[1:-1] for ch in clipped)


def _schema_issue(error: ValidationError) -> Issue:
    keyword = str(error.validator)
    schema = error.schema if isinstance(error.schema, dict) else {}
    path = "$" + "".join(
        f"[{part}]" if isinstance(part, int) else f".{part}" for part in error.absolute_path
    )
    # jsonschema's own messages quote the offending value, which may be case text.
    if keyword == "required":
        message = error.message
    elif keyword == "additionalProperties":
        extra = sorted(set(error.instance) - set(schema.get("properties", {})))
        message = f"unknown keys {extra}"
    else:
        message = f"must satisfy {keyword} {json.dumps(error.validator_value)}"
    return Issue(schema.get(RULES_KEYWORD, {}).get(keyword, f"schema-{keyword}"), path, message)
