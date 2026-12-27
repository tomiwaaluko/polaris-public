"""Turn untrusted bytes or objects into bounded, plain JSON data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NoReturn

MAX_ARTIFACT_BYTES = 256 * 1024
MAX_DEPTH = 20


class ArtifactError(ValueError):
    """The input is not usable JSON data. ``code`` is a stable category."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def load_artifact(path: Path) -> Any:  # noqa: ANN401 - arbitrary JSON by definition
    """Read one JSON file, refusing oversized, ambiguous or non-standard JSON."""
    with path.open("rb") as handle:
        raw = handle.read(MAX_ARTIFACT_BYTES + 1)
    if len(raw) > MAX_ARTIFACT_BYTES:
        _too_large()
    try:
        data = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_keys, parse_constant=_no_constant
        )
    except (ValueError, RecursionError) as exc:
        code = exc.code if isinstance(exc, ArtifactError) else "invalid-json"
        raise ArtifactError(code, f"not valid JSON: {exc}") from exc
    return data


def normalize(artifact: object) -> Any:  # noqa: ANN401 - arbitrary JSON by definition
    """Return a plain JSON copy of ``artifact`` within the size and depth limits."""
    size = 0
    chunks: list[str] = []
    try:
        for chunk in json.JSONEncoder(allow_nan=False).iterencode(artifact):
            size += len(chunk)
            if size > MAX_ARTIFACT_BYTES:
                _too_large()
            chunks.append(chunk)
        data = json.loads("".join(chunks))
    except ArtifactError:
        raise
    except (TypeError, ValueError, RecursionError) as exc:
        code = "invalid-json"
        raise ArtifactError(code, f"artifact is not plain JSON data: {exc}") from exc
    _check_depth(data)
    return data


def _too_large() -> NoReturn:
    code = "artifact-too-large"
    raise ArtifactError(code, f"artifact exceeds {MAX_ARTIFACT_BYTES} bytes")


def _check_depth(data: object) -> None:
    level = [data]
    for _ in range(MAX_DEPTH):
        level = [
            child
            for node in level
            if isinstance(node, (dict, list))
            for child in (node.values() if isinstance(node, dict) else node)
        ]
        if not level:
            return
    code = "artifact-too-deep"
    raise ArtifactError(code, f"artifact nests deeper than {MAX_DEPTH} levels")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        code = "duplicate-key"
        raise ArtifactError(code, "an object repeats a key")
    return out


def _no_constant(name: str) -> NoReturn:
    code = "invalid-json"
    raise ArtifactError(code, f"{name} is not a JSON number")
