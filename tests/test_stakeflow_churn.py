"""Tests for stake flow and validator churn — fixture/synthetic data only."""
import json
from pathlib import Path

from subnetsage.analysis.churn import churn, neuron_churn
from subnetsage.analysis.stakeflow import stake_flow, stake_flow_from_snapshots
from subnetsage.data.models import SubnetSummary

FX = Path(__file__).parent / "fixtures"


def test_stake_flow_from_snapshots_fixture():
    # Taoswap publishes no inflow/outflow in one fetch, so live flow is a
    # snapshot diff. Simulate it: take the fixture list, bump one subnet's
    # alpha_stake, and check the diff finds it.
    rows = json.loads((FX / "taoswap_subnets_list.json").read_text())
    old = [dict(r) for r in rows]
    new = [dict(r) for r in rows]
    target = next(r for r in new if r["id"] == 64)
    target["alpha_stake"] = (target["alpha_stake"] or 0) + 1000.0
    result = stake_flow_from_snapshots(old, new, top=3)
    assert result["gainers"][0]["netuid"] == 64
    assert result["gainers"][0]["delta"] == 1000.0


def test_stake_flow_single_fetch_shape():
    # Single-fetch flow still works when inflow/outflow ARE present.
    subnets = [
        SubnetSummary(id=1, name="A", inflow=10.0, outflow=4.0),
        SubnetSummary(id=2, name="B", inflow=1.0, outflow=9.0),
    ]
    result = stake_flow(subnets, top=2)
    assert result["gainers"][0]["netuid"] == 1
    assert result["gainers"][0]["net_flow"] == 6.0
    assert result["losers"][0]["netuid"] == 2


def test_stake_flow_from_snapshots():
    old = [{"id": 1, "alpha_stake": 100.0}, {"id": 2, "alpha_stake": 50.0}]
    new = [{"id": 1, "alpha_stake": 90.0}, {"id": 2, "alpha_stake": 70.0}]
    result = stake_flow_from_snapshots(old, new, top=2)
    assert result["losers"][0]["netuid"] == 1
    assert result["losers"][0]["delta"] == -10.0
    assert result["gainers"][0]["netuid"] == 2


def test_churn_basic():
    r = churn([1, 2, 3], [2, 3, 4, 5])
    assert r["joined"] == [4, 5]
    assert r["left"] == [1]
    assert r["stayed_count"] == 2
    assert r["churn_rate"] == round(3 / 5, 4)


def test_neuron_churn_stake():
    old = [
        {"uid": 1, "total_stake": 100.0},
        {"uid": 2, "total_stake": 50.0},
    ]
    new = [
        {"uid": 2, "total_stake": 50.0},
        {"uid": 3, "total_stake": 25.0},
    ]
    r = neuron_churn(old, new)
    assert r["left"] == [1]
    assert r["left_stake"] == 100.0
    assert r["joined_stake"] == 25.0
