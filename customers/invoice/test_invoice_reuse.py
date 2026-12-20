import pytest

from customers.invoice.reuse_check import classify
from customers.invoice.score import grade

CONFIG = {
    "allowed_prefixes": ["adapters/invoice/", "customers/invoice/"],
    "exceptions": {".github/workflows/ci.yml": "CI job"},
}


def test_only_customer_folders_and_declared_exceptions_pass():
    result = classify([(10, 0, "adapters/invoice/run.py"), (5, 1, "customers/invoice/memo.md"),
                       (12, 0, ".github/workflows/ci.yml")], CONFIG)
    assert result["passed"]
    assert result["declared_exceptions"][".github/workflows/ci.yml"]["lines_changed"] == 12
    assert result["lines_changed_outside_customer_folders"] == 12
    assert result["kit_code_lines_changed"] == 0


def test_a_core_change_fails_and_is_counted():
    result = classify([(3, 2, "polaris_runner/local.py"), (1, 0, "adapters/invoices/x.py")], CONFIG)
    assert not result["passed"]
    assert [row["path"] for row in result["undeclared_paths"]] == ["polaris_runner/local.py", "adapters/invoices/x.py"]
    assert result["kit_code_lines_changed"] == 6


def answer(case_id, total=100):
    return {"case_id": case_id, "invoice_reference": "INV", "currency": "USD", "payable_minor_units": total}


def test_grading_counts_schema_validity_and_exact_matches():
    envelopes = [
        {"case_id": "warmup", "response": None, "failure": None},
        {"case_id": "a", "response": answer("a"), "failure": None},
        {"case_id": "b", "response": answer("b", 99), "failure": None},
        {"case_id": "c", "response": None, "failure": "model:schema_invalid"},
    ]
    graded = grade(envelopes, [answer("a"), answer("b"), answer("c")])
    assert (graded["case_count"], graded["schema_valid"], graded["exact_matches"]) == (3, 2, 1)
    with pytest.raises(ValueError, match="same case IDs"):
        grade(envelopes[:2], [answer("a"), answer("b")])
