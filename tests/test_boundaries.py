"""Bidirectional import-boundary, literal-leakage, and duplicate-source checks."""

from __future__ import annotations

import ast
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _python_files(tree: Path) -> list[Path]:
    if not tree.exists():
        return []
    return sorted(p for p in tree.rglob("*.py") if "__pycache__" not in p.parts)


def _imports_in_file(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
            found.add(node.module)
        elif isinstance(node, ast.Call):
            fn = node.func
            name = (
                fn.id
                if isinstance(fn, ast.Name)
                else (fn.attr if isinstance(fn, ast.Attribute) else None)
            )
            if name in {"__import__", "import_module"} and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    found.add(arg0.value.split(".")[0])
                    found.add(arg0.value)
    return found


def _string_literals_in_file(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    literals: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            literals.append(node.value)
    return literals


def _normalized_source_hash(path: Path) -> str | None:
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return None
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# The transport package was renamed from ``runner`` to ``polaris_runner``. Both names
# stay forbidden so a stale reference or a revived old tree is still caught.
TRANSPORT = {"polaris_runner", "runner"}
# Driver tiers that may orchestrate everything. Nothing below them may import them.
DRIVERS = {"analysis", "evalkit", "advisor", "polaris", "agentic"}

# tree -> top-level packages its Python files must not import.
IMPORT_BOUNDARIES: dict[str, set[str]] = {
    "grader": {"adapters", "customers", "generator"} | TRANSPORT | DRIVERS,
    "adapters": {"grader", "customers", "generator"} | DRIVERS,
    "customers": {"grader", "adapters"} | TRANSPORT | DRIVERS,
    # Validates Advisor artifacts, so it must stay as label-blind as the Advisor.
    "polaris_skills": {"grader", "adapters", "customers", "generator"} | TRANSPORT | DRIVERS,
}
# The skill validators are for the Advisor side; the lower tiers have no use for them.
for _tree in ("grader", "adapters", "customers"):
    IMPORT_BOUNDARIES[_tree].add("polaris_skills")

# Trees whose sources must never be copied verbatim into another tree.
SOURCE_TREES = (
    "grader",
    "adapters",
    "customers",
    "polaris_runner",
    "analysis",
    "evalkit",
    "advisor",
    "agentic",
    "polaris_skills",
    "polaris",
)


def boundary_violations(tree: Path, forbidden: set[str]) -> list[str]:
    """Every forbidden import in ``tree``, as ``path: module`` strings."""
    out: list[str] = []
    for path in _python_files(tree):
        bad = sorted(m for m in _imports_in_file(path) if m.split(".")[0] in forbidden)
        out.extend(f"{path}: {m}" for m in bad)
    return out


def literal_violations(tree: Path, markers: tuple[str, ...]) -> list[str]:
    out: list[str] = []
    for path in _python_files(tree):
        for lit in _string_literals_in_file(path):
            lowered = lit.lower().replace("\\", "/")
            out.extend(f"{path}: {marker!r}" for marker in markers if marker in lowered)
    return out


GRADER_LITERAL_MARKERS = (
    "adapters/wardgate",
    "customers/wardgate",
    "runner/",
    "polaris_runner",
    "templates.py",
)


@pytest.mark.parametrize("tree", sorted(IMPORT_BOUNDARIES))
def test_import_boundaries_hold(tree: str) -> None:
    assert (ROOT / tree).is_dir(), f"boundary tree {tree} is missing; update the matrix"
    violations = boundary_violations(ROOT / tree, IMPORT_BOUNDARIES[tree])
    assert not violations, f"{tree} import boundary violated: {violations}"


def test_grader_references_no_driver_or_fixture_paths() -> None:
    assert not literal_violations(ROOT / "grader", GRADER_LITERAL_MARKERS)


def test_adapters_reference_no_label_files_or_splits() -> None:
    markers = ("grader/", "customers/wardgate/data", "facts.jsonl", "oracle.jsonl")
    assert not literal_violations(ROOT / "adapters", markers)
    for path in _python_files(ROOT / "adapters"):
        for lit in _string_literals_in_file(path):
            lowered = lit.lower().replace("\\", "/")
            assert not re.search(r"(?<![a-z])(?:heldout|reserve)(?![a-z])", lowered), (
                f"{path} references forbidden split literal in {lit!r}"
            )


def test_permitted_driver_dependencies_remain_permitted() -> None:
    # Drivers are allowed to wire every layer together; the matrix must not forbid that.
    analysis_imports: set[str] = set()
    for path in _python_files(ROOT / "analysis"):
        analysis_imports |= {m.split(".")[0] for m in _imports_in_file(path)}
    assert {"polaris_runner", "grader", "adapters"} <= analysis_imports
    adapter_imports: set[str] = set()
    for path in _python_files(ROOT / "adapters"):
        adapter_imports |= {m.split(".")[0] for m in _imports_in_file(path)}
    assert "polaris_runner" in adapter_imports


# --- Mutation checks: the checks above must actually fail on an injected violation. ---

MUTANTS = {
    "plain import": "import polaris_runner\n",
    "submodule import": "import polaris_runner.claude as c\n",
    "from import": "from polaris_runner.contract import validate_case\n",
    "aliased from": "from polaris_runner import ledger as L\n",
    "legacy name": "from runner import x\n",
    "dunder import": "m = __import__('polaris_runner.ledger')\n",
    "importlib": "import importlib\nm = importlib.import_module('polaris_runner')\n",
    "nested in function": "def f():\n    import polaris_runner\n    return polaris_runner\n",
    "driver import": "from evalkit import plan\n",
}


@pytest.mark.parametrize("name", sorted(MUTANTS))
def test_injected_transport_import_into_grader_is_caught(tmp_path: Path, name: str) -> None:
    tree = tmp_path / "grader"
    tree.mkdir()
    (tree / "clean.py").write_text("import json\n", encoding="utf-8")
    assert not boundary_violations(tree, IMPORT_BOUNDARIES["grader"])
    (tree / "mutant.py").write_text(MUTANTS[name], encoding="utf-8")
    assert boundary_violations(tree, IMPORT_BOUNDARIES["grader"]), name


@pytest.mark.parametrize(
    ("tree", "source"),
    [
        ("customers", "import polaris_runner\n"),
        ("customers", "from grader.scorer import grade_case\n"),
        ("adapters", "from customers.wardgate import generator\n"),
        ("adapters", "import grader.spans\n"),
        ("customers", "import polaris_skills\n"),
        ("polaris_skills", "from grader.scorer import grade_case\n"),
        ("polaris_skills", "from evalkit.plan import EvalPlan\n"),
    ],
)
def test_injected_cross_tree_import_is_caught(tmp_path: Path, tree: str, source: str) -> None:
    d = tmp_path / tree
    d.mkdir()
    (d / "mutant.py").write_text(source, encoding="utf-8")
    assert boundary_violations(d, IMPORT_BOUNDARIES[tree])


def test_injected_path_literal_into_grader_is_caught(tmp_path: Path) -> None:
    d = tmp_path / "grader"
    d.mkdir()
    (d / "mutant.py").write_text("P = 'polaris_runner/claude.py'\n", encoding="utf-8")
    assert literal_violations(d, GRADER_LITERAL_MARKERS)


def test_static_check_scope_is_documented() -> None:
    # Honest scope: these AST checks miss computed module names. Runtime isolation for
    # new workflows is tested separately (subprocess import blockers, grader worker).
    tree = ast.parse(
        "import importlib\nname = 'polaris' + '_runner'\nimportlib.import_module(name)\n"
    )
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "import_module":
            arg = node.args[0]
            if isinstance(arg, ast.Constant):
                found.add(arg.value)
    assert not found  # a computed name is invisible to the static check, by design


def find_duplicate_sources(root: Path, trees: tuple[str, ...]) -> list[str]:
    seen_hashes: dict[str, tuple[str, Path]] = {}
    dupes: list[str] = []
    for tree_name in trees:
        for path in _python_files(root / tree_name):
            digest = _normalized_source_hash(path)
            if digest is None:
                continue
            if digest in seen_hashes:
                prev_tree, prev_path = seen_hashes[digest]
                if prev_tree != tree_name:
                    dupes.append(f"{prev_path} == {path}")
            else:
                seen_hashes[digest] = (tree_name, path)
    return dupes


def test_no_duplicated_source_files_across_trees() -> None:
    assert (ROOT / "polaris_runner").is_dir()
    assert not find_duplicate_sources(ROOT, SOURCE_TREES)


def test_duplicate_source_check_catches_a_copied_transport_file(tmp_path: Path) -> None:
    (tmp_path / "polaris_runner").mkdir()
    (tmp_path / "grader").mkdir()
    body = (ROOT / "polaris_runner" / "contract.py").read_text(encoding="utf-8")
    (tmp_path / "polaris_runner" / "contract.py").write_text(body, encoding="utf-8")
    (tmp_path / "grader" / "copied.py").write_text(body + "\n", encoding="utf-8")
    assert find_duplicate_sources(tmp_path, ("grader", "polaris_runner"))


def test_grader_imports_cleanly_with_transport_adapters_customers_blocked() -> None:
    code = (
        "import sys, importlib.abc\n"
        "BLOCKED = {'adapters', 'customers', 'runner', 'polaris_runner',\n"
        "           'analysis', 'evalkit', 'advisor'}\n"
        "class Blocker(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname.split('.')[0] in BLOCKED:\n"
        "            raise ImportError(f'Blocked {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import grader, grader.cli, grader.calibration, grader.policy, grader.schema\n"
        "import grader.scorer, grader.spans, grader.locate\n"
        "print('OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    assert proc.stdout.strip() == "OK"


def test_adapter_imports_cleanly_with_grader_customers_blocked() -> None:
    code = (
        "import sys, importlib.abc\n"
        "class Blocker(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname.split('.')[0] in {'grader', 'customers'}:\n"
        "            raise ImportError(f'Blocked {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import adapters.wardgate, adapters.wardgate.adapter, adapters.wardgate.regex_baseline\n"
        "print('OK')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}"
    assert proc.stdout.strip() == "OK"
