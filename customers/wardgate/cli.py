"""CLI for WardGate synthetic fixture generation, manifest verification, and blind dev audit export."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

from customers.wardgate.generator import (
    export_blind_dev_audit,
    generate_all_splits,
    verify_manifest,
)
from customers.wardgate.templates import SPLITS


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("generate", help="Generate dev/heldout/reserve synthetic splits and hash manifest")
    p_gen.add_argument("--out-dir", type=Path, default=Path("customers/wardgate/data"))
    p_gen.add_argument("--manifest", type=Path, default=Path("customers/wardgate/manifest.json"))
    p_gen.add_argument("--seed", type=int, default=***SEED-WITHHELD***)
    p_gen.add_argument("--dev-per-pathway", type=int, default=6)
    p_gen.add_argument("--heldout-per-pathway", type=int, default=12)
    p_gen.add_argument("--reserve-per-pathway", type=int, default=12)
    p_gen.add_argument("--cases-per-template", type=int, default=4)
    p_gen.add_argument("--dev-only", action="store_true", help="Write only dev inputs and retain hashes for the sealed splits")

    p_ver = sub.add_parser("verify-manifest", help="Verify split file SHA-256 hashes against manifest")
    p_ver.add_argument("--data-dir", type=Path, default=Path("customers/wardgate/data"))
    p_ver.add_argument("--manifest", type=Path, default=Path("customers/wardgate/manifest.json"))
    p_ver.add_argument("--dev-only", action="store_true", help="Verify the materialized dev files and fixture source")

    p_aud = sub.add_parser("export-blind-audit", help="Export answer-free blind dev audit packet for human review")
    p_aud.add_argument("--data-dir", type=Path, default=Path("customers/wardgate/data"))
    p_aud.add_argument("--out", type=Path, default=Path("customers/wardgate/data/audit/dev_blind_audit.jsonl"))
    p_aud.add_argument("--meta", type=Path, default=Path("customers/wardgate/data/audit/dev_blind_audit_manifest.json"))
    p_aud.add_argument("--sample-size", type=int, default=30)
    p_aud.add_argument("--seed", type=int, default=***SEED-WITHHELD***)

    args = parser.parse_args(argv)
    if args.cmd == "generate":
        manifest = generate_all_splits(
            out_dir=args.out_dir,
            seed=args.seed,
            dev_per_pathway=args.dev_per_pathway,
            heldout_per_pathway=args.heldout_per_pathway,
            reserve_per_pathway=args.reserve_per_pathway,
            cases_per_template=args.cases_per_template,
            write_manifest_path=args.manifest,
            materialize_splits=("dev",) if args.dev_only else SPLITS,
        )
        manifest_sha = hashlib.sha256(args.manifest.read_bytes()).hexdigest()
        # Summary only: never emit raw heldout/reserve text, IDs, or labels.
        summary = {
            "fixture_version": manifest["fixture_version"],
            "seed": manifest["seed"],
            "manifest_path": str(args.manifest),
            "manifest_sha256": manifest_sha,
            "split_case_counts": {
                split: info["case_count"] for split, info in manifest["splits"].items()
            },
            "split_template_counts": {
                split: info["template_count"] for split, info in manifest["splits"].items()
            },
        }
        print(json.dumps(summary, indent=2, sort_keys=True))
        return 0

    if args.cmd == "verify-manifest":
        errors = verify_manifest(
            data_dir=args.data_dir, manifest_path=args.manifest,
            splits=("dev",) if args.dev_only else SPLITS,
        )
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(json.dumps({"status": "OK", "manifest": str(args.manifest)}))
        return 0

    if args.cmd == "export-blind-audit":
        meta = export_blind_dev_audit(
            data_dir=args.data_dir,
            out_path=args.out,
            meta_path=args.meta,
            sample_size=args.sample_size,
            seed=args.seed,
        )
        print(json.dumps(meta, indent=2, sort_keys=True))
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
