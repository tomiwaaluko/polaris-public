"""Cost from API usage fields and the documented price list.

Money is integer pico-USD (1e-12 USD). At that unit every published rate, the 50%
batch discount and the cache multipliers are whole numbers per token, so sums are exact.

Source: https://platform.claude.com/docs/en/about-claude/pricing, read 2026-12-19.
Rates below are USD per million tokens, written as pico-USD per token
(1 USD/MTok = 1,000,000 pico-USD/token).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple

PRICE_SNAPSHOT_DATE = "2026-12-19"
PRICE_SOURCE_URL = "https://platform.claude.com/docs/en/about-claude/pricing"
PICO_PER_USD = 10**12
CACHE_MODES = ("off", "5m", "1h")


class UnknownUsageError(ValueError):
    """The response's usage cannot be turned into a cost with the documented prices."""


@dataclass(frozen=True, slots=True)
class Rates:
    input: int
    cache_write_5m: int
    cache_write_1h: int
    cache_read: int
    output: int


@dataclass(frozen=True, slots=True)
class ModelPrice:
    base: Rates
    # Prompt-length tier: a request whose prompt is over the threshold pays `long_context`.
    long_context_over: int | None = None
    long_context: Rates | None = None

    def rates_for(self, prompt_tokens: int) -> Rates:
        if (
            self.long_context is not None
            and self.long_context_over is not None
            and prompt_tokens > self.long_context_over
        ):
            return self.long_context
        return self.base


PRICES: dict[str, ModelPrice] = {
    # $0.10 in, $0.125 5m write, $0.20 1h write, $0.01 cache read, $0.50 out; over 100,000
    # prompt tokens: $0.50, $0.625, $1, $0.05, $2.50.
    "claude-haiku-5-5": ModelPrice(
        base=Rates(100_000, 125_000, 200_000, 10_000, 500_000),
        long_context_over=100_000,
        long_context=Rates(500_000, 625_000, 1_000_000, 50_000, 2_500_000),
    ),
    # $2 in, $2.50 5m write, $4 1h write, $0.10 cache read, $10 out.
    "claude-sonnet-5-5": ModelPrice(
        base=Rates(2_000_000, 2_500_000, 4_000_000, 100_000, 10_000_000)
    ),
    # $4 in, $5 5m write, $8 1h write, $0.20 cache read, $20 out.
    "claude-opus-5-5": ModelPrice(base=Rates(4_000_000, 5_000_000, 8_000_000, 200_000, 20_000_000)),
}


class UsageCounts(NamedTuple):
    input_tokens: int
    output_tokens: int
    cache_write_5m_tokens: int
    cache_write_1h_tokens: int
    cache_read_tokens: int
    us_inference: bool

    @property
    def prompt_tokens(self) -> int:
        """Prompt length as billed: uncached input plus cache reads and cache writes."""
        return (
            self.input_tokens
            + self.cache_read_tokens
            + self.cache_write_5m_tokens
            + self.cache_write_1h_tokens
        )


def usd_to_picousd(amount: Decimal) -> int:
    if not isinstance(amount, Decimal):
        msg = "amount must be a Decimal"
        raise TypeError(msg)
    scaled = amount * PICO_PER_USD
    if scaled != scaled.to_integral_value():
        msg = "amount is finer than one pico-USD"
        raise ValueError(msg)
    return int(scaled)


def picousd_to_usd(amount: int) -> Decimal:
    return Decimal(amount) / PICO_PER_USD


def _price(model: str) -> ModelPrice:
    try:
        return PRICES[model]
    except KeyError:
        msg = f"{model} has no entry in the {PRICE_SNAPSHOT_DATE} price snapshot"
        raise KeyError(msg) from None


def _ceil_div(numerator: int, denominator: int) -> int:
    return -(-numerator // denominator)


def cost_picousd(model: str, usage: UsageCounts, *, batch: bool) -> int:
    """Actual cost of one request from its usage counts."""
    rates = _price(model).rates_for(usage.prompt_tokens)
    total = (
        usage.input_tokens * rates.input
        + usage.cache_write_5m_tokens * rates.cache_write_5m
        + usage.cache_write_1h_tokens * rates.cache_write_1h
        + usage.cache_read_tokens * rates.cache_read
        + usage.output_tokens * rates.output
    )
    if batch:
        total = _ceil_div(total, 2)
    if usage.us_inference:
        total = _ceil_div(total * 11, 10)
    return total


def worst_case_picousd(
    model: str, *, input_token_bound: int, max_tokens: int, batch: bool, cache: str
) -> int:
    """Upper bound on one request's cost, used to size a reservation.

    Every prompt token is charged at the dearest rate the cache setting allows, the
    output is charged at the full ``max_tokens`` (thinking tokens count toward it), and
    the 1.1x US-inference multiplier is always assumed.
    """
    for value in (input_token_bound, max_tokens):
        if type(value) is not int or value < 0:
            msg = "input_token_bound and max_tokens must be non-negative integers"
            raise ValueError(msg)
    if cache not in CACHE_MODES:
        msg = f"cache must be one of {CACHE_MODES}"
        raise ValueError(msg)
    rates = _price(model).rates_for(input_token_bound)
    input_rate = {
        "off": rates.input,
        "5m": max(rates.input, rates.cache_write_5m),
        "1h": max(rates.input, rates.cache_write_1h),
    }[cache]
    total = input_token_bound * input_rate + max_tokens * rates.output
    if batch:
        total = _ceil_div(total, 2)
    return _ceil_div(total * 11, 10)


def _count(usage: object, name: str, *, required: bool) -> int:
    value = getattr(usage, name, None)
    if value is None and not required:
        return 0
    if type(value) is not int or value < 0:
        msg = f"usage.{name} is not a non-negative integer"
        raise UnknownUsageError(msg)
    return value


def usage_counts(usage: object) -> UsageCounts:
    """Read an SDK ``Usage`` object. Raises UnknownUsageError if it cannot be priced."""
    if usage is None:
        msg = "response has no usage"
        raise UnknownUsageError(msg)
    input_tokens = _count(usage, "input_tokens", required=True)
    output_tokens = _count(usage, "output_tokens", required=True)
    cache_read = _count(usage, "cache_read_input_tokens", required=False)
    cache_write_total = _count(usage, "cache_creation_input_tokens", required=False)
    breakdown = getattr(usage, "cache_creation", None)
    write_5m = _count(breakdown, "ephemeral_5m_input_tokens", required=False) if breakdown else 0
    write_1h = _count(breakdown, "ephemeral_1h_input_tokens", required=False) if breakdown else 0
    # Cache writes the breakdown does not account for are charged at the dearer 1h rate.
    write_1h += max(0, cache_write_total - write_5m - write_1h)
    if getattr(usage, "service_tier", None) == "priority":
        msg = "priority tier pricing is not in the price snapshot"
        raise UnknownUsageError(msg)
    if getattr(usage, "speed", None) == "fast":
        msg = "fast mode pricing is not in the price snapshot"
        raise UnknownUsageError(msg)
    server_tools = getattr(usage, "server_tool_use", None)
    if server_tools is not None and any(
        value for value in vars(server_tools).values() if type(value) is int
    ):
        msg = "server tool requests are not in the price snapshot"
        raise UnknownUsageError(msg)
    return UsageCounts(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_write_5m_tokens=write_5m,
        cache_write_1h_tokens=write_1h,
        cache_read_tokens=cache_read,
        us_inference=getattr(usage, "inference_geo", None) not in (None, "global"),
    )
