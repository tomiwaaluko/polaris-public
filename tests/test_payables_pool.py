"""Split integrity, sealing safeguards and candidate access."""

from __future__ import annotations

import builtins
import hashlib
import json
from pathlib import Path

import pytest

from customers.payables import cli
from evalkit.workloads.payables import DEV_DIR, WORKLOAD, load_oracle, valid_manifest


def test_committed_fixture_rebuild_and_hashes(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "DEV_DIR", tmp_path)
    cli.main(["build-dev"])
    output = json.loads(capsys.readouterr().out)
    assert output == cli.verify(DEV_DIR)
    for name in (*cli.FILES, "manifest.json"):
        assert (tmp_path / name).read_bytes() == (DEV_DIR / name).read_bytes()
    (tmp_path / "cases.jsonl").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="Digest mismatch"):
        cli.verify(tmp_path)


STRONG_TEST_SEED = "0f" * 32  # test-only, 64 hex characters


@pytest.mark.parametrize(
    ("seed", "message"),
    [
        ("", "POLARIS_SEAL_SEED is required"),
        ("test-only", "at least 32 hex characters"),
        ("0123456789abcdef", "at least 32 hex characters"),
        ("z" * 64, "at least 32 hex characters"),
        (STRONG_TEST_SEED, "inside a git repository"),
    ],
)
def test_sealing_refuses_weak_or_missing_seed_or_internal_directory(
    seed, message, monkeypatch, capsys
):
    if seed:
        monkeypatch.setenv("POLARIS_SEAL_SEED", seed)
    else:
        monkeypatch.delenv("POLARIS_SEAL_SEED", raising=False)
    dest = DEV_DIR / ".." / "disallowed"
    with pytest.raises(SystemExit) as error:
        cli.main(["seal", "--out", str(dest), "--n", "240"])
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert not captured.out
    if seed:
        assert seed not in captured.err
    assert message in captured.err
    assert not dest.exists()


def test_seal_serialization_in_memory_only():
    seed = "test-only"
    payload = cli._payload("confirm", seed, 240)
    assert payload == cli._payload("confirm", seed, 240)
    assert all(seed.encode() not in raw for raw in payload.values())
    manifest = json.loads(payload["manifest.json"])
    assert manifest["seed_commitment"] == hashlib.sha256(b"polaris-seal-v1:test-only").hexdigest()
    assert manifest["split"] == "confirm"
    assert manifest["files"] == {key: hashlib.sha256(payload[key]).hexdigest() for key in cli.FILES}
    cases = [json.loads(line) for line in payload["cases.jsonl"].splitlines()]
    assert len(cases) == 240
    assert all(case["case_id"].startswith("confirm-") for case in cases)
    assert {case["case_id"] for case in cases}.isdisjoint(load_oracle(DEV_DIR))


def test_confirm_never_falls_back_to_dev(monkeypatch):
    monkeypatch.delenv("POLARIS_SEALED_DIR", raising=False)
    assert WORKLOAD.info().splits == {"dev": 60}
    with pytest.raises(ValueError, match="POLARIS_SEALED_DIR"):
        WORKLOAD.cases("confirm")
    monkeypatch.setenv("POLARIS_SEALED_DIR", str(DEV_DIR))
    with pytest.raises(ValueError, match="outside"):
        WORKLOAD.cases("confirm")
    with pytest.raises(ValueError, match="split"):
        WORKLOAD.cases("unknown")


def test_candidate_reads_only_public_inputs(monkeypatch):
    monkeypatch.delenv("POLARIS_SEALED_DIR", raising=False)
    reads = set()

    def guard(original):
        def checked(path, *args, **kwargs):
            assert Path(path).name in {"cases.jsonl", "reference.json"}
            reads.add(Path(path).name)
            return original(path, *args, **kwargs)

        return checked

    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", guard(builtins.open))
        patch.setattr(Path, "open", guard(Path.open))
        patch.setattr(Path, "read_text", guard(Path.read_text))
        info = WORKLOAD.info()
        for case in WORKLOAD.cases("dev"):
            assert set(case) == {"case_id", "pathway", "note"}
            assert WORKLOAD.decide(case, WORKLOAD.baseline(case)) in info.decision_labels
        assert WORKLOAD.engagement_spec().pathways == {"PAYABLES"}
        with pytest.raises(AssertionError):
            load_oracle(DEV_DIR)
    assert reads == {"cases.jsonl", "reference.json"}
    assert (
        info.fixture_sha256["dev"]
        == hashlib.sha256((DEV_DIR / "cases.jsonl").read_bytes()).hexdigest()
    )


def test_payables_manifest_needs_commitment_and_exact_file_set():
    manifest = json.loads((DEV_DIR / "manifest.json").read_text(encoding="utf-8"))
    assert valid_manifest(manifest)
    assert not valid_manifest({**manifest, "seed_commitment": "absent"})
    del manifest["files"]["reference.json"]
    assert not valid_manifest(manifest)
