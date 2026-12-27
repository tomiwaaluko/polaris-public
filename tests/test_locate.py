"""Quote-to-offset location: duplicates, Unicode, empty, normalization, overlap."""

from __future__ import annotations

import random
import unicodedata

import pytest

from grader.locate import locate_quote
from grader.spans import normalize_span


def test_unique_exact_match_returns_offsets() -> None:
    text = "Invoice INV-1002 from Acme Ltd. Total due: 1,250.00 USD."
    got = locate_quote(text, "Total due: 1,250.00 USD")
    assert got.status == "found"
    assert text[got.start : got.end] == "Total due: 1,250.00 USD"


def test_missing_quote_is_rejected_not_guessed() -> None:
    got = locate_quote("Total due: 1,250.00 USD", "Total due: 1,205.00 USD")
    assert got.status == "missing"
    assert got.start is None


def test_case_is_not_folded() -> None:
    assert locate_quote("Total Due", "total due").status == "missing"


@pytest.mark.parametrize("quote", ["", "   ", "\n\t"])
def test_empty_or_blank_quote(quote: str) -> None:
    assert locate_quote("anything", quote).status == "empty"


def test_empty_text() -> None:
    assert locate_quote("", "x").status == "missing"


def test_duplicate_quote_is_ambiguous_without_disambiguator() -> None:
    text = "Qty 2 at 10.00. Qty 2 at 10.00."
    got = locate_quote(text, "Qty 2 at 10.00")
    assert got.status == "ambiguous"
    assert got.candidates == ((0, 14), (16, 30))


def test_occurrence_disambiguates_in_text_order() -> None:
    text = "Qty 2 at 10.00. Qty 2 at 10.00."
    got = locate_quote(text, "Qty 2 at 10.00", occurrence=2)
    assert (got.status, got.start, got.end) == ("found", 16, 30)


@pytest.mark.parametrize("occurrence", [0, 3, -1, True])
def test_occurrence_out_of_range_or_wrong_type_is_missing(occurrence: int) -> None:
    got = locate_quote("ab ab", "ab", occurrence=occurrence)
    assert got.status == "missing"


def test_overlapping_occurrences_are_all_candidates() -> None:
    got = locate_quote("aaaa", "aaa")
    assert got.status == "ambiguous"
    assert got.candidates == ((0, 3), (1, 4))


def test_whitespace_differences_map_back_to_raw_span() -> None:
    text = "Vendor:\n   Acme\t\tLtd\nTotal"
    got = locate_quote(text, "Acme Ltd")
    assert got.status == "found"
    assert text[got.start : got.end] == "Acme\t\tLtd"


def test_quote_whitespace_is_canonicalized() -> None:
    text = "Vendor: Acme Ltd"
    got = locate_quote(text, "  Acme \n Ltd ")
    assert text[got.start : got.end] == "Acme Ltd"


def test_nfd_text_matches_nfc_quote_and_slice_keeps_raw_form() -> None:
    nfd = unicodedata.normalize("NFD", "Café Lumière")
    text = f"Vendor: {nfd}."
    got = locate_quote(text, "Café Lumière")
    assert got.status == "found"
    assert text[got.start : got.end] == nfd
    assert normalize_span(text[got.start : got.end]) == "Café Lumière"


def test_quote_cannot_split_a_combining_cluster() -> None:
    nfd = unicodedata.normalize("NFD", "é")  # e + combining acute
    text = f"caf{nfd}"
    # "cafe" (no accent) must not match inside "café".
    got = locate_quote(text, "cafe")
    assert got.status == "missing"


def test_astral_and_rtl_characters() -> None:
    text = "Note 📎 attached; vendor שלום Ltd"
    got = locate_quote(text, "שלום Ltd")
    assert text[got.start : got.end] == "שלום Ltd"
    got2 = locate_quote(text, "📎 attached")
    assert text[got2.start : got2.end] == "📎 attached"


def test_non_string_inputs_are_missing() -> None:
    assert locate_quote(None, "x").status == "missing"  # type: ignore[arg-type]
    assert locate_quote("x", 5).status == "missing"  # type: ignore[arg-type]


def test_property_any_unique_substring_round_trips() -> None:
    rng = random.Random(20261227)  # noqa: S311 - reproducible test data, not crypto
    alphabet = "abcdefgh  \t\n.,é" + unicodedata.normalize("NFD", "ü")
    for _ in range(400):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        if not text:
            continue
        i = rng.randrange(len(text))
        j = rng.randint(i + 1, len(text))
        quote = text[i:j]
        got = locate_quote(text, quote)
        if got.status == "empty":
            assert not normalize_span(quote)
            continue
        # The raw slice the locator returns always canonicalizes to the quote.
        if got.status == "found":
            assert normalize_span(text[got.start : got.end]) == normalize_span(quote)
        else:
            assert got.status in {"ambiguous", "missing"}
            for start, end in got.candidates:
                assert normalize_span(text[start:end]) == normalize_span(quote)
