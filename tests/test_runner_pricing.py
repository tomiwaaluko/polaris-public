"""Usage-based cost from the documented price list (snapshot 2026-12-19).

Expected values are worked out by hand from
https://platform.claude.com/docs/en/about-claude/pricing, in pico-USD (1e-12 USD),
so that every assertion is exact integer arithmetic.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from anthropic.types import Usage
from test_runner_support import make_usage

from polaris_runner.pricing import (
    PICO_PER_USD,
    PRICE_SNAPSHOT_DATE,
    PRICE_SOURCE_URL,
    PRICES,
    UnknownUsageError,
    UsageCounts,
    cost_picousd,
    picousd_to_usd,
    usage_counts,
    usd_to_picousd,
    worst_case_picousd,
)

USD = PICO_PER_USD  # one dollar in pico-USD
MTOK = 1_000_000


def counts(**kw: int) -> UsageCounts:
    base = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_write_5m_tokens": 0,
        "cache_write_1h_tokens": 0,
        "cache_read_tokens": 0,
    }
    base.update(kw)
    return UsageCounts(us_inference=False, **base)


def sdk_usage(**overrides: Any) -> Usage:
    return Usage.model_validate(make_usage(**overrides))


# --- the table itself ----------------------------------------------------------------------


def test_snapshot_is_dated_and_sourced():
    assert PRICE_SNAPSHOT_DATE == "2026-12-19"
    assert PRICE_SOURCE_URL == "https://platform.claude.com/docs/en/about-claude/pricing"


def test_only_the_three_engagement_models_are_priced():
    assert set(PRICES) == {"claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"}


@pytest.mark.parametrize(
    ("model", "field", "usd_per_mtok"),
    [
        ("claude-haiku-5-5", "input_tokens", "0.10"),
        ("claude-haiku-5-5", "cache_write_5m_tokens", "0.125"),
        ("claude-haiku-5-5", "cache_write_1h_tokens", "0.20"),
        ("claude-haiku-5-5", "cache_read_tokens", "0.01"),
        ("claude-haiku-5-5", "output_tokens", "0.50"),
        ("claude-sonnet-5-5", "input_tokens", "2"),
        ("claude-sonnet-5-5", "cache_write_5m_tokens", "2.50"),
        ("claude-sonnet-5-5", "cache_write_1h_tokens", "4"),
        ("claude-sonnet-5-5", "cache_read_tokens", "0.10"),
        ("claude-sonnet-5-5", "output_tokens", "10"),
        ("claude-opus-5-5", "input_tokens", "4"),
        ("claude-opus-5-5", "cache_write_5m_tokens", "5"),
        ("claude-opus-5-5", "cache_write_1h_tokens", "8"),
        ("claude-opus-5-5", "cache_read_tokens", "0.20"),
        ("claude-opus-5-5", "output_tokens", "20"),
    ],
)
def test_standard_rates_match_the_published_table(model: str, field: str, usd_per_mtok: str):
    # A million tokens of one kind, 1,000 at a time so Haiku stays under its 100K tier.
    per_thousand = cost_picousd(model, counts(**{field: 1000}), batch=False)
    assert per_thousand * 1000 == usd_to_picousd(Decimal(usd_per_mtok))


@pytest.mark.parametrize(
    ("field", "usd_per_mtok"),
    [
        ("input_tokens", "0.50"),
        ("cache_write_5m_tokens", "0.625"),
        ("cache_write_1h_tokens", "1"),
        ("cache_read_tokens", "0.05"),
    ],
)
def test_haiku_long_context_rates_apply_above_100k_prompt_tokens(field: str, usd_per_mtok: str):
    cost = cost_picousd("claude-haiku-5-5", counts(**{field: MTOK}), batch=False)
    assert cost == usd_to_picousd(Decimal(usd_per_mtok))


def test_haiku_long_context_output_rate():
    usage = counts(input_tokens=100_001, output_tokens=MTOK)
    expected = usd_to_picousd(Decimal("2.50")) + 100_001 * 500_000
    assert cost_picousd("claude-haiku-5-5", usage, batch=False) == expected


def test_haiku_tier_boundary_is_strictly_over_100k_and_counts_cache_tokens():
    at = counts(input_tokens=40_000, cache_read_tokens=30_000, cache_write_5m_tokens=30_000)
    over = counts(input_tokens=40_001, cache_read_tokens=30_000, cache_write_5m_tokens=30_000)
    assert cost_picousd("claude-haiku-5-5", at, batch=False) == (
        40_000 * 100_000 + 30_000 * 10_000 + 30_000 * 125_000
    )
    assert cost_picousd("claude-haiku-5-5", over, batch=False) == (
        40_001 * 500_000 + 30_000 * 50_000 + 30_000 * 625_000
    )


def test_sonnet_and_opus_have_no_long_context_tier():
    for model in ("claude-sonnet-5-5", "claude-opus-5-5"):
        small = cost_picousd(model, counts(input_tokens=1000), batch=False)
        large = cost_picousd(model, counts(input_tokens=900_000), batch=False)
        assert large == small * 900


# --- worked examples ---------------------------------------------------------------------


def test_worked_example_haiku_sync_with_cache():
    usage = counts(
        input_tokens=1200,
        output_tokens=350,
        cache_write_5m_tokens=4000,
        cache_read_tokens=8000,
    )
    # 1200*0.10 + 350*0.50 + 4000*0.125 + 8000*0.01 = 875 micro-dollars-per-MTok units
    expected = 1200 * 100_000 + 350 * 500_000 + 4000 * 125_000 + 8000 * 10_000
    assert cost_picousd("claude-haiku-5-5", usage, batch=False) == expected == 875_000_000
    assert picousd_to_usd(expected) == Decimal("0.000875")


def test_batch_halves_every_category():
    usage = counts(
        input_tokens=1200, output_tokens=350, cache_write_1h_tokens=4000, cache_read_tokens=8000
    )
    standard = cost_picousd("claude-opus-5-5", usage, batch=False)
    assert cost_picousd("claude-opus-5-5", usage, batch=True) * 2 == standard


@pytest.mark.parametrize(
    ("model", "in_usd", "out_usd"),
    [
        ("claude-haiku-5-5", "0.05", "0.25"),
        ("claude-sonnet-5-5", "1", "5"),
        ("claude-opus-5-5", "2", "10"),
    ],
)
def test_batch_rates_match_the_published_batch_table(model: str, in_usd: str, out_usd: str):
    assert cost_picousd(model, counts(input_tokens=1000), batch=True) * 1000 == usd_to_picousd(
        Decimal(in_usd)
    )
    assert cost_picousd(model, counts(output_tokens=1000), batch=True) * 1000 == usd_to_picousd(
        Decimal(out_usd)
    )


def test_us_inference_geo_adds_ten_percent_rounded_up():
    base = counts(input_tokens=1000, output_tokens=1)
    us = UsageCounts(
        input_tokens=1000,
        output_tokens=1,
        cache_write_5m_tokens=0,
        cache_write_1h_tokens=0,
        cache_read_tokens=0,
        us_inference=True,
    )
    plain = cost_picousd("claude-haiku-5-5", base, batch=False)
    assert plain == 100_500_000
    assert cost_picousd("claude-haiku-5-5", us, batch=False) == 110_550_000


def test_unpriced_model_is_refused():
    with pytest.raises(KeyError, match="claude-haiku-4-5"):
        cost_picousd("claude-haiku-4-5", counts(input_tokens=1), batch=False)


# --- reading the SDK usage object ------------------------------------------------------------


def test_usage_counts_reads_plain_usage():
    got = usage_counts(sdk_usage(input_tokens=11, output_tokens=7))
    assert got == counts(input_tokens=11, output_tokens=7)


def test_usage_counts_uses_the_ttl_breakdown_when_present():
    usage = sdk_usage(
        cache_creation_input_tokens=500,
        cache_read_input_tokens=40,
        cache_creation={"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 200},
    )
    got = usage_counts(usage)
    assert (got.cache_write_5m_tokens, got.cache_write_1h_tokens, got.cache_read_tokens) == (
        300,
        200,
        40,
    )


def test_cache_writes_without_a_breakdown_are_priced_at_the_dearer_one_hour_rate():
    got = usage_counts(sdk_usage(cache_creation_input_tokens=500))
    assert (got.cache_write_5m_tokens, got.cache_write_1h_tokens) == (0, 500)


def test_cache_writes_missing_from_the_breakdown_are_priced_at_the_one_hour_rate():
    usage = sdk_usage(
        cache_creation_input_tokens=500,
        cache_creation={"ephemeral_5m_input_tokens": 300, "ephemeral_1h_input_tokens": 0},
    )
    got = usage_counts(usage)
    assert (got.cache_write_5m_tokens, got.cache_write_1h_tokens) == (300, 200)


def test_us_inference_is_read_from_usage():
    assert usage_counts(sdk_usage(inference_geo="us")).us_inference is True
    assert usage_counts(sdk_usage(inference_geo="global")).us_inference is False
    assert usage_counts(sdk_usage()).us_inference is False


def test_unrecognized_inference_geo_is_priced_conservatively_as_us():
    assert usage_counts(sdk_usage(inference_geo="eu")).us_inference is True


@pytest.mark.parametrize(
    "usage",
    [
        None,
        object(),
        Usage.model_construct(input_tokens=None, output_tokens=5),
        Usage.model_construct(input_tokens=5, output_tokens=None),
        Usage.model_construct(input_tokens=-1, output_tokens=5),
        Usage.model_construct(input_tokens=5, output_tokens="7"),
        Usage.model_construct(input_tokens=True, output_tokens=5),
        Usage.model_construct(input_tokens=5, output_tokens=5, cache_read_input_tokens=-2),
        Usage.model_construct(input_tokens=5, output_tokens=5, service_tier="priority"),
        Usage.model_construct(input_tokens=5, output_tokens=5, speed="fast"),
    ],
)
def test_usage_that_cannot_be_priced_raises(usage: Any):
    with pytest.raises(UnknownUsageError):
        usage_counts(usage)


def test_server_tool_usage_cannot_be_priced():
    usage = sdk_usage(server_tool_use={"web_search_requests": 1, "web_fetch_requests": 0})
    with pytest.raises(UnknownUsageError, match="server tool"):
        usage_counts(usage)


# --- worst case for reservations ---------------------------------------------------------------


def test_worst_case_covers_input_at_the_dearest_rate_plus_full_max_tokens():
    got = worst_case_picousd(
        "claude-sonnet-5-5", input_token_bound=10_000, max_tokens=2000, batch=False, cache="off"
    )
    plain = 10_000 * 2_000_000 + 2000 * 10_000_000
    assert got == plain * 11 // 10  # always assumes the 1.1x US-inference multiplier


@pytest.mark.parametrize(
    ("cache", "rate"), [("off", 2_000_000), ("5m", 2_500_000), ("1h", 4_000_000)]
)
def test_worst_case_assumes_every_input_token_is_a_cache_write(cache: str, rate: int):
    got = worst_case_picousd(
        "claude-sonnet-5-5", input_token_bound=1000, max_tokens=0, batch=False, cache=cache
    )
    assert got == 1000 * rate * 11 // 10


def test_worst_case_batch_is_half():
    kwargs = {"input_token_bound": 4000, "max_tokens": 1000, "cache": "5m"}
    sync = worst_case_picousd("claude-opus-5-5", batch=False, **kwargs)
    assert worst_case_picousd("claude-opus-5-5", batch=True, **kwargs) * 2 == sync


def test_worst_case_uses_haiku_long_context_rates_when_the_bound_exceeds_100k():
    under = worst_case_picousd(
        "claude-haiku-5-5", input_token_bound=100_000, max_tokens=100, batch=False, cache="off"
    )
    over = worst_case_picousd(
        "claude-haiku-5-5", input_token_bound=100_001, max_tokens=100, batch=False, cache="off"
    )
    assert under == (100_000 * 100_000 + 100 * 500_000) * 11 // 10
    assert over == -(-(100_001 * 500_000 + 100 * 2_500_000) * 11 // 10)


def test_worst_case_never_undercuts_the_actual_cost_of_a_request_within_its_bounds():
    for model in PRICES:
        for cache in ("off", "5m", "1h"):
            for batch in (False, True):
                bound, max_tokens = 5000, 800
                reserve = worst_case_picousd(
                    model, input_token_bound=bound, max_tokens=max_tokens, batch=batch, cache=cache
                )
                write_field = {
                    "off": "input_tokens",
                    "5m": "cache_write_5m_tokens",
                    "1h": "cache_write_1h_tokens",
                }[cache]
                worst_actual = UsageCounts(
                    input_tokens=0,
                    output_tokens=max_tokens,
                    cache_write_5m_tokens=0,
                    cache_write_1h_tokens=0,
                    cache_read_tokens=0,
                    us_inference=True,
                )
                worst_actual = worst_actual._replace(**{write_field: bound})
                assert reserve >= cost_picousd(model, worst_actual, batch=batch)


@pytest.mark.parametrize("bad", [-1, 1.5, True, None])
def test_worst_case_rejects_bad_bounds(bad: Any):
    with pytest.raises(ValueError, match="non-negative"):
        worst_case_picousd(
            "claude-haiku-5-5", input_token_bound=bad, max_tokens=10, batch=False, cache="off"
        )


def test_worst_case_rejects_unknown_cache_mode():
    with pytest.raises(ValueError, match="cache"):
        worst_case_picousd(
            "claude-haiku-5-5", input_token_bound=1, max_tokens=1, batch=False, cache="forever"
        )


# --- money helpers ---------------------------------------------------------------------------


def test_usd_conversions_round_trip_exactly():
    assert usd_to_picousd(Decimal(10)) == 10 * USD
    assert picousd_to_usd(10 * USD) == Decimal(10)
    assert picousd_to_usd(1) == Decimal("0.000000000001")


def test_usd_to_picousd_refuses_sub_pico_amounts_and_floats():
    with pytest.raises(ValueError, match="pico"):
        usd_to_picousd(Decimal("0.0000000000001"))
    with pytest.raises(TypeError):
        usd_to_picousd(0.1)  # type: ignore[arg-type]
