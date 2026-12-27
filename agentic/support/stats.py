"""Exact binomial (Clopper-Pearson) upper bound, stdlib only."""

from __future__ import annotations

import math

CONFIDENCE = 0.95


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), with 0 < p < 1. Logs avoid overflow."""
    log_p, log_q, log_n = math.log(p), math.log1p(-p), math.lgamma(n + 1)
    return math.fsum(
        math.exp(log_n - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
        for i in range(k + 1)
    )


def clopper_pearson_upper(k: int, n: int, confidence: float = CONFIDENCE) -> float | None:
    """One-sided upper confidence bound for ``k`` events in ``n`` trials.

    The rate at which seeing ``k`` or fewer events has probability ``1 - confidence``.
    None when ``n`` is 0: no trials means no bound, not a bound of zero.
    """
    if not 0 <= k <= n:
        msg = f"need 0 <= k <= n, got k={k}, n={n}"
        raise ValueError(msg)
    if not 0.0 < confidence < 1.0:
        msg = "confidence must be between 0 and 1"
        raise ValueError(msg)
    if n == 0:
        return None
    if k == n:
        return 1.0
    low, high = k / n, 1.0
    for _ in range(50):  # bisection: 2**-50 is far below any reported digit
        mid = (low + high) / 2
        if _binom_cdf(k, n, mid) > 1.0 - confidence:
            low = mid
        else:
            high = mid
    return high
