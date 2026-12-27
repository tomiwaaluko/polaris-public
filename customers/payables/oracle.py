"""Decide from generated facts before any document text is rendered."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Invoice:
    vendor_name: str
    invoice_number: str
    po_number: str | None
    currency: str
    total_minor: int
    items: tuple[tuple[str, int], ...]
    tax: int
    issued: date

    def fields(self) -> dict[str, Any]:
        return {
            "vendor_name": self.vendor_name,
            "invoice_number": self.invoice_number,
            "po_number": self.po_number,
            "currency": self.currency,
            "total_minor": self.total_minor,
            "line_total_minor": sum(amount for _, amount in self.items) + self.tax,
        }


def decide(invoice: Invoice, reference: dict[str, Any]) -> str:
    vendor = reference["vendors"].get(invoice.vendor_name)
    if invoice.invoice_number in reference["paid"].get(vendor, ()):
        return "reject_duplicate"
    if vendor is None:
        return "escalate_unknown_vendor"
    if invoice.total_minor != invoice.tax + sum(price for _, price in invoice.items):
        return "hold_mismatch"
    order = reference["open_pos"].get(invoice.po_number)
    if not order or (order["vendor_id"], order["currency"]) != (vendor, invoice.currency):
        return "escalate_no_po"
    if invoice.total_minor > order["remaining_minor"]:
        return "escalate_over_po"
    if invoice.total_minor > reference["approval_limits"][invoice.currency]:
        return "manager_review"
    return "auto_approve"
