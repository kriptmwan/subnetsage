"""Stake flow: where TAO/alpha stake is moving.

From one fetch Taoswap reports ``inflow``/``outflow`` per subnet; net flow
is inflow minus outflow. From two snapshots the change in ``alpha_stake``
per subnet is computed here.
"""

from __future__ import annotations

from ..data.models import SubnetSummary


def stake_flow(subnets: list[SubnetSummary], top: int = 5) -> dict:
    rows = []
    for s in subnets:
        if s.inflow is None or s.outflow is None:
            continue
        rows.append(
            {
                "netuid": s.id,
                "name": s.name,
                "inflow": round(s.inflow, 2),
                "outflow": round(s.outflow, 2),
                "net_flow": round(s.inflow - s.outflow, 2),
                "alpha_stake": s.alpha_stake,
            }
        )
    rows.sort(key=lambda r: r["net_flow"])
    return {"losers": rows[:top], "gainers": rows[-top:][::-1]}


def stake_flow_from_snapshots(
    old: list[dict], new: list[dict], top: int = 5
) -> dict:
    old_map = {s["id"]: s.get("alpha_stake") for s in old}
    new_map = {s["id"]: s.get("alpha_stake") for s in new}
    rows = []
    for netuid, new_stake in new_map.items():
        old_stake = old_map.get(netuid)
        if old_stake is None or new_stake is None:
            continue
        delta = round(new_stake - old_stake, 2)
        if delta == 0:
            continue  # no measurable change between the snapshots
        rows.append(
            {
                "netuid": netuid,
                "old_alpha_stake": round(old_stake, 2),
                "new_alpha_stake": round(new_stake, 2),
                "delta": delta,
            }
        )
    rows.sort(key=lambda r: r["delta"])
    return {"losers": rows[:top], "gainers": rows[-top:][::-1]}
