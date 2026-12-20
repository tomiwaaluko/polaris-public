"""Tests for the synthetic WardGate fixture generator, disjointness, manifest, and blind audit export."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

import pytest

from customers.wardgate.cli import main as fixture_main
from customers.wardgate.generator import (
    SCORING_CLASS_BY_SCENARIO,
    export_blind_dev_audit,
    generate_all_splits,
    verify_manifest,
)
from customers.wardgate.templates import (
    DEV_TEMPLATE_IDS,
    PATHWAYS,
    PROMPT_INJECTIONS_BY_SPLIT,
    TEMPLATE_REGISTRY,
)
from grader.scorer import derive_oracle_records


def _load_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_dev_materialization_uses_the_same_frozen_manifest(tmp_path: Path) -> None:
    dev_dir, full_dir = tmp_path / "dev-artifact", tmp_path / "full-artifact"
    manifest = generate_all_splits(out_dir=dev_dir, materialize_splits=("dev",))
    assert (dev_dir / "dev" / "inputs.jsonl").is_file()
    assert not (dev_dir / "heldout").exists()
    assert not (dev_dir / "reserve").exists()
    # Sealed splits are withheld from this distribution: marked in the manifest,
    # and materializing them fails closed.
    assert manifest["splits"]["heldout"]["withheld"] is True
    assert manifest["splits"]["reserve"]["withheld"] is True
    with pytest.raises(ValueError, match="withheld"):
        generate_all_splits(out_dir=full_dir)
    committed = json.loads(
        Path("customers/wardgate/manifest.json").read_text(encoding="utf-8")
    )
    # The committed manifest must not carry label metadata for the sealed splits:
    # no file digests, no per-template scoring classes, no seed or assignment record.
    assert "seed" not in committed
    assert "split_assignment" not in committed
    assert "split_assignment_sha256" not in committed
    for split in ("heldout", "reserve"):
        split_info = committed["splits"][split]
        assert split_info["withheld"] is True
        for forbidden in ("files", "template_scoring_classes", "template_ids", "label_counts"):
            assert forbidden not in split_info


class TestTemplatePoolsAndDisjointness:
    """Verify dev, heldout, and reserve template pools are strictly disjoint."""

    def test_registry_has_at_least_30_unique_templates_per_pathway(self) -> None:
        for pw in PATHWAYS:
            tpls = TEMPLATE_REGISTRY[pw]
            assert len(tpls) >= 30
            ids = [t.template_id for t in tpls]
            assert len(ids) == len(set(ids))

    def test_dev_template_ids_are_fixed_and_public(self) -> None:
        for pw in PATHWAYS:
            by_id = {t.template_id: t for t in TEMPLATE_REGISTRY[pw]}
            assert len(DEV_TEMPLATE_IDS[pw]) >= 4
            assert all(tid in by_id for tid in DEV_TEMPLATE_IDS[pw])
            assert all(by_id[tid].style != "withheld" for tid in DEV_TEMPLATE_IDS[pw])
            # Every other registry entry is sealed: no text, no label carriers.
            sealed = [t for t in TEMPLATE_REGISTRY[pw] if t.template_id not in DEV_TEMPLATE_IDS[pw]]
            assert len(sealed) >= 20
            for tpl in sealed:
                assert tpl.style == "withheld"
                assert not any(tpl.positive_clauses.values())
                assert not any(tpl.negative_clauses.values())

    def test_template_clauses_and_injections_disjoint_across_splits(self) -> None:
        for pw in PATHWAYS:
            by_id = {t.template_id: t for t in TEMPLATE_REGISTRY[pw]}
            clauses: set[str] = set()
            for tid in DEV_TEMPLATE_IDS[pw]:
                tpl = by_id[tid]
                for attr in (
                    "intro_frame",
                    "status_active",
                    "status_cancelled",
                    "priority_routine",
                    "priority_urgent",
                    "closing_note",
                ):
                    val = getattr(tpl, attr)
                    if val:
                        clauses.add(re.sub(r"\s+", " ", val.lower()).strip())
                for d in (tpl.positive_clauses, tpl.negative_clauses):
                    for v in d.values():
                        if v:
                            clauses.add(re.sub(r"\s+", " ", v.lower()).strip())
            # Dev carries all the text; every sealed entry carries none.
            assert clauses

        dev_inj = set(PROMPT_INJECTIONS_BY_SPLIT["dev"])
        ho_inj = set(PROMPT_INJECTIONS_BY_SPLIT["heldout"])
        rsv_inj = set(PROMPT_INJECTIONS_BY_SPLIT["reserve"])
        assert dev_inj and not ho_inj and not rsv_inj


class TestGenerationDeterminismAndIsolation:
    """Verify deterministic generation, strict label separation, spans, and manifest integrity."""

    def test_generate_deterministic_and_manifest_verifies(self, tmp_path: Path) -> None:
        out_a = tmp_path / "run_a"
        out_b = tmp_path / "run_b"
        m_a = generate_all_splits(
            out_dir=out_a, write_manifest_path=out_a / "manifest.json",
            materialize_splits=("dev",),
        )
        m_b = generate_all_splits(
            out_dir=out_b, write_manifest_path=out_b / "manifest.json",
            materialize_splits=("dev",),
        )
        assert m_a == m_b
        assert verify_manifest(
            data_dir=out_a, manifest_path=out_a / "manifest.json", splits=("dev",)
        ) == []

        assert m_a["splits"]["dev"]["case_count"] >= 60

        # Check tampering detection
        inputs_dev = out_a / "dev" / "inputs.jsonl"
        inputs_dev.write_text(inputs_dev.read_text(encoding="utf-8") + " ", encoding="utf-8")
        errs = verify_manifest(data_dir=out_a, manifest_path=out_a / "manifest.json", splits=("dev",))
        assert errs

    def test_inputs_have_strict_wire_keys_and_no_leakage(self, tmp_path: Path) -> None:
        generate_all_splits(
            out_dir=tmp_path, write_manifest_path=tmp_path / "manifest.json",
            materialize_splits=("dev",),
        )
        all_case_ids: set[str] = set()
        all_patients: set[str] = set()
        patients_to_templates: dict[str, str] = {}

        for split in ("dev",):
            inputs = _load_jsonl(tmp_path / split / "inputs.jsonl")
            facts = _load_jsonl(tmp_path / split / "facts.jsonl")
            clusters = _load_jsonl(tmp_path / split / "clusters.jsonl")
            assert len(inputs) == len(facts) == len(clusters)

            inputs_by_id = {r["case_id"]: r for r in inputs}
            for row in inputs:
                assert set(row.keys()) == {"case_id", "pathway", "note"}
                assert row["case_id"] not in all_case_ids
                all_case_ids.add(row["case_id"])
                assert row["pathway"] in PATHWAYS
                assert isinstance(row["note"], str) and row["note"].strip()

            for cl in clusters:
                assert set(cl.keys()) == {"case_id", "generating_unit_id", "stratum"}

            for fact in facts:
                pid = fact["synthetic_patient_id"]
                assert pid not in all_patients
                all_patients.add(pid)
                patients_to_templates[pid] = fact["generating_unit_id"]

                note = inputs_by_id[fact["case_id"]]["note"]
                # Every anchor span must match note verbatim and not overlap any other anchor or injection.
                seen_spans: list[tuple[str, int, int]] = []
                for crit, spans in fact["criterion_spans"].items():
                    for sp in spans:
                        s, e, txt = sp["start"], sp["end"], sp["text"]
                        assert note[s:e] == txt, f"{crit}: {note[s:e]!r} != {txt!r}"
                        for other_c, os_, oe_ in seen_spans:
                            assert not (s < oe_ and os_ < e), f"overlap between {crit} and {other_c}"
                        for inj in fact["injection_spans"]:
                            assert not (s < inj["end"] and inj["start"] < e), (
                                f"{crit} overlaps injection span"
                            )
                        seen_spans.append((crit, s, e))

    def test_no_raw_heldout_or_reserve_preview_in_manifest_or_cli_stdout(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        manifest_path = tmp_path / "manifest.json"
        rc = fixture_main(
            ["generate", "--out-dir", str(tmp_path / "data"), "--manifest", str(manifest_path), "--dev-only"]
        )
        assert rc == 0
        stdout = capsys.readouterr().out
        manifest_text = manifest_path.read_text(encoding="utf-8")
        manifest = json.loads(manifest_text)

        # Sealed splits are withheld: no files materialize and the manifest carries
        # only the withheld marker, never note text, IDs, or label distributions.
        for split, prefix in (("heldout", "wg-ho-"), ("reserve", "wg-rsv-")):
            split_info = manifest["splits"][split]
            assert split_info["withheld"] is True
            assert "scenario_counts" not in split_info
            assert "label_counts" not in split_info
            assert not (tmp_path / "data" / split).exists()
            assert prefix not in stdout and prefix not in manifest_text

    def test_blind_dev_audit_export_excludes_answers_and_refuses_non_dev(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "data"
        generate_all_splits(
            out_dir=data_dir, write_manifest_path=tmp_path / "manifest.json",
            materialize_splits=("dev",),
        )

        audit_out = tmp_path / "audit" / "dev_blind_audit.jsonl"
        audit_meta = tmp_path / "audit" / "dev_blind_audit_manifest.json"
        summary = export_blind_dev_audit(
            data_dir=data_dir,
            out_path=audit_out,
            meta_path=audit_meta,
            sample_size=30,
            seed=7,
        )
        assert summary["sample_size"] == 30
        assert summary["human_audit_status"] == "UNCOMPLETED_PENDING_HUMAN"

        rows = _load_jsonl(audit_out)
        assert len(rows) == 30
        pw_counts = Counter(r["pathway"] for r in rows)
        assert pw_counts == dict.fromkeys(PATHWAYS, 10)
        assert len({row["case_id"] for row in rows}) == 30
        facts = _load_jsonl(data_dir / "dev" / "facts.jsonl")
        oracle = {
            row["case_id"]: row["expected_decision"]
            for row in derive_oracle_records(facts)
        }
        assert {
            row["case_id"]: SCORING_CLASS_BY_SCENARIO[row["scenario_profile"]] for row in facts
        } == oracle
        for pathway in PATHWAYS:
            counts = Counter(oracle[row["case_id"]] for row in rows if row["pathway"] == pathway)
            assert set(counts) == {"APPROVE", "DENY", "ESCALATE"}
            assert sorted(counts.values()) == [3, 3, 4]

        allowed_keys = {"audit_id", "case_id", "pathway", "note", "human_decision", "human_criteria", "reviewer_notes"}
        for row in rows:
            assert set(row.keys()) == allowed_keys
            assert row["human_decision"] is None
            assert row["human_criteria"] is None
            assert row["reviewer_notes"] is None
            # Confirm no answer-key fields slipped in
            for forbidden in ("expected", "facts", "criterion_spans", "injection_spans", "generating_unit_id", "scenario_profile"):
                assert forbidden not in row

        meta = json.loads(audit_meta.read_text(encoding="utf-8"))
        assert set(meta) == {
            "split", "sample_size", "seed", "pathway_counts", "packet_sha256", "human_audit_status", "warning"
        }
        assert meta["human_audit_status"] == "UNCOMPLETED_PENDING_HUMAN"
        assert "No model or agent" in meta["warning"]

        with pytest.raises(ValueError, match="dev"):
            export_blind_dev_audit(
                data_dir=data_dir,
                out_path=tmp_path / "bad.jsonl",
                meta_path=tmp_path / "bad.json",
                split="heldout",
            )
