"""Concentration: HHI, Gini, Nakamoto coefficient, top-N share.

All metrics are computed here, in code, from stake lists — never by the
LLM. Two uses:
- ``concentration_from_stakes``: from a list of stakes (e.g. validator
  total_stake, or a subnet's neuron total_stake from the chain metagraph).
- ``concentration_report``: from one Taoswap subnet record, which already
  reports hhi_normalized / nakamoto_coefficient / top10_share; the report
  quotes those precomputed values and labels them.
"""

from __future__ import annotations

import math

from ..data.models import SubnetSummary


def hhi(stakes: list[float]) -> float:
    """Herfindahl-Hirschman Index, 1/n (perfectly spread) to 1.0 (monopoly)."""
    total = sum(stakes)
    if total <= 0 or not stakes:
        return 0.0
    return sum((s / total) ** 2 for s in stakes)


def hhi_normalized(stakes: list[float]) -> float:
    """HHI rescaled so 0.0 = perfectly spread, 1.0 = one holder."""
    n = len(stakes)
    if n <= 1:
        return 1.0 if stakes else 0.0
    raw = hhi(stakes)
    return (raw - 1 / n) / (1 - 1 / n)


def gini(stakes: list[float]) -> float:
    """Gini coefficient, 0.0 (perfect equality) to ~1.0 (max inequality)."""
    xs = sorted(s for s in stakes if s > 0)
    n = len(xs)
    if n == 0:
        return 0.0
    total = sum(xs)
    if total <= 0:
        return 0.0
    cum = sum((i + 1) * x for i, x in enumerate(xs))
    return (2 * cum) / (n * total) - (n + 1) / n


def nakamoto_coefficient(stakes: list[float]) -> int:
    """Smallest number of holders whose combined stake exceeds 50%."""
    total = sum(stakes)
    if total <= 0:
        return 0
    running = 0.0
    for i, s in enumerate(sorted(stakes, reverse=True), start=1):
        running += s
        if running > total / 2:
            return i
    return len(stakes)


def top_share(stakes: list[float], n: int = 10) -> float:
    total = sum(stakes)
    if total <= 0:
        return 0.0
    return sum(sorted(stakes, reverse=True)[:n]) / total


def concentration_from_stakes(stakes: list[float], label: str = "") -> dict:
    return {
        "label": label,
        "n": len(stakes),
        "hhi": round(hhi(stakes), 4),
        "hhi_normalized": round(hhi_normalized(stakes), 4),
        "gini": round(gini(stakes), 4),
        "nakamoto": nakamoto_coefficient(stakes),
        "top10_share": round(top_share(stakes, 10), 4),
    }


def concentration_report(subnet: SubnetSummary) -> dict:
    """Quote Taoswap's precomputed concentration metrics for one subnet."""
    return {
        "netuid": subnet.id,
        "name": subnet.name,
        "hhi_normalized": subnet.hhi_normalized,
        "nakamoto": subnet.nakamoto_coefficient,
        "top10_share": subnet.top10_share,
        "holders": subnet.holders_count,
        "verdict": _verdict(subnet.hhi_normalized),
    }


def _verdict(hhi_norm: float | None) -> str:
    if hhi_norm is None:
        return "unknown — no concentration data"
    if hhi_norm < 0.05:
        return "spread out — no concentration concern"
    if hhi_norm < 0.15:
        return "moderately concentrated"
    return "highly concentrated"
