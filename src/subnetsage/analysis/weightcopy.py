"""Weight-copy check: do validators on a subnet set near-identical weights?

Live finding (SN64, 8 Dec 2026, block 9675184): all 14 validators with
weights target the same 15 miners; pairwise cosine similarity is ~1.0 for
all 91 pairs (mean 0.9999); 7 of 14 share a BIT-IDENTICAL weight vector.
Raw cosine similarity is therefore NOT a copy signal on such a subnet —
it would flag everything. This module reports the distribution and the
exact-duplicate groups, and says when similarity carries no signal.

Verdict rules (all thresholds are heuristics, labeled as such):
- ``no_validators_with_weights``: no validator-permit neuron has weights.
- ``identical_vectors``: two or more validators share a bit-identical
  weight vector. Consistent with weight copying AND with independent
  validators running the same deterministic scoring code — the tool
  cannot distinguish, and says so.
- ``no_discriminating_signal``: median pairwise cosine > 0.95 — all
  validators agree, so similarity is uninformative on this subnet.
- ``suspicious_pairs``: some pair has cosine > 0.9 (and the median is
  not > 0.95).
- ``no_signal``: nothing above the heuristic thresholds.

Cosine is computed over the union of nonzero indices per pair (shared
zeros would otherwise inflate similarity). Zero vectors are excluded
and counted. ``vtrust`` is reported as context only — it is not
evidence of copying.
"""

from __future__ import annotations

import math
import statistics

MAX_U16 = 65535.0
SIMILARITY_SUSPICIOUS = 0.9
SIMILARITY_HIGH = 0.75
MEDIAN_UNINFORMATIVE = 0.95


def _normalize(weights: list) -> dict[int, float]:
    """Sparse weight vector as {miner_uid: value in [0, 1]}."""
    out: dict[int, float] = {}
    for pair in weights or []:
        try:
            uid, value = pair
        except (TypeError, ValueError):
            continue
        try:
            out[int(uid)] = float(value) / MAX_U16
        except (TypeError, ValueError):
            continue
    return {k: v for k, v in out.items() if v != 0.0}


def cosine(a: dict[int, float], b: dict[int, float]) -> float | None:
    """Cosine similarity over the union of nonzero indices.

    Returns None if either vector is zero (undefined, not 0.0).
    """
    if not a or not b:
        return None
    keys = set(a) | set(b)
    dot = sum(a.get(k, 0.0) * b.get(k, 0.0) for k in keys)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return None
    return dot / (na * nb)


def weight_copy_report(
    validators: list[dict], netuid: int, block: int | None
) -> dict:
    """Analyse one subnet's validator weight vectors.

    ``validators``: dicts with ``uid``, ``hotkey``, ``validator_permit``,
    ``weights`` (list of [miner_uid, u16 value]), ``validator_trust``
    (u16 int or None), ``trust``.
    """
    with_weights: dict[int, dict[int, float]] = {}
    zero_vectors = 0
    trust: dict[int, int | None] = {}
    for v in validators:
        if not v.get("validator_permit"):
            continue
        vec = _normalize(v.get("weights"))
        trust[v["uid"]] = v.get("validator_trust")
        if not vec:
            zero_vectors += 1
            continue
        with_weights[v["uid"]] = vec

    uids = sorted(with_weights)
    pairs = []
    for i, a in enumerate(uids):
        for b in uids[i + 1:]:
            s = cosine(with_weights[a], with_weights[b])
            if s is not None:
                pairs.append({"a": a, "b": b, "cosine": round(s, 4)})

    # Exact-duplicate groups: identical (miner, value) vectors.
    groups: dict[tuple, list[int]] = {}
    for uid in uids:
        key = tuple(sorted(with_weights[uid].items()))
        groups.setdefault(key, []).append(uid)
    identical = [
        {"uids": sorted(members), "size": len(members)}
        for members in groups.values()
        if len(members) >= 2
    ]
    identical.sort(key=lambda g: (-g["size"], g["uids"]))

    sims = [p["cosine"] for p in pairs]
    distribution = {
        "pairs_compared": len(pairs),
        "mean": round(statistics.mean(sims), 4) if sims else None,
        "median": round(statistics.median(sims), 4) if sims else None,
        "max": round(max(sims), 4) if sims else None,
        "above_0.9": sum(1 for s in sims if s > SIMILARITY_SUSPICIOUS),
        "above_0.75": sum(1 for s in sims if s > SIMILARITY_HIGH),
    }

    top_pairs = sorted(pairs, key=lambda p: -p["cosine"])[:10]

    median = distribution["median"]
    if not uids:
        verdict = "no_validators_with_weights"
    elif identical:
        verdict = "identical_vectors"
    elif median is not None and median > MEDIAN_UNINFORMATIVE:
        verdict = "no_discriminating_signal"
    elif distribution["above_0.9"]:
        verdict = "suspicious_pairs"
    else:
        verdict = "no_signal"

    notes = []
    if verdict == "identical_vectors":
        notes.append(
            "Bit-identical weight vectors are consistent with weight "
            "copying AND with independent validators running the same "
            "deterministic scoring code. This tool cannot distinguish "
            "the two; treat identical vectors as a lead, not proof."
        )
    if median is not None and median > MEDIAN_UNINFORMATIVE:
        notes.append(
            "Median pairwise similarity is above 0.95, so similarity "
            "alone carries no signal on this subnet — all validators "
            "agree. Only the exact-duplicate groups (if any) are "
            "informative."
        )
    notes.append(
        "Similarity thresholds (0.9 / 0.75) are heuristics "
        "(confidence: heuristic), not a statistical test. vtrust is "
        "context only and is not evidence of copying."
    )

    return {
        "netuid": netuid,
        "block": block,
        "validators_with_weights": len(uids),
        "zero_weight_validators": zero_vectors,
        "verdict": verdict,
        "confidence": "heuristic",
        "distribution": distribution,
        "top_pairs": top_pairs,
        "identical_groups": identical,
        "validator_trust": {
            str(uid): trust[uid] for uid in uids
        },
        "notes": notes,
    }


def unavailable_report(netuid: int, tried: list[str], reason: str) -> dict:
    """Diagnostic 'unavailable' result: lists what was tried and why."""
    return {
        "netuid": netuid,
        "status": "unavailable",
        "verdict": "unavailable",
        "tried": tried,
        "reason": reason,
        "notes": [
            "No weight data could be resolved for this subnet. This is "
            "a diagnostic result, not a finding — do not treat it as "
            "evidence for or against weight copying."
        ],
    }
