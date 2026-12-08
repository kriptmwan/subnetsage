"""Momentum ranking + a precisely defined backtest baseline.

Momentum: rank subnets by their 30-day price return (Taoswap
``price_evolution_d_30`` from the list endpoint, or computed from daily
candles). Subnets with no 30-day return are excluded, and the
surviving-set size is reported — the rank is only meaningful over the
surviving set.

Backtest baseline (see docs/backtest.md for the full definition and
limits): at each rebalance date ``t`` (every 30 days from the first
candle date), rank subnets by their prior-30-day return using ONLY
candles with ``time <= t``; buy the top ``top_n`` equal-weight; hold
over ``(t, t+30d]``; benchmark is equal-weight all surviving subnets.
The final incomplete window is dropped. Returns are reported per
window and in total. The output carries
``"interpretation": "historical_baseline_not_forecast"`` — backtest
returns are never presented as expected returns, and the baseline is
an upper bound on a frictionless strategy (no fees, no slippage).

Look-ahead is guarded by construction AND by test: the ranking at ``t``
uses only candles with ``time <= t``; ``tests/test_momentum.py``
asserts the ranking at ``t`` is unchanged when the dataset is extended
forward.
"""

from __future__ import annotations

import statistics
from datetime import datetime, timezone

from ..data.models import Candle, SubnetSummary

DAY_S = 86400
WINDOW_DAYS = 30
INTERPRETATION = "historical_baseline_not_forecast"


def _day(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")


def momentum_rank(
    subnets: list[SubnetSummary], top: int = 5
) -> dict:
    """Rank subnets by 30-day price return (list-endpoint field)."""
    scored = []
    excluded = 0
    for s in subnets:
        if s.price_evolution_d_30 is None:
            excluded += 1
            continue
        scored.append(
            {
                "netuid": s.id,
                "name": s.name,
                "return_30d_pct": round(s.price_evolution_d_30, 2),
                "return_7d_pct": (
                    round(s.price_evolution_d_7, 2)
                    if s.price_evolution_d_7 is not None
                    else None
                ),
                "emission_percent": s.emission_percent,
            }
        )
    scored.sort(key=lambda r: r["return_30d_pct"], reverse=True)
    return {
        "universe": len(scored),
        "excluded_no_data": excluded,
        "top": scored[:top],
        "bottom": scored[-top:][::-1] if scored else [],
    }


def _returns_at(candles: list[Candle], t: int, window_days: int = WINDOW_DAYS):
    """Prior-window return at time ``t`` from candles with time <= t.

    Returns None if the series does not cover the full window.
    """
    window_start = t - window_days * DAY_S
    before = [c for c in candles if c.time <= t]
    if not before:
        return None
    first = min(before, key=lambda c: c.time)
    last = max(before, key=lambda c: c.time)
    if first.time > window_start + DAY_S:
        return None  # series does not cover the window
    if last.close == 0 or first.close == 0:
        return None
    return (last.close - first.close) / first.close


def _hold_return(candles: list[Candle], t0: int, t1: int):
    """Return over (t0, t1] from candles strictly after t0 up to t1."""
    start = [c for c in candles if t0 < c.time <= t1]
    if not start:
        return None
    first = min(start, key=lambda c: c.time)
    last = max(start, key=lambda c: c.time)
    base = [c for c in candles if c.time <= t0]
    if not base:
        return None
    open_price = max(base, key=lambda c: c.time).close
    if open_price == 0 or last.close == 0:
        return None
    return (last.close - open_price) / open_price


def backtest(
    series: dict[int, list[Candle]], top_n: int = 5
) -> dict:
    """Run the baseline backtest over per-subnet daily candle series.

    ``series``: {netuid: [Candle, ...]} sorted by time. A subnet is
    rankable at rebalance ``t`` only if its candles cover the prior
    30 days; it is holdable over (t, t+30d] only if it has candles in
    that window. The universe per window is reported.
    """
    # Normalise: sort each series, drop empty ones.
    series = {n: sorted(cs, key=lambda c: c.time) for n, cs in series.items() if cs}
    if not series:
        return {
            "windows": [],
            "n_windows": 0,
            "strategy_total_return_pct": None,
            "benchmark_total_return_pct": None,
            "interpretation": INTERPRETATION,
            "universe": 0,
            "limits": _limits(),
        }
    first_day = min(c.time for cs in series.values() for c in cs)
    last_day = max(c.time for cs in series.values() for c in cs)
    # Rebalance every 30 days from the first candle date (fixed epoch).
    rebalance_dates = []
    t = first_day + WINDOW_DAYS * DAY_S
    while t + WINDOW_DAYS * DAY_S <= last_day:
        rebalance_dates.append(t)
        t += WINDOW_DAYS * DAY_S

    windows = []
    strategy_growth = 1.0
    benchmark_growth = 1.0
    for t in rebalance_dates:
        t1 = t + WINDOW_DAYS * DAY_S
        ranked = []
        for netuid, cs in series.items():
            r = _returns_at(cs, t)
            if r is not None:
                ranked.append((r, netuid))
        ranked.sort(reverse=True)
        if not ranked:
            continue
        picks = [n for _, n in ranked[:top_n]]
        pick_returns = []
        for n in picks:
            hr = _hold_return(series[n], t, t1)
            if hr is not None:
                pick_returns.append(hr)
        bench_returns = []
        for netuid in series:
            hr = _hold_return(series[netuid], t, t1)
            if hr is not None:
                bench_returns.append(hr)
        if not pick_returns or not bench_returns:
            continue
        strat = statistics.mean(pick_returns)
        bench = statistics.mean(bench_returns)
        strategy_growth *= 1 + strat
        benchmark_growth *= 1 + bench
        windows.append(
            {
                "rebalance_date": _day(t),
                "hold_until": _day(t1),
                "universe": len(ranked),
                "picks": picks,
                "strategy_return_pct": round(strat * 100, 2),
                "benchmark_return_pct": round(bench * 100, 2),
            }
        )

    return {
        "windows": windows,
        "n_windows": len(windows),
        "strategy_total_return_pct": (
            round((strategy_growth - 1) * 100, 2) if windows else None
        ),
        "benchmark_total_return_pct": (
            round((benchmark_growth - 1) * 100, 2) if windows else None
        ),
        "interpretation": INTERPRETATION,
        "universe": len(series),
        "top_n": top_n,
        "window_days": WINDOW_DAYS,
        "limits": _limits(),
    }


def _limits() -> list[str]:
    return [
        "Survivorship bias: subnets that deregistered vanish from the "
        "series, so both the strategy and the benchmark are computed "
        "over survivors only. Only the RELATIVE comparison is "
        "defensible, not absolute returns.",
        "Newly-registered subnets appear mid-sample and are only "
        "rankable once they have 30 days of candles.",
        "No fees, no slippage: the baseline is an upper bound on a "
        "frictionless strategy, not a tradeable one.",
        "30-day windows only; the final incomplete window is dropped.",
        "Backtest returns are historical baselines, never expected "
        "returns.",
    ]
