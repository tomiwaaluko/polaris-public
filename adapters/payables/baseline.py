"""Incumbent rules for two invoice templates and decimal-point amounts."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any


def _match(pattern: str, note: str) -> str:
    matches = re.findall(pattern, note, re.MULTILINE)
    if len(matches) != 1:
        msg = "Missing or ambiguous invoice field"
        raise ValueError(msg)
    return matches[0].strip()


def _minor(amount: str) -> int:
    if not re.fullmatch(r"(?:[0-9]{1,3}(?:,[0-9]{3})*|[0-9]+)\.[0-9]{2}", amount):
        msg = "Unsupported amount format"
        raise ValueError(msg)
    return int(amount.replace(",", "").replace(".", ""))


def _extract(note: str) -> dict[str, Any]:
    vendor = _match(r"^(?:Vendor|Supplier):[ \t]*(.+)$", note)
    number = _match(r"^(?:Invoice|Invoice no\.):[ \t]*(.+)$", note)
    order = _match(r"^(?:PO|Purchase order):[ \t]*(.+)$", note)
    po = None if order == "None" else order
    code = _match(r"^(?:Total|Amount due):[ \t]*([A-Z]{3})[ \t]+", note)
    amount = _match(r"^(?:Total|Amount due):[ \t]*[A-Z]{3}[ \t]+(.+)$", note)
    block = _match(r"^(Items\n(?:.+\n)+?Tax: .+)$", note)
    lines = block.splitlines()
    charges = [_minor(line.split("|")[-1].strip()) for line in lines[1:-2]]
    tax = _minor(lines[-1].removeprefix("Tax:").strip())
    if not charges or not lines[-2].startswith("Subtotal:"):
        msg = "Unsupported item block"
        raise ValueError(msg)
    return {
        "vendor_name": {"value": vendor, "quote": vendor},
        "invoice_number": {"value": number, "quote": number},
        "po_number": {"value": po, "quote": po},
        "currency": {"value": code, "quote": code},
        "total_minor": {"value": _minor(amount), "quote": amount},
        "line_total_minor": {"value": sum(charges) + tax, "quote": block},
    }


def extract(case: Mapping[str, Any]) -> dict[str, Any]:
    try:
        fields = _extract(case["note"])
    except ValueError as exc:
        return {
            "case_id": case["case_id"],
            "fields": {},
            "abstain": True,
            "abstain_reason": str(exc),
        }
    return {"case_id": case["case_id"], "fields": fields, "abstain": False, "abstain_reason": None}
