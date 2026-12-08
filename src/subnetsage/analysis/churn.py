"""Validator churn: who joined / left / stayed between two snapshots.

Snapshots are metagraph neuron lists (chain data) or validator lists
(Taoswap). Identity is by hotkey for validators, by uid for neurons.
"""

from __future__ import annotations


def churn(old_ids: list, new_ids: list) -> dict:
    old, new = set(old_ids), set(new_ids)
    joined = sorted(new - old, key=str)
    left = sorted(old - new, key=str)
    stayed = sorted(old & new, key=str)
    total = max(len(old | new), 1)
    return {
        "old_count": len(old),
        "new_count": len(new),
        "joined": joined,
        "left": left,
        "joined_count": len(joined),
        "left_count": len(left),
        "stayed_count": len(stayed),
        "churn_rate": round((len(joined) + len(left)) / total, 4),
    }


def neuron_churn(old_neurons: list[dict], new_neurons: list[dict]) -> dict:
    """Churn by uid, plus stake moved by the churned neurons."""
    old_map = {n["uid"]: n for n in old_neurons}
    new_map = {n["uid"]: n for n in new_neurons}
    base = churn(list(old_map), list(new_map))
    base["left_stake"] = round(
        sum((old_map[u].get("total_stake") or 0) for u in base["left"]), 2
    )
    base["joined_stake"] = round(
        sum((new_map[u].get("total_stake") or 0) for u in base["joined"]), 2
    )
    return base
