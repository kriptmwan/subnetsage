# Backtest baseline — precise definition and limits

`momentum.backtest()` is the baseline for the momentum strategy: it
replays a rules-based portfolio against the Taoswap price history the
tool already fetches. It is **not a prediction, not a signal, and not a
performance claim**. This document is the contract: any number quoted
from a backtest run must be accompanied by the limits below.

## Definition

- **Strategy (momentum-top-N):** every 30 days, rank all subnets by
  their 30-day price return and buy the top 5 in equal weights.
- **Universe:** every subnet in the snapshot that has 30 days of candle
  history (candle at the rebalance date AND candle at the prior
  rebalance date). A subnet that lacks the prior candle is excluded at
  that rebalance — it is not interpolated and not backfilled.
- **Rebalance dates:** every 30 days, starting at the date of the
  earliest candle among the fetched series. The final incomplete
  window is dropped: the last rebalance is the latest date where a
  full 30-day forward window exists in the data.
- **Rebalance mechanics:** sells and buys happen on the rebalance date
  at the price of the candle on that date (close price as returned by
  Taoswap). No intra-period trades. No fees, no slippage, no spread.
- **Benchmark:** buy-and-hold the same universe, equal-weighted, from
  the same start date, rebalanced on the same dates. This is the only
  comparison that is defensible — see "Limits" below.
- **Returns:** simple (non-log) returns, equal weights within the
  portfolio, no compounding within a window beyond the window return
  itself. `final_value` is the portfolio value starting from 1.0.

## What it is

A reproducible **historical baseline**: "if you had mechanically
bought the top-5 momentum subnets every 30 days and held, here is what
the portfolio would have done on the data we can see." It exists to
test whether momentum ranking has any historical signal at all, and to
give the finalisation phase a comparison point.

## Limits (read before quoting any number)

1. **Survivorship bias — on both sides.** Subnets that deregistered
   vanish from the Taoswap list and from the candle history we can
   fetch. The strategy and the benchmark are computed over the same
   surviving universe, so the *relative* comparison (strategy minus
   benchmark) is defensible; the *absolute* returns are not. Do not
   quote a backtest final value as "the strategy returned X%" without
   the benchmark and without this caveat.
2. **Look-ahead.** The implementation is written so the ranking at a
   rebalance uses only candles up to that date. A test
   (`test_backtest_no_lookahead`) asserts that perturbing a candle
   *after* a rebalance date does not change the holdings chosen at
   that rebalance. If that test ever fails, the backtest is invalid.
3. **No costs.** Fees, slippage, and the price impact of entering and
   exiting dTAO positions are ignored. Real-world execution would be
   worse, by an amount this tool does not estimate.
4. **No dTAO mechanics.** The backtest uses subnet token prices only.
   It does not model staking, unstaking delays, registration costs,
   emission, or validator dynamics.
5. **History is short and regime-dependent.** The candle history
   available from Taoswap covers a limited window; the baseline is a
   single path, not a distribution. Do not extrapolate.
6. **Not a forecast.** The narrator never says "expected", "will
   return", or "projected". The output carries the literal
   interpretation string `"historical_baseline_not_forecast"`.

## Reproducing

`sage backtest --top 5 --window 30` fetches the live subnet list and
the candles it needs, then prints the strategy and benchmark final
values plus the per-window table. The same computation over recorded
fixtures is covered by `tests/test_momentum.py`.
