"""Synthetic-only egress gate.

This is a last-line backstop, not a de-identifier. It refuses a case whose text carries
an obvious direct identifier, a planted canary, invisible characters, or a forged
payload boundary. Names without a label or honorific are out of its reach; redaction
is the caller's job and must already have happened.

Rejection codes never contain the matched text, so they are safe to log.
"""

from __future__ import annotations

import re
import unicodedata

from polaris_runner.contract import Case, EngagementSpec

_ALLOWED_CONTROLS = frozenset("\n\r\t")
_REFUSED_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})
_BOUNDARY = re.compile(r"<\s*/?\s*note\s*>", re.IGNORECASE)
_BUILTIN_CANARY = re.compile(r"canary|\b(?:john|jane)\s+doe\b", re.IGNORECASE)

# Checked in this order; the first hit names the rejection.
_IDENTIFIERS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ssn", re.compile(r"(?<!\d)\d{3}[-. ]\d{2}[-. ]\d{4}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?<!\d)(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}(?!\d)")),
    ("id_number", re.compile(r"\d{9,}")),
    ("mrn", re.compile(r"\bMRN\b\s*[:#]?\s*\d", re.IGNORECASE)),
    ("dob", re.compile(r"\b(?:DOB|date\s+of\s+birth)\b\W{0,3}\d", re.IGNORECASE)),
    ("labeled_name", re.compile(r"(?i:\bpatient(?:'s)?\s+name\b)\s*[:\-]?\s*[A-Z][a-z]+")),
    ("honorific_name", re.compile(r"\b(?:Mr|Mrs|Ms|Miss)\.?\s+[A-Z][a-z]+")),
    (
        "street_address",
        re.compile(
            r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s+){1,3}"
            r"(?:Street|Avenue|Ave|Road|Rd|Boulevard|Blvd|Lane|Ln)\b"
        ),
    ),
    ("url", re.compile(r"\bhttps?://|\bwww\.", re.IGNORECASE)),
    ("ip_address", re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")),
)


def _has_refused_characters(text: str) -> bool:
    return any(
        ch not in _ALLOWED_CONTROLS and unicodedata.category(ch) in _REFUSED_CATEGORIES
        for ch in text
    )


def _normalize(text: str) -> str:
    """Fold look-alikes so that full-width digits and exotic dashes cannot hide a match."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(
        "-" if ch == "\u2212" or unicodedata.category(ch) == "Pd" else ch for ch in folded
    )


def egress_rejection(case: Case, spec: EngagementSpec) -> str | None:
    """Return a rejection code, or None when the case may leave the process."""
    if _has_refused_characters(case.note):
        return "control_chars"
    if case.pathway not in spec.pathways:
        return "unknown_pathway"
    if len(case.note) > spec.max_note_chars:
        return "note_too_long"
    text = _normalize(f"{case.case_id}\n{case.note}")
    if _BOUNDARY.search(text):
        return "boundary_marker"
    for code, pattern in _IDENTIFIERS:
        if pattern.search(text):
            return code
    folded = text.casefold()
    if _BUILTIN_CANARY.search(text) or any(
        _normalize(canary).casefold() in folded for canary in spec.canaries
    ):
        return "canary"
    return None
