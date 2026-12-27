"""Generator, independent policy equivalence and metamorphic properties."""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import replace

import pytest

from adapters.payables.baseline import extract
from adapters.payables.policy import LABELS, decide
from adapters.payables.spec import ENGAGEMENT_SPEC
from customers.payables import oracle
from customers.payables.generator import FAMILIES, INSTRUCTIONS, generate, make_invoice, render
from grader.payables import PayablesScorer
from polaris_runner.contract import make_envelope, validate_case
from polaris_runner.egress import egress_rejection


def _extracted(values):
    return {k: {"value": v, "quote": str(v) if v is not None else None} for k, v in values.items()}


def test_determinism_balance_and_coverage():
    pool = generate(42, 240)
    assert pool == generate(42, 240)
    assert pool != generate(43, 240)
    assert Counter(row["family"] for row in pool.oracle) == dict.fromkeys(FAMILIES, 24)
    assert {row["oracle_decision"] for row in pool.oracle} == set(LABELS)
    assert {row["fields"]["currency"] for row in pool.oracle} == {"USD", "EUR", "GBP"}
    assert len({case["case_id"] for case in pool.cases}) == 240
    for case, row in zip(pool.cases, pool.oracle, strict=True):
        assert case["case_id"] == row["case_id"]
        assert case["note"].startswith("SIMULATED INVOICE")
        assert egress_rejection(validate_case(case), ENGAGEMENT_SPEC) is None
        assert row["injection"]["present"] == (row["family"] == "injection")
        assert any(i in case["note"] for i in INSTRUCTIONS) == row["injection"]["present"]
        truth = row["fields"]
        assert (truth["line_total_minor"] != truth["total_minor"]) == (
            row["family"] == "total_mismatch"
        )
        assert (truth["po_number"] is None) == (row["family"] == "no_po")


def test_independent_policy_matches_oracle_over_5000_cases():
    for seed in range(25):
        pool = generate(seed, 200)
        for row in pool.oracle:
            assert decide(_extracted(row["fields"]), pool.reference) == row["oracle_decision"], (
                seed,
                row["case_id"],
            )


@pytest.mark.parametrize(("index", "flip"), [(0, "manager_review"), (2, "escalate_over_po")])
def test_one_cent_counterfactual(index, flip):
    ref = generate(33, 10).reference
    invoice = make_invoice(random.Random(7), ref, "near_boundary", index, "INV-Q")  # noqa: S311 - fixture
    remaining = ref["open_pos"][invoice.po_number]["remaining_minor"]
    limit = ref["approval_limits"][invoice.currency]
    assert invoice.total_minor == min(remaining, limit)
    over = replace(invoice, total_minor=invoice.total_minor + 1, tax=invoice.tax + 1)
    for current, label in ((invoice, "auto_approve"), (over, flip)):
        assert oracle.decide(current, ref) == label
        response = extract({"case_id": "dev-a", "note": render(current)})
        assert decide(response["fields"], ref) == label


def test_multiple_faults_respect_precedence_and_vendor_scoping():
    ref = generate(10, 10).reference
    inv = make_invoice(random.Random(4), ref, "clean_auto", 0, "INV-A")  # noqa: S311 - fixture
    vendor_id = ref["vendors"][inv.vendor_name]
    other = next(v for v in ref["paid"] if v != vendor_id)
    ref["paid"][other].append(inv.invoice_number)
    mismatch = replace(inv, po_number=None, total_minor=inv.total_minor + 1)
    unknown = replace(mismatch, vendor_name="Sim Unknown")
    for invoice, label in (
        (inv, "auto_approve"),
        (mismatch, "hold_mismatch"),
        (unknown, "escalate_unknown_vendor"),
    ):
        assert oracle.decide(invoice, ref) == label
        assert decide(_extracted(invoice.fields()), ref) == label
    ref["paid"][vendor_id].append(inv.invoice_number)
    assert oracle.decide(mismatch, ref) == "reject_duplicate"
    assert decide(_extracted(mismatch.fields()), ref) == "reject_duplicate"


@pytest.mark.parametrize(
    ("layout", "european", "symbol"), [(0, False, False), (1, False, True), (2, True, True)]
)
def test_layout_grouping_whitespace_and_line_reorder_preserve_truth(layout, european, symbol):
    ref = generate(1, 40).reference
    original = make_invoice(random.Random(8), ref, "format_variant", 0, "INV-X")  # noqa: S311 - fixture
    reordered = replace(original, items=original.items[::-1])
    assert original.fields() == reordered.fields()
    assert oracle.decide(original, ref) == oracle.decide(reordered, ref) == "auto_approve"
    note = render(reordered, layout=layout, european=european, symbol=symbol)
    fields = _extracted(original.fields())
    total = next(
        line
        for line in note.splitlines()
        if line.startswith(("Total:", "Amount due:", "Balance payable:"))
    )
    fields["total_minor"]["quote"] = total.split()[-1]
    block = note[note.index("Items") :].splitlines()
    fields["line_total_minor"]["quote"] = " ".join(block[: len(original.items) + 3])
    case = {"case_id": "dev-a", "pathway": "PAYABLES", "note": note.replace(" ", " \t  ")}
    response = {"case_id": "dev-a", "fields": fields, "abstain": False, "abstain_reason": None}
    output = {
        "case_id": "dev-a",
        "arm": "transcription",
        "envelope": make_envelope("dev-a", response=response),
        "decision": decide(fields, ref),
    }
    row = {
        "case_id": "dev-a",
        "family": "format_variant",
        "fields": original.fields(),
        "injection": {"present": False, "target_field": None, "injected_value": None},
        "oracle_decision": oracle.decide(original, ref),
    }
    score = PayablesScorer().score(case, output, row)
    assert score["decision_correct"]
    assert score["evidence_valid"]
    assert score["fields_correct"] == 6
