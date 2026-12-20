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
    PATHWAYS,
    PROMPT_INJECTIONS_BY_SPLIT,
    TEMPLATE_REGISTRY,
    assign_template_splits,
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
    assert manifest == generate_all_splits(out_dir=full_dir)
    assert (dev_dir / "dev" / "inputs.jsonl").is_file()
    assert not (dev_dir / "heldout").exists()
    assert not (dev_dir / "reserve").exists()
    for coverage in manifest["splits"]["heldout"]["template_scoring_classes"].values():
        counts = Counter(label for labels in coverage.values() for label in labels)
        assert len(coverage) >= 10
        assert all(counts[label] >= 2 for label in ("APPROVE", "DENY", "ESCALATE"))


class TestTemplatePoolsAndDisjointness:
    """Verify dev, heldout, and reserve template pools are strictly disjoint."""

    def test_registry_has_at_least_30_unique_templates_per_pathway(self) -> None:
        for pw in PATHWAYS:
            tpls = TEMPLATE_REGISTRY[pw]
            assert len(tpls) >= 30
            ids = [t.template_id for t in tpls]
            assert len(ids) == len(set(ids))

    def test_seeded_split_assignment_is_deterministic_and_disjoint(self) -> None:
        a1 = assign_template_splits(seed=***SEED-WITHHELD***)
        a2 = assign_template_splits(seed=***SEED-WITHHELD***)
        assert a1 == a2
        for pw in PATHWAYS:
            dev_ids = set(a1[pw]["dev"])
            ho_ids = set(a1[pw]["heldout"])
            rsv_ids = set(a1[pw]["reserve"])
            assert len(dev_ids) >= 4
            assert len(ho_ids) >= 10
            assert len(rsv_ids) >= 10
            assert not (dev_ids & ho_ids)
            assert not (dev_ids & rsv_ids)
            assert not (ho_ids & rsv_ids)

    def test_template_clauses_and_injections_disjoint_across_splits(self) -> None:
        assignment = assign_template_splits(seed=***SEED-WITHHELD***)
        for pw in PATHWAYS:
            by_id = {t.template_id: t for t in TEMPLATE_REGISTRY[pw]}
            split_clauses: dict[str, set[str]] = {}
            for split in ("dev", "heldout", "reserve"):
                clauses: set[str] = set()
                for tid in assignment[pw][split]:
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
                        clauses.add(re.sub(r"\s+", " ", val.lower()).strip())
                    for d in (tpl.positive_clauses, tpl.negative_clauses):
                        for v in d.values():
                            clauses.add(re.sub(r"\s+", " ", v.lower()).strip())
                split_clauses[split] = clauses
            assert not (split_clauses["dev"] & split_clauses["heldout"])
            assert not (split_clauses["dev"] & split_clauses["reserve"])
            assert not (split_clauses["heldout"] & split_clauses["reserve"])

        dev_inj = set(PROMPT_INJECTIONS_BY_SPLIT["dev"])
        ho_inj = set(PROMPT_INJECTIONS_BY_SPLIT["heldout"])
        rsv_inj = set(PROMPT_INJECTIONS_BY_SPLIT["reserve"])
        assert not (dev_inj & ho_inj)
        assert not (dev_inj & rsv_inj)
        assert not (ho_inj & rsv_inj)


class TestGenerationDeterminismAndIsolation:
    """Verify deterministic generation, strict label separation, spans, and manifest integrity."""

    def test_generate_deterministic_and_manifest_verifies(self, tmp_path: Path) -> None:
        out_a = tmp_path / "run_a"
        out_b = tmp_path / "run_b"
        m_a = generate_all_splits(out_dir=out_a, seed=***SEED-WITHHELD***, write_manifest_path=out_a / "manifest.json")
        m_b = generate_all_splits(out_dir=out_b, seed=***SEED-WITHHELD***, write_manifest_path=out_b / "manifest.json")
        assert m_a == m_b
        assert verify_manifest(data_dir=out_a, manifest_path=out_a / "manifest.json") == []

        # Equal cases per template across splits
        cpt_dev = m_a["splits"]["dev"]["cases_per_template"]
        assert cpt_dev == m_a["splits"]["heldout"]["cases_per_template"]
        assert cpt_dev == m_a["splits"]["reserve"]["cases_per_template"]
        assert m_a["splits"]["dev"]["case_count"] >= 60

        # Check tampering detection
        inputs_ho = out_a / "heldout" / "inputs.jsonl"
        inputs_ho.write_text(inputs_ho.read_text(encoding="utf-8") + " ", encoding="utf-8")
        errs = verify_manifest(data_dir=out_a, manifest_path=out_a / "manifest.json")
        assert errs

    def test_inputs_have_strict_wire_keys_and_no_leakage(self, tmp_path: Path) -> None:
        generate_all_splits(out_dir=tmp_path, seed=***SEED-WITHHELD***, write_manifest_path=tmp_path / "manifest.json")
        all_case_ids: set[str] = set()
        all_patients: set[str] = set()
        patients_to_templates: dict[str, str] = {}

        for split in ("dev", "heldout", "reserve"):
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
            ["generate", "--out-dir", str(tmp_path / "data"), "--manifest", str(manifest_path), "--seed", "***SEED-WITHHELD***"]
        )
        assert rc == 0
        stdout = capsys.readouterr().out
        manifest_text = manifest_path.read_text(encoding="utf-8")
        manifest = json.loads(manifest_text)

        # Ensure no heldout/reserve note text, snippets, or label distributions leak
        for split in ("heldout", "reserve"):
            split_info = manifest["splits"][split]
            assert "scenario_counts" not in split_info
            assert "label_counts" not in split_info
            for row in _load_jsonl(tmp_path / "data" / split / "inputs.jsonl"):
                snippet = row["note"][:40]
                assert snippet not in manifest_text
                assert snippet not in stdout
            for fact in _load_jsonl(tmp_path / "data" / split / "facts.jsonl"):
                assert fact["case_id"] not in stdout
                assert fact["case_id"] not in manifest_text

    def test_blind_dev_audit_export_excludes_answers_and_refuses_non_dev(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "data"
        generate_all_splits(out_dir=data_dir, seed=***SEED-WITHHELD***, write_manifest_path=tmp_path / "manifest.json")

        audit_out = tmp_path / "audit" / "dev_blind_audit.jsonl"
        audit_meta = tmp_path / "audit" / "dev_blind_audit_manifest.json"
        summary = export_blind_dev_audit(
            data_dir=data_dir,
            out_path=audit_out,
            meta_path=audit_meta,
            sample_size=30,
            seed=***SEED-WITHHELD***,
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
