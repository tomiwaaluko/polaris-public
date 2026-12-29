"""Build public development data or seal and verify a separate synthetic pool."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

from customers.payables.generator import VERSION, generate

DEV_DIR = Path(__file__).resolve().parent / "fixtures" / "dev"
DEV_SEED = 271828
FILES = {"cases.jsonl", "oracle.jsonl", "reference.json"}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _line(record: object) -> bytes:
    return (
        json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n"
    ).encode()


def _payload(split: str, seed: str, n: int) -> dict[str, bytes]:
    # Keep the commitment independent of the RNG input, even with a text seed.
    number = int(seed) if split == "dev" else int(_digest(("polaris-draw-v1:" + seed).encode()), 16)
    pool = generate(number, n, split=split)
    data = {
        "cases.jsonl": b"".join(map(_line, pool.cases)),
        "oracle.jsonl": b"".join(map(_line, pool.oracle)),
        "reference.json": _line(pool.reference),
    }
    data["manifest.json"] = _line(
        {
            "workload": "payables",
            "version": VERSION,
            "split": split,
            "seed_commitment": _digest(("polaris-seal-v1:" + seed).encode()),
            "files": {name: _digest(content) for name, content in data.items()},
        }
    )
    return data


def _check_destination(directory: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    if directory.is_relative_to(root) or any(
        (p / ".git").exists() for p in (directory, *directory.parents)
    ):
        msg = "Refusing to seal inside a git repository"
        raise ValueError(msg)
    if directory.exists() and any(directory.iterdir()):
        msg = "Seal destination must be new or empty"
        raise ValueError(msg)


def verify(directory: Path) -> dict[str, Any]:
    raw = (directory / "manifest.json").read_bytes()
    manifest = json.loads(raw)
    if not (
        isinstance(manifest, dict)
        and manifest.get("workload") == "payables"
        and manifest.get("version") == VERSION
        and manifest.get("split") in ("dev", "confirm")
        and re.fullmatch("[0-9a-f]{64}", str(manifest.get("seed_commitment")))
        and isinstance(manifest.get("files"), dict)
        and manifest["files"].keys() == FILES
    ):
        msg = "Invalid payables manifest"
        raise ValueError(msg)
    for name in sorted(FILES):
        if _digest((directory / name).read_bytes()) != manifest["files"][name]:
            msg = f"Digest mismatch for {name}"
            raise ValueError(msg)
    return {
        "manifest_sha256": _digest(raw),
        "files": manifest["files"],
        "seed_commitment": manifest["seed_commitment"],
    }


MIN_SEED_HEX_CHARS = 32  # 128 bits


def _strong_seed(seed: str) -> bool:
    return len(seed) >= MIN_SEED_HEX_CHARS and all(c in "0123456789abcdefABCDEF" for c in seed)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build-dev")
    seal = commands.add_parser("seal")
    seal.add_argument("--out", type=Path, required=True)
    seal.add_argument("--n", type=int, default=240)
    commands.add_parser("verify").add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "verify":
            directory = args.directory
        else:
            if args.command == "seal":
                seed = os.environ.get("POLARIS_SEAL_SEED", "")
                if not seed.strip():
                    parser.error("POLARIS_SEAL_SEED is required")
                if not _strong_seed(seed):
                    # A guessable seed would let anyone regenerate the sealed answers
                    # from the public generator. The seed itself is never echoed.
                    parser.error(
                        "POLARIS_SEAL_SEED must be at least "
                        f"{MIN_SEED_HEX_CHARS} hex characters, for example from "
                        "python -c 'import secrets; print(secrets.token_hex(32))'"
                    )
                if args.n < 1:
                    parser.error("--n must be positive")
                directory = args.out.resolve()
                _check_destination(directory)
                data = _payload("confirm", seed, args.n)
            else:
                directory = DEV_DIR
                data = _payload("dev", str(DEV_SEED), 60)
            directory.mkdir(parents=True, exist_ok=True)
            for name, content in data.items():
                with (directory / name).open("xb" if args.command == "seal" else "wb") as stream:
                    stream.write(content)
        result = verify(directory)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))  # noqa: T201 - only hashes leave this CLI


if __name__ == "__main__":
    main()
