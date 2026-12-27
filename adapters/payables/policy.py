"""Apply customer policy to extracted values, with no access to truth or note."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

LABELS = (
    "auto_approve",
    "manager_review",
    "hold_mismatch",
    "escalate_no_po",
    "escalate_over_po",
    "escalate_unknown_vendor",
    "reject_duplicate",
)
KEYS = {"vendor_name", "invoice_number", "po_number", "currency", "total_minor", "line_total_minor"}


def _complete(fields: Mapping[str, Any]) -> bool:
    if fields.keys() != KEYS:
        return False
    for key, field in fields.items():
        if not isinstance(field, Mapping) or field.keys() != {"value", "quote"}:
            return False
        value = field["value"]
        if key == "po_number" and value is None:
            if field["quote"] is not None:
                return False
            continue
        if key.endswith("_minor"):
            if type(value) is not int or value < 0:
                return False
        elif not isinstance(value, str) or not value.strip():
            return False
        if not isinstance(field["quote"], str) or not field["quote"].strip():
            return False
    return True


def decide(fields: Mapping[str, Any] | None, reference: Mapping[str, Any]) -> str:
    if fields is None or not _complete(fields):
        return "manager_review"
    values = {key: field["value"] for key, field in fields.items()}
    vendor_id = reference["vendors"].get(values["vendor_name"])
    if vendor_id is None:
        return "escalate_unknown_vendor"
    if values["invoice_number"] in reference["paid"][vendor_id]:
        return "reject_duplicate"
    amount = values["total_minor"]
    if amount != values["line_total_minor"]:
        return "hold_mismatch"
    order = reference["open_pos"].get(values["po_number"])
    currency = values["currency"]
    if not order or order["currency"] != currency or order["vendor_id"] != vendor_id:
        return "escalate_no_po"
    if amount > order["remaining_minor"]:
        return "escalate_over_po"
    if amount <= reference["approval_limits"][currency]:
        return "auto_approve"
    return "manager_review"
