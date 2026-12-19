"""Static boundary of the transport package.

The transport must not import the grader, the adapters or the generator, must not read
label files, and must not read secrets. These tests scan the package source, so they
fail on the commit that breaks the boundary, whatever the runtime path.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

import polaris_runner

PACKAGE_DIR = Path(polaris_runner.__file__).parent
SOURCES = sorted(PACKAGE_DIR.glob("*.py"))
THIRD_PARTY_ALLOWED = {"anthropic", "jsonschema"}
FORBIDDEN_PACKAGES = {
    "grader",
    "graders",
    "adapter",
    "adapters",
    "generator",
    "generators",
    "fixtures",
    "datasets",
    "labels",
    "customers",
}
# Modules with side effects on the outside world, and the one file allowed to use each.
CONFINED = {
    "anthropic": "claude.py",
    "subprocess": "local.py",
    "sqlite3": "ledger.py",
    "http": "http_wire.py",
}
NEVER = {
    "socket",
    "ssl",
    "urllib",
    "requests",
    "httpx",
    "httpx2",
    "aiohttp",
    "dotenv",
    "pathlib",
    "glob",
    "shutil",
    "csv",
    "pickle",
    "tempfile",
}


def tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def imported_roots(path: Path) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: relative import"
            assert node.module is not None
            roots.add(node.module.split(".")[0])
    return roots


def identifiers(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.arg) or (isinstance(node, ast.keyword) and node.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def test_the_package_has_the_expected_modules():
    assert [p.name for p in SOURCES] == [
        "__init__.py",
        "claude.py",
        "contract.py",
        "egress.py",
        "http_wire.py",
        "ledger.py",
        "local.py",
        "pricing.py",
    ]
    assert not [p for p in PACKAGE_DIR.iterdir() if p.is_dir() and p.name != "__pycache__"]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_imports_are_stdlib_the_sdk_jsonschema_or_the_package_itself(path: Path):
    allowed = set(sys.stdlib_module_names) | THIRD_PARTY_ALLOWED | {"polaris_runner"}
    assert imported_roots(path) <= allowed


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_grader_adapters_and_generator_are_never_imported(path: Path):
    assert not imported_roots(path) & FORBIDDEN_PACKAGES
    assert not imported_roots(path) & NEVER


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_outside_world_modules_are_confined_to_one_file_each(path: Path):
    for module, owner in CONFINED.items():
        if path.name != owner:
            assert module not in imported_roots(path), f"{path.name} imports {module}"


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_no_file_is_opened_and_no_environment_or_dotenv_is_read(path: Path):
    names = identifiers(path)
    assert not names & {
        "open",
        "read_text",
        "read_bytes",
        "fdopen",
        "environ",
        "getenv",
        "load_dotenv",
        "dotenv_values",
        "api_key",
        "auth_token",
    }


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.name)
def test_no_identifier_mentions_labels_or_grading(path: Path):
    suspicious = [
        name
        for name in identifiers(path)
        if any(word in name.lower() for word in ("label", "grade", "gold", "expected", "heldout"))
    ]
    assert suspicious == []


def test_importing_the_package_does_not_pull_in_the_grader_or_adapters():
    loaded = {name.split(".")[0] for name in sys.modules}
    assert "polaris_runner" in loaded
    # Other suites in the same session may import these; the transport itself must not.
    for module in list(sys.modules.values()):
        name = getattr(module, "__name__", "")
        if name.startswith("polaris_runner"):
            for value in vars(module).values():
                origin = getattr(value, "__module__", "") or ""
                assert origin.split(".")[0] not in FORBIDDEN_PACKAGES


def test_public_interface_is_exactly_what_the_package_documents():
    assert len(set(polaris_runner.__all__)) == len(polaris_runner.__all__)
    assert set(polaris_runner.__all__) == {
        "CASE_KEYS",
        "DEFAULT_MODEL",
        "ENVELOPE_KEYS",
        "HARD_CAP_USD",
        "PRICE_SNAPSHOT_DATE",
        "PRICE_SOURCE_URL",
        "AmbiguousSubmissionError",
        "Backend",
        "BatchMismatchError",
        "BatchOutcome",
        "BatchSubmission",
        "BudgetExceededError",
        "Case",
        "ClaudeBackend",
        "ClaudeConfig",
        "EgressRejectedError",
        "EngagementSpec",
        "Envelope",
        "LedgerError",
        "LocalConfig",
        "LocalOllamaBackend",
        "PayloadError",
        "SpendLedger",
        "SubmissionRejectedError",
        "build_request",
        "egress_rejection",
        "failure_class",
        "make_client",
        "make_envelope",
        "render_user_message",
        "validate_case",
    }
    for name in polaris_runner.__all__:
        assert hasattr(polaris_runner, name)


def test_both_backends_satisfy_the_backend_protocol():
    for cls in (polaris_runner.ClaudeBackend, polaris_runner.LocalOllamaBackend):
        assert callable(getattr(cls, "run_case", None))
