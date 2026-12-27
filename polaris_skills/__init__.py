"""Deterministic validation of the artifacts the Polaris Claude Skills produce.

Each skill under ``.claude/skills/`` ships a strict JSON Schema. This package applies
that schema plus the cross-field rules a schema cannot express, and lints the skills
themselves. It depends only on the standard library and ``jsonschema``, and must never
import ``grader``, ``customers`` or any driver tier.
"""

from polaris_skills.artifact import MAX_ARTIFACT_BYTES, ArtifactError, load_artifact
from polaris_skills.lint import check_all
from polaris_skills.validation import SKILL_NAMES, Issue, find_issues, validate

__all__ = [
    "MAX_ARTIFACT_BYTES",
    "SKILL_NAMES",
    "ArtifactError",
    "Issue",
    "check_all",
    "find_issues",
    "load_artifact",
    "validate",
]
