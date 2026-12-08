"""Emission drift: which subnets are gaining/losing emission share.

Two modes:
- From a single live fetch: Taoswap reports ``emission_evolution_d_1`` and
  ``emission_evolution_d_30`` (percent change of emission share) per subnet.
- From two snapshots: the change in ``emission_percent`` per subnet between
  the snapshots, computed here (never by the LLM).
"""

from __future__ import annotations

from ..data.models import SubnetSummary


def emission_movers(
    subnets: list[SubnetSummary], window: str = "d30", top: int = 5
) -> dict:
    """Biggest emission-share losers and gainers from one fetch."""
    field = "emission_evolution_d_1" if window == "d1" else "emission_evolution_d_30"
    scored = [
        (s, getattr(s, field))
        for s in subnets
        if getattr(s, field) is not None
        and s.emission_percent is not None
        # A subnet whose emission is now ~zero is dead/deregistered, not a
        # "loser" — the question is about live subnets losing share. 0.1%
        # is the cutoff for "still a real share".
        and s.emission_percent >= 0.1
    ]
    scored.sort(key=lambda t: t[1])
    losers = [
        {
            "netuid": s.id,
            "name": s.name,
            "evolution_pct": round(v, 2),
            "emission_percent": round(s.emission_percent, 4),
        }
        for s, v in scored[:top]
    ]
    gainers = [
        {
            "netuid": s.id,
            "name": s.name,
            "evolution_pct": round(v, 2),
            "emission_percent": round(s.emission_percent, 4),
        }
        for s, v in scored[-top:][::-1]
    ]
    return {"window": window, "losers": losers, "gainers": gainers}


def emission_drift_from_snapshots(
    old: list[dict], new: list[dict], top: int = 5
) -> dict:
    """Change in emission_percent per subnet between two snapshots.

    Snapshots are lists of subnet dicts with ``id`` and ``emission_percent``.
    Returns the biggest losers/gainers by percentage-point change.
    """
    old_map = {s["id"]: s.get("emission_percent") for s in old}
    new_map = {s["id"]: s.get("emission_percent") for s in new}
    rows = []
    for netuid, new_pct in new_map.items():
        old_pct = old_map.get(netuid)
        if old_pct is None or new_pct is None:
            continue
        delta = round(new_pct - old_pct, 4)
        if delta == 0:
            continue  # no measurable change between the snapshots
        rows.append(
            {
                "netuid": netuid,
                "old_pct": round(old_pct, 4),
                "new_pct": round(new_pct, 4),
                "delta_pp": delta,
            }
        )
    rows.sort(key=lambda r: r["delta_pp"])
    return {"losers": rows[:top], "gainers": rows[-top:][::-1]}
