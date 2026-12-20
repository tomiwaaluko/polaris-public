"""Bidirectional import-boundary, literal-leakage, and duplicate-source checks."""

from __future__ import annotations

import ast
import hashlib
import re
import subprocess
import sys
from pathlib import Path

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
            name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else None)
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


def test_grader_imports_nothing_from_runner_adapters_or_customers() -> None:
    forbidden = {"runner", "adapters", "customers", "generator"}
    for path in _python_files(ROOT / "grader"):
        imports = _imports_in_file(path)
        bad = {m for m in imports if m.split(".")[0] in forbidden}
        assert not bad, f"{path} violates grader import boundary: {sorted(bad)}"
        for lit in _string_literals_in_file(path):
            lowered = lit.lower().replace("\\", "/")
            for marker in ("adapters/wardgate", "customers/wardgate", "runner/", "templates.py"):
                assert marker not in lowered, f"{path} references forbidden path {marker!r}"


def test_adapters_import_nothing_from_grader_customers_or_generator() -> None:
    forbidden = {"grader", "customers", "generator"}
    for path in _python_files(ROOT / "adapters"):
        imports = _imports_in_file(path)
        bad = {m for m in imports if m.split(".")[0] in forbidden}
        assert not bad, f"{path} violates adapter import boundary: {sorted(bad)}"
        for lit in _string_literals_in_file(path):
            lowered = lit.lower().replace("\\", "/")
            for marker in ("grader/", "customers/wardgate/data", "facts.jsonl", "oracle.jsonl"):
                assert marker not in lowered, f"{path} references forbidden marker {marker!r}"
            assert not re.search(r"(?<![a-z])(?:heldout|reserve)(?![a-z])", lowered), (
                f"{path} references forbidden split literal in {lit!r}"
            )


def test_customers_generator_imports_nothing_from_grader_adapters_or_runner() -> None:
    forbidden = {"grader", "adapters", "runner"}
    for path in _python_files(ROOT / "customers"):
        imports = _imports_in_file(path)
        bad = {m for m in imports if m.split(".")[0] in forbidden}
        assert not bad, f"{path} violates customer generator import boundary: {sorted(bad)}"


def test_no_duplicated_source_files_across_trees() -> None:
    trees = {
        "grader": ROOT / "grader",
        "adapters": ROOT / "adapters",
        "customers": ROOT / "customers",
        "runner": ROOT / "runner",
    }
    seen_hashes: dict[str, tuple[str, Path]] = {}
    for tree_name, tree_path in trees.items():
        for path in _python_files(tree_path):
            digest = _normalized_source_hash(path)
            if digest is None:
                continue
            if digest in seen_hashes:
                prev_tree, prev_path = seen_hashes[digest]
                if prev_tree != tree_name:
                    raise AssertionError(
                        f"Duplicate source file across {prev_tree} ({prev_path}) and {tree_name} ({path})"
                    )
            else:
                seen_hashes[digest] = (tree_name, path)


def test_grader_imports_cleanly_with_adapters_customers_runner_blocked() -> None:
    code = (
        "import sys, importlib.abc\n"
        "class Blocker(importlib.abc.MetaPathFinder):\n"
        "    def find_spec(self, fullname, path, target=None):\n"
        "        if fullname.split('.')[0] in {'adapters', 'customers', 'runner'}:\n"
        "            raise ImportError(f'Blocked {fullname}')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "import grader, grader.cli, grader.calibration, grader.policy, grader.schema, grader.scorer, grader.spans\n"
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
