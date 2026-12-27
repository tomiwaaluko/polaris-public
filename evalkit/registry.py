"""Workload registry with lazy imports and explicit split-directory resolution.

Built-in workloads are mapped by name to module paths so importing ``evalkit`` never
eagerly imports domain packages. Tests may register temporary workloads with
``register_for_tests`` without mutating built-in entries.
"""

from __future__ import annotations

import importlib
import os
import re
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any

from evalkit.workload import Scorer, Workload

REPO_ROOT = Path(__file__).resolve().parents[1]
SEALED_DIR_ENV = "POLARIS_SEALED_DIR"

BUILTIN_WORKLOADS: dict[str, str] = {
    "payables": "evalkit.workloads.payables",
}

_TEST_WORKLOADS: dict[str, str] = {}
_MODULE_PATH_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$")


class UnknownWorkloadError(KeyError):
    """Requested workload name is not present in the registry."""


class SplitUnavailableError(FileNotFoundError):
    """Requested dataset split cannot be located (e.g. unset POLARIS_SEALED_DIR)."""


def _validate_module_path(path: str) -> str:
    if not isinstance(path, str) or not _MODULE_PATH_RE.fullmatch(path):
        msg = f"invalid module path: {path!r}"
        raise ValueError(msg)
    return path


def available() -> list[str]:
    """Return sorted names of all registered workloads."""
    return sorted({*BUILTIN_WORKLOADS, *_TEST_WORKLOADS})


def module_path(name: str) -> str:
    """Return the dotted module path for a registered workload."""
    if name in _TEST_WORKLOADS:
        return _TEST_WORKLOADS[name]
    if name in BUILTIN_WORKLOADS:
        return BUILTIN_WORKLOADS[name]
    msg = f"unknown workload {name!r}; registered: {available()}"
    raise UnknownWorkloadError(msg)


def register_for_tests(name: str, mod_path: str) -> None:
    """Register a temporary test workload module path without touching built-ins."""
    if name in BUILTIN_WORKLOADS:
        msg = f"cannot override built-in workload {name!r}"
        raise ValueError(msg)
    _TEST_WORKLOADS[name] = _validate_module_path(mod_path)


def unregister_for_tests(name: str) -> None:
    """Remove a test workload registration if present."""
    _TEST_WORKLOADS.pop(name, None)


def load_module(name: str, *, module_path_override: str | None = None) -> ModuleType:
    """Lazily import a workload module by registered name or explicit module path."""
    if module_path_override is not None:
        target = _validate_module_path(module_path_override)
    else:
        target = module_path(name)
    return importlib.import_module(target)


def load_workload(name: str) -> Workload:
    """Return the ``WORKLOAD`` object exposed by a registered workload module."""
    mod = load_module(name)
    workload = getattr(mod, "WORKLOAD", None)
    if workload is None:
        msg = f"workload module {mod.__name__!r} does not expose WORKLOAD"
        raise AttributeError(msg)
    return workload


def load_scorer(name: str, *, module_path_override: str | None = None) -> Scorer:
    """Return the ``SCORER`` object exposed by a registered workload module."""
    mod = load_module(name, module_path_override=module_path_override)
    scorer = getattr(mod, "SCORER", None)
    if scorer is None:
        msg = f"workload module {mod.__name__!r} does not expose SCORER"
        raise AttributeError(msg)
    return scorer


def _looks_like_split_dir(path: Path) -> bool:
    return path.is_dir() and (
        (path / "manifest.json").is_file() or (path / "cases.jsonl").is_file()
    )


def _resolve_confirm_dir(name: str) -> Path:
    raw = os.environ.get(SEALED_DIR_ENV, "").strip()
    if not raw:
        msg = (
            f"{SEALED_DIR_ENV} is not set; confirm split for {name!r} is unavailable "
            "(refusing to fall back to dev)"
        )
        raise SplitUnavailableError(msg)
    base = Path(raw)
    for candidate in (base / name / "confirm", base / "confirm", base):
        if _looks_like_split_dir(candidate):
            return candidate
    msg = (
        f"confirm split for {name!r} not found under {SEALED_DIR_ENV}={base} "
        "(refusing to fall back to dev)"
    )
    raise SplitUnavailableError(msg)


def _workload_split_hook(name: str, split: str) -> Path | None:
    try:
        mod = load_module(name)
    except (UnknownWorkloadError, ModuleNotFoundError):
        return None
    hook: Any = getattr(mod, "split_dir", None)
    if callable(hook):
        hook_path = Path(hook(split))
        if hook_path.is_dir():
            return hook_path
    return None


def resolve_split_dir(
    name: str,
    split: str,
    *,
    root: Path = REPO_ROOT,
    overrides: Mapping[str, Path] | None = None,
) -> Path:
    """Resolve the filesystem directory containing one split of a workload.

    For ``confirm``, ``POLARIS_SEALED_DIR`` must be set unless an explicit test
    override was supplied. This function never falls back to ``dev``.
    """
    if overrides and split in overrides:
        chosen = Path(overrides[split])
        if not chosen.is_dir():
            msg = f"configured split directory for {name}/{split} does not exist: {chosen}"
            raise SplitUnavailableError(msg)
        return chosen
    if split == "confirm":
        return _resolve_confirm_dir(name)
    hook_path = _workload_split_hook(name, split)
    if hook_path is not None:
        return hook_path
    candidate = root / "customers" / name / "data" / split
    if candidate.is_dir():
        return candidate
    msg = f"split directory not found for workload {name!r}, split {split!r}: {candidate}"
    raise SplitUnavailableError(msg)
