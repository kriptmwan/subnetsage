"""Tests for concentration metrics — pure functions, no network."""
import json
from pathlib import Path

from subnetsage.analysis.concentration import (
    concentration_from_stakes,
    gini,
    hhi,
    hhi_normalized,
    nakamoto_coefficient,
    top_share,
)
from subnetsage.data.models import Validator

FX = Path(__file__).parent / "fixtures"


def test_hhi_equal_split():
    # 4 equal holders: HHI = 4 * 0.25^2 = 0.25, normalized 0.0
    assert hhi([25, 25, 25, 25]) == 0.25
    assert hhi_normalized([25, 25, 25, 25]) == 0.0


def test_hhi_monopoly():
    assert hhi([100]) == 1.0
    assert hhi_normalized([100]) == 1.0
    assert hhi([100, 0, 0]) == 1.0


def test_gini_bounds():
    assert gini([10, 10, 10, 10]) == 0.0
    assert 0.0 < gini([1, 2, 3, 100]) < 1.0
    assert gini([]) == 0.0


def test_nakamoto():
    assert nakamoto_coefficient([60, 20, 20]) == 1
    assert nakamoto_coefficient([30, 30, 40]) == 2
    assert nakamoto_coefficient([25, 25, 25, 25]) == 3


def test_top_share():
    assert top_share([50, 30, 20], 1) == 0.5
    assert top_share([50, 30, 20], 2) == 0.8


def test_fixture_validator_stakes():
    validators = [
        Validator.model_validate(v)
        for v in json.loads((FX / "taoswap_validators.json").read_text())
    ]
    stakes = [v.total_stake for v in validators if v.total_stake]
    assert len(stakes) == 141
    report = concentration_from_stakes(stakes, label="validators")
    assert 0.0 <= report["hhi"] <= 1.0
    assert 0.0 <= report["gini"] <= 1.0
    assert 1 <= report["nakamoto"] <= len(stakes)
    assert report["top10_share"] > report["hhi"]  # top-10 share exceeds HHI
