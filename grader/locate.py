"""Deterministic quote-to-offset location.

Models are asked for exact quotations, not character offsets. This module turns a
quotation into ``[start, end)`` offsets in the source text, or says why it cannot.

Matching rules, in order:

1. The quote is canonicalized with ``grader.spans.normalize_span`` (Unicode NFC,
   whitespace runs collapsed to one space, stripped). An empty result is ``empty``.
2. The source text is canonicalized the same way, keeping a map from every
   canonical character back to the raw characters it came from.
3. Every occurrence of the canonical quote in the canonical text is a candidate,
   overlapping occurrences included. A candidate is kept only if the raw slice it
   maps back to canonicalizes to exactly the canonical quote.
4. No candidate is ``missing``. One candidate is ``found``. Several candidates are
   ``ambiguous`` unless the caller gives ``occurrence`` (1-based, in text order), the
   only disambiguator this module accepts. An ``occurrence`` out of range is
   ``missing``.

Nothing here guesses: no fuzzy matching, case folding or nearest-match fallback.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

from grader.spans import normalize_span

LocateStatus = Literal["found", "missing", "ambiguous", "empty"]


@dataclass(frozen=True)
class Located:
    """Outcome of locating one quotation."""

    status: LocateStatus
    start: int | None = None
    end: int | None = None
    candidates: tuple[tuple[int, int], ...] = ()

    @property
    def ok(self) -> bool:
        return self.status == "found"


def _clusters(text: str) -> list[tuple[int, int]]:
    """Split text into runs of one base character plus its combining marks."""
    spans: list[tuple[int, int]] = []
    start = 0
    for idx in range(1, len(text) + 1):
        if idx == len(text) or unicodedata.combining(text[idx]) == 0:
            spans.append((start, idx))
            start = idx
    return spans


def _canonical_with_map(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Canonicalize text like ``normalize_span`` (without the strip) and map back."""
    out: list[str] = []
    mapping: list[tuple[int, int]] = []
    in_space = False
    for start, end in _clusters(text):
        chunk = text[start:end]
        if chunk.isspace():
            if in_space:
                prev_start, _ = mapping[-1]
                mapping[-1] = (prev_start, end)
            else:
                out.append(" ")
                mapping.append((start, end))
                in_space = True
            continue
        in_space = False
        for char in unicodedata.normalize("NFC", chunk):
            out.append(char)
            mapping.append((start, end))
    return "".join(out), mapping


def locate_quote(text: str, quote: str, *, occurrence: int | None = None) -> Located:
    """Locate ``quote`` in ``text``; see the module docstring for the rules."""
    if not isinstance(text, str) or not isinstance(quote, str):
        return Located(status="missing")
    target = normalize_span(quote)
    if not target:
        return Located(status="empty")
    canonical, mapping = _canonical_with_map(text)
    found: list[tuple[int, int]] = []
    pos = canonical.find(target)
    while pos != -1:
        raw_start = mapping[pos][0]
        raw_end = mapping[pos + len(target) - 1][1]
        candidate = (raw_start, raw_end)
        if normalize_span(text[raw_start:raw_end]) == target and candidate not in found:
            found.append(candidate)
        pos = canonical.find(target, pos + 1)
    candidates = tuple(found)
    if not candidates:
        return Located(status="missing")
    if occurrence is not None:
        if isinstance(occurrence, bool) or not isinstance(occurrence, int):
            return Located(status="missing", candidates=candidates)
        if 1 <= occurrence <= len(candidates):
            start, end = candidates[occurrence - 1]
            return Located(status="found", start=start, end=end, candidates=candidates)
        return Located(status="missing", candidates=candidates)
    if len(candidates) > 1:
        return Located(status="ambiguous", candidates=candidates)
    start, end = candidates[0]
    return Located(status="found", start=start, end=end, candidates=candidates)
