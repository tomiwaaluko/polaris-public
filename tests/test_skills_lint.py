"""Skill packaging: frontmatter, schema strictness, label checks and the command line."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from polaris_skills import MAX_ARTIFACT_BYTES, SKILL_NAMES, ArtifactError, check_all, load_artifact
from polaris_skills.__main__ import main
from polaris_skills.lint import FrontmatterError, parse_frontmatter
from polaris_skills.validation import SKILLS_DIR

ROOT = Path(__file__).resolve().parents[1]
SKILL = "failure-analysis"


@pytest.fixture
def skills(tmp_path: Path) -> Path:
    return Path(shutil.copytree(SKILLS_DIR, tmp_path / "skills"))


def swap(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


# --- the shipped skills ------------------------------------------------------------


def test_shipped_skills_are_consistent() -> None:
    assert check_all() == []


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_frontmatter_names_the_skill_and_its_trigger(name: str) -> None:
    fields, body = parse_frontmatter((SKILLS_DIR / name / "SKILL.md").read_text(encoding="utf-8"))
    assert set(fields) == {"name", "description"}
    assert fields["name"] == name
    assert "Use when" in fields["description"]
    assert len(fields["description"]) <= 1024
    assert f"python -m polaris_skills validate {name} " in body


@pytest.mark.parametrize("name", SKILL_NAMES)
def test_reference_documents_only_real_issue_codes(name: str) -> None:
    source = (ROOT / "polaris_skills" / "rules.py").read_text(encoding="utf-8")
    source += (SKILLS_DIR / name / "schema.json").read_text(encoding="utf-8")
    reference = (SKILLS_DIR / name / "reference.md").read_text(encoding="utf-8")
    table = reference.split("## Issue codes")[1].split("\n## ")[0]
    rows = [line.split("|")[1] for line in table.splitlines() if line.startswith("| `")]
    documented = {code for row in rows for code in row.replace(",", " ").split()}
    documented = {code.strip("`") for code in documented} - {"schema-KEYWORD"}
    assert documented
    assert not {code for code in documented if f'"{code}"' not in source}


# --- check-all must fail on a broken skill -----------------------------------------


def test_copy_starts_clean(skills: Path) -> None:
    assert check_all(skills) == []


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("---\nname", "name", "frontmatter block"),
        (f"name: {SKILL}", "name: other-name", "equal the folder name"),
        (f"name: {SKILL}\n", "", "name is required"),
        ("Use when a run", "For when a run", "Use when"),
        ("description: Reads", "description: Reads <run>", "angle brackets"),
        ("description: Reads", "description: Reads" + " x" * 600, "longer than 1024"),
        ("description: Reads", "description: Note: reads", "double-quoted"),
        ("description: Reads", "allowed-tools: Bash\ndescription: Reads", "not allowed"),
        ("description: Reads", "metadata:\n  a: b\ndescription: Reads", "unsupported"),
        ("description: Reads", f"name: {SKILL}\ndescription: Reads", "repeats"),
        ("# Failure analysis", "# Failure analysis\n\nCosts $5.", "substitute or execute"),
        ("# Failure analysis", "# Failure analysis\n\n!`whoami`", "substitute or execute"),
        ("(reference.md)", "(missing.md)", "missing.md does not exist"),
        ("# Failure analysis", "\n" * 500, "longer than 500 lines"),
    ],
)
def test_broken_skill_md_is_reported(skills: Path, old: str, new: str, message: str) -> None:
    swap(skills / SKILL / "SKILL.md", old, new)
    problems = check_all(skills)
    assert any(p.startswith(f"{SKILL}: ") and message in p for p in problems), problems


def test_missing_skill_and_stray_folder_are_reported(skills: Path) -> None:
    shutil.rmtree(skills / SKILL)
    (skills / "stray").mkdir()
    problems = check_all(skills)
    assert f"{SKILL}: SKILL.md is missing" in problems
    assert "stray: SKILL.md is missing" in problems


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('"type": "object",\n  "additionalProperties": false', '"type": "object"', "not strict"),
        ("draft/2020-12", "draft/2019-09", "2020-12"),
        ('"#/$defs/count"', '"https://example.invalid/count"', "only local $ref"),
        ('"type": "object"', '"type": "objekt"', "does not load"),
        ("{", "", "does not load"),
    ],
)
def test_broken_schema_is_reported(skills: Path, old: str, new: str, message: str) -> None:
    swap(skills / SKILL / "schema.json", old, new)
    problems = check_all(skills)
    assert any(message in p for p in problems), problems


def test_mislabelled_examples_are_reported(skills: Path) -> None:
    folder = skills / SKILL / "examples"
    (folder / "invalid-heldout-used.json").rename(folder / "invalid-evidence-missing--x.json")
    shutil.copy(folder / "valid-dev.json", folder / "invalid-heldout-used.json")
    shutil.copy(folder / "invalid-evidence-missing.json", folder / "valid-wrong.json")
    shutil.copy(folder / "valid-dev.json", folder / "sample.json")
    (folder / "valid-broken.json").write_text("{", encoding="utf-8")
    problems = "\n".join(check_all(skills))
    assert "x.json: expected ['evidence-missing'], got ['heldout-used']" in problems
    assert "invalid-heldout-used.json: expected ['heldout-used'], got []" in problems
    assert "valid-wrong.json: expected [], got ['evidence-missing']" in problems
    assert "sample.json: name must start with" in problems
    assert "valid-broken.json: expected [], got ['invalid-json']" in problems


def test_too_few_examples_are_reported(skills: Path) -> None:
    for path in (skills / SKILL / "examples").glob("valid-*.json"):
        path.unlink()
    assert any("need 2 valid and 3 invalid" in p for p in check_all(skills))


def test_quoted_frontmatter_values_are_unescaped() -> None:
    fields, body = parse_frontmatter('---\nname: "a: b"\n---\nbody')
    assert fields == {"name": "a: b"}
    assert body == "body"
    with pytest.raises(FrontmatterError):
        parse_frontmatter('---\nname: "open\n---\n')


# --- files and command line --------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"{", "invalid-json"),
        (b"\xff\xfe", "invalid-json"),
        (b'{"a": NaN}', "invalid-json"),
        (b"[" * 100_000, "invalid-json"),
        (b'{"heldout_used": true, "heldout_used": false}', "duplicate-key"),
        (b" " * (MAX_ARTIFACT_BYTES + 1), "artifact-too-large"),
    ],
)
def test_unusable_files_are_rejected(tmp_path: Path, raw: bytes, code: str) -> None:
    path = tmp_path / "artifact.json"
    path.write_bytes(raw)
    with pytest.raises(ArtifactError) as err:
        load_artifact(path)
    assert err.value.code == code
    assert main(["validate", SKILL, str(path)]) == 1


def test_validate_command_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    examples = SKILLS_DIR / SKILL / "examples"
    assert main(["validate", SKILL, str(examples / "valid-dev.json")]) == 0
    assert capsys.readouterr().out.startswith(f"OK {SKILL} ")
    assert main(["validate", SKILL, str(examples / "invalid-heldout-used.json")]) == 1
    out = capsys.readouterr().out
    assert out.startswith("heldout-used at $.heldout_used: ")
    assert f"INVALID {SKILL} " in out
    assert main(["validate", SKILL, str(tmp_path / "absent.json")]) == 2
    assert "cannot read" in capsys.readouterr().err
    with pytest.raises(SystemExit) as err:
        main(["validate", "unknown-skill", "x.json"])
    assert err.value.code == 2


def test_module_entry_point_runs_without_grader_customers_or_drivers() -> None:
    code = (
        "import sys, importlib.abc, runpy\n"
        "BLOCKED = {'grader', 'customers', 'adapters', 'polaris_runner', 'evalkit', 'advisor'}\n"
        "class Blocker(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname.split('.')[0] in BLOCKED:\n"
        "            raise ImportError(f'Blocked {fullname}')\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "sys.argv = ['polaris_skills', 'check-all']\n"
        "runpy.run_module('polaris_skills', run_name='__main__')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "OK 3 skills"


def test_schemas_reject_the_key_conditions_without_polaris_code() -> None:
    # An Agent SDK caller may use schema.json alone, for example as an output format.
    from jsonschema import Draft202012Validator  # noqa: PLC0415 - shows it needs nothing else

    folder = SKILLS_DIR / SKILL
    schema = json.loads((folder / "schema.json").read_text(encoding="utf-8"))
    checker = Draft202012Validator(schema)
    for name, ok in (
        ("valid-dev", True),
        ("valid-confirm-aggregates", True),
        ("invalid-confirm-has-examples", False),
        ("invalid-heldout-used", False),
    ):
        data = json.loads((folder / "examples" / f"{name}.json").read_text(encoding="utf-8"))
        assert checker.is_valid(data) is ok, name
