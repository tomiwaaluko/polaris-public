"""Lint the skills themselves: frontmatter, schema strictness, labelled examples."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from polaris_skills.artifact import ArtifactError, load_artifact
from polaris_skills.validation import SKILL_NAMES, SKILLS_DIR, find_issues, load_schema

DRAFT = "https://json-schema.org/draft/2020-12/schema"
MIN_VALID_EXAMPLES = 2
MIN_INVALID_EXAMPLES = 3
MAX_SKILL_LINES = 500
# allowed-tools is left out on purpose: a skill must not widen the caller's permissions.
MAX_LENGTHS = {"name": 64, "description": 1024, "license": 200, "compatibility": 500}

_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_KEY_LINE = re.compile(r"([A-Za-z][A-Za-z0-9_-]*): +(\S.*)")
_LINK = re.compile(r"\]\(([^)#\s]+)[^)]*\)")
# Claude Code expands these in a skill body before the model reads it.
_ARGUMENT = re.compile(r"(?<!\\)\$(?:\d|ARGUMENTS)")
_INJECTED_COMMAND = re.compile(r"(?:^|\s)!`|^\s*```!", re.MULTILINE)


class FrontmatterError(ValueError):
    """SKILL.md does not start with frontmatter this project accepts."""


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """Split SKILL.md into its frontmatter and body.

    Accepts only ``key: value`` lines with plain or double-quoted values, a subset that
    every YAML parser reads the same way. Anything else is an error, not a guess.
    """
    lines = text.split("\n")
    if lines[0] != "---" or "---" not in lines[1:]:
        msg = "file must start with a --- delimited frontmatter block"
        raise FrontmatterError(msg)
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        match = _KEY_LINE.fullmatch(line.rstrip())
        if match is None:
            msg = f"unsupported frontmatter line {line!r}"
            raise FrontmatterError(msg)
        key, value = match.groups()
        if key in fields:
            msg = f"frontmatter repeats {key!r}"
            raise FrontmatterError(msg)
        fields[key] = _scalar(key, value)
    return fields, "\n".join(lines[end + 1 :])


def _scalar(key: str, value: str) -> str:
    if value.startswith('"'):
        try:
            return json.loads(value)
        except ValueError as exc:
            msg = f"{key} is not a valid quoted string"
            raise FrontmatterError(msg) from exc
    if value[0] in "[]{}&*!|>'%@`,?#-" or ": " in value or " #" in value or value.endswith(":"):
        msg = f"{key} must be double-quoted to be unambiguous YAML"
        raise FrontmatterError(msg)
    return value


def lint_skill_md(skill_dir: Path) -> Iterator[str]:
    path = skill_dir / "SKILL.md"
    if not path.is_file():
        yield "SKILL.md is missing"
        return
    text = path.read_text(encoding="utf-8")
    try:
        fields, body = parse_frontmatter(text)
    except FrontmatterError as exc:
        yield f"SKILL.md: {exc}"
        return
    yield from _lint_fields(fields, skill_dir.name)
    if not body.strip():
        yield "SKILL.md: body is empty"
    if text.count("\n") > MAX_SKILL_LINES:
        yield f"SKILL.md: longer than {MAX_SKILL_LINES} lines"
    if _ARGUMENT.search(body) or _INJECTED_COMMAND.search(body):
        yield "SKILL.md: body contains text that Claude Code would substitute or execute"
    for target in _LINK.findall(body):
        if "://" not in target and not (skill_dir / target).is_file():
            yield f"SKILL.md: link target {target} does not exist"


def _lint_fields(fields: dict[str, str], folder: str) -> Iterator[str]:
    if extra := sorted(set(fields) - set(MAX_LENGTHS)):
        yield f"SKILL.md: frontmatter keys {extra} are not allowed in this project"
    for key in ("name", "description"):
        if not fields.get(key, "").strip():
            yield f"SKILL.md: {key} is required"
    for key, limit in MAX_LENGTHS.items():
        if len(fields.get(key, "")) > limit:
            yield f"SKILL.md: {key} is longer than {limit} characters"
    name, description = fields.get("name", ""), fields.get("description", "")
    if name and (not _NAME.fullmatch(name) or name != folder):
        yield "SKILL.md: name must be lowercase-hyphenated and equal the folder name"
    if description and ("use when" not in description.lower() or re.search(r"[<>]", description)):
        yield "SKILL.md: description must say 'Use when ...' and contain no angle brackets"


def lint_schema(skill_name: str, skills_dir: Path) -> Iterator[str]:
    try:
        schema = load_schema(skill_name, skills_dir)
        Draft202012Validator.check_schema(schema)
    except (OSError, ValueError, SchemaError) as exc:
        yield f"schema.json does not load: {type(exc).__name__}"
        return
    if schema.get("$schema") != DRAFT:
        yield "schema.json must declare JSON Schema draft 2020-12"
    for node in _objects(schema):
        if node.get("type") == "object" and node.get("additionalProperties", True) is True:
            yield f"schema.json: object {sorted(node.get('properties', {}))} is not strict"
        if not str(node.get("$ref", "#")).startswith("#"):
            yield "schema.json: only local $ref is allowed"


def _objects(node: object) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            yield from _objects(child)


def lint_examples(skill_name: str, skills_dir: Path) -> Iterator[str]:
    """``valid-*.json`` must pass; ``invalid-CODE[--note].json`` must break only CODE."""
    paths = sorted((skills_dir / skill_name / "examples").glob("*.json"))
    valid = [p for p in paths if p.stem.startswith("valid-")]
    invalid = [p for p in paths if p.stem.startswith("invalid-")]
    if len(valid) < MIN_VALID_EXAMPLES or len(invalid) < MIN_INVALID_EXAMPLES:
        yield (
            f"examples: need {MIN_VALID_EXAMPLES} valid and {MIN_INVALID_EXAMPLES} invalid,"
            f" found {len(valid)} and {len(invalid)}"
        )
    for path in paths:
        if path not in valid and path not in invalid:
            yield f"examples/{path.name}: name must start with valid- or invalid-"
            continue
        label = path.stem.removeprefix("invalid-").split("--")[0]
        expected = {label} if path in invalid else set()
        try:
            artifact = load_artifact(path)
            found = {i.code for i in find_issues(skill_name, artifact, skills_dir=skills_dir)}
        except ArtifactError as exc:
            found = {exc.code}
        if found != expected:
            yield f"examples/{path.name}: expected {sorted(expected)}, got {sorted(found)}"


def check_all(skills_dir: Path = SKILLS_DIR) -> list[str]:
    """Problems across every skill folder; empty means all skills are consistent."""
    folders = {p.name for p in skills_dir.iterdir() if p.is_dir()} if skills_dir.is_dir() else set()
    problems: list[str] = []
    for name in sorted(folders | set(SKILL_NAMES)):
        found = list(lint_skill_md(skills_dir / name))
        if name in SKILL_NAMES:
            found += list(lint_schema(name, skills_dir)) or lint_examples(name, skills_dir)
        problems += [f"{name}: {problem}" for problem in found]
    return problems
