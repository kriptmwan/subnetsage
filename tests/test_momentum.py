"""Tests for momentum ranking + the backtest baseline."""

import json
from pathlib import Path

from subnetsage.analysis.momentum import (
    INTERPRETATION,
    _returns_at,
    backtest,
    momentum_rank,
)
from subnetsage.data.models import Candle, SubnetSummary

FIXTURES = Path(__file__).parent / "fixtures"
DAY = 86400


def _candles(netuid: int, closes: list[float], start: int = 0) -> list[Candle]:
    return [
        Candle(netuid=netuid, time=start + i * DAY, close=c, open=c, high=c, low=c, volume=0.0)
        for i, c in enumerate(closes)
    ]


def test_momentum_rank_from_fixture_list():
    raw = json.loads((FIXTURES / "taoswap_subnets_list.json").read_text())
    subnets = [SubnetSummary.model_validate(s) for s in raw]
    r = momentum_rank(subnets, top=5)
    assert r["universe"] + r["excluded_no_data"] == len(subnets)
    assert len(r["top"]) == 5
    returns = [row["return_30d_pct"] for row in r["top"]]
    assert returns == sorted(returns, reverse=True)
    assert all("return_7d_pct" in row for row in r["top"])


def test_backtest_picks_the_steady_winner():
    # 91 daily candles (day 0..90): A +1%/day, B flat, C -1%/day.
    series = {
        1: _candles(1, [1.01 ** i for i in range(91)]),
        2: _candles(2, [1.0] * 91),
        3: _candles(3, [0.99 ** i for i in range(91)]),
    }
    r = backtest(series, top_n=1)
    assert r["interpretation"] == INTERPRETATION
    assert r["n_windows"] == 2  # rebalances at day 30 and day 60
    assert all(w["picks"] == [1] for w in r["windows"])
    assert r["windows"][0]["rebalance_date"] == "1970-01-31"
    assert r["strategy_total_return_pct"] > r["benchmark_total_return_pct"]
    assert r["limits"], "limits must travel with the result"
    assert any("Survivorship" in line for line in r["limits"])


def test_backtest_no_lookahead():
    """Perturbing candles AFTER a rebalance must not change that rebalance's picks."""
    base = {
        1: _candles(1, [1.01 ** i for i in range(91)]),
        2: _candles(2, [1.0] * 91),
        3: _candles(3, [0.99 ** i for i in range(91)]),
    }
    before = backtest(base, top_n=1)
    # After day 30, subnet 3 rockets x100 — it would win the day-60
    # ranking legitimately, but it must NOT change the day-30 picks.
    perturbed = dict(base)
    perturbed[3] = _candles(3, [0.99 ** i if i <= 30 else 100.0 for i in range(91)])
    after = backtest(perturbed, top_n=1)
    assert after["windows"][0]["picks"] == before["windows"][0]["picks"] == [1]
    assert after["windows"][1]["picks"] == [3]  # new info at day 60 is used


def test_returns_at_uses_only_candles_up_to_t():
    cs = _candles(1, [1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0] + [64.0] * 30)
    t = 6 * DAY  # day 6; window starts before day 0, covered
    r1 = _returns_at(cs, t)
    extended = cs + _candles(1, [1000.0] * 30, start=37 * DAY)
    assert _returns_at(extended, t) == r1


def test_backtest_empty_series():
    r = backtest({})
    assert r["n_windows"] == 0
    assert r["strategy_total_return_pct"] is None
    assert r["benchmark_total_return_pct"] is None
    assert r["interpretation"] == INTERPRETATION
