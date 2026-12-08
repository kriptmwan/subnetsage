"""Tests that every recorded fixture parses into the typed models."""
import json
from pathlib import Path

from subnetsage.data.models import (
    Candle,
    ChainNeuron,
    RegCostPoint,
    SubnetSummary,
    Validator,
)

FX = Path(__file__).parent / "fixtures"


def test_subnet_list_fixture():
    rows = json.loads((FX / "taoswap_subnets_list.json").read_text())
    assert len(rows) == 136
    parsed = [SubnetSummary.model_validate(r) for r in rows]
    assert all(p.id >= 0 for p in parsed)


def test_subnet_64_fixture():
    s = SubnetSummary.model_validate(
        json.loads((FX / "taoswap_subnet_64.json").read_text())
    )
    assert s.id == 64
    assert s.hhi_normalized is not None
    assert s.nakamoto_coefficient is not None
    assert s.top10_share is not None


def test_candles_fixture():
    data = json.loads((FX / "taoswap_candles_64.json").read_text())
    candles = [Candle.model_validate(c) for c in data["results"]]
    assert len(candles) == 30
    assert all(c.close > 0 for c in candles)
    assert candles[0].time < candles[-1].time


def test_regcost_fixture():
    data = json.loads((FX / "taoswap_regcost.json").read_text())
    points = [RegCostPoint.model_validate(p) for p in data["results"]]
    assert len(points) == 30
    assert all(p.subnet_reg_cost > 0 for p in points)


def test_validators_fixture():
    rows = json.loads((FX / "taoswap_validators.json").read_text())
    assert len(rows) == 141
    parsed = [Validator.model_validate(v) for v in rows]
    assert all(v.total_stake and v.total_stake > 0 for v in parsed)


def test_chain_metagraph_fixture():
    data = json.loads((FX / "chain_metagraph_64.json").read_text())
    assert data["netuid"] == 64
    assert data["block"] > 0
    neurons = [ChainNeuron.model_validate(n) for n in data["neurons"]]
    assert len(neurons) == 256
    assert all(n.uid >= 0 for n in neurons)
