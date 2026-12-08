"""Tests for emission drift — fixture data only, no network."""
import json
from pathlib import Path

from subnetsage.analysis.emission import emission_drift_from_snapshots, emission_movers
from subnetsage.data.models import SubnetSummary

FX = Path(__file__).parent / "fixtures"


def _subnets():
    return [
        SubnetSummary.model_validate(s)
        for s in json.loads((FX / "taoswap_subnets_list.json").read_text())
    ]


def test_movers_sorted():
    result = emission_movers(_subnets(), window="d30", top=5)
    losers = result["losers"]
    assert len(losers) == 5
    vals = [r["evolution_pct"] for r in losers]
    assert vals == sorted(vals), "losers must be most-negative first"
    assert all(v < 0 for v in vals), "all 5 losers should be negative over 30d"
    gainers = result["gainers"]
    gvals = [r["evolution_pct"] for r in gainers]
    assert gvals == sorted(gvals, reverse=True)


def test_sn64_known_value():
    subnets = {s.id: s for s in _subnets()}
    s64 = subnets[64]
    assert s64.emission_percent is not None
    assert s64.emission_evolution_d_30 < 0  # SN64 lost ~24% emission share in 30d (fixture)
    assert s64.name is not None


def test_drift_from_snapshots():
    old = [
        {"id": 1, "emission_percent": 10.0},
        {"id": 2, "emission_percent": 5.0},
        {"id": 3, "emission_percent": 1.0},
    ]
    new = [
        {"id": 1, "emission_percent": 8.0},
        {"id": 2, "emission_percent": 6.0},
        {"id": 3, "emission_percent": 1.0},
    ]
    result = emission_drift_from_snapshots(old, new, top=2)
    assert result["losers"][0]["netuid"] == 1
    assert result["losers"][0]["delta_pp"] == -2.0
    assert result["gainers"][0]["netuid"] == 2
    assert result["gainers"][0]["delta_pp"] == 1.0
