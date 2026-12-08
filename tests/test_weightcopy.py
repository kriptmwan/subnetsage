"""Tests for the weight-copy check (analysis/weightcopy.py)."""

import json
from pathlib import Path

import pytest

from subnetsage.analysis.weightcopy import (
    cosine,
    unavailable_report,
    weight_copy_report,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _fixture_report():
    d = json.loads((FIXTURES / "chain_weights_64.json").read_text())
    return weight_copy_report(d["neurons"], d["netuid"], d["block"])


def test_fixture_sn64_live_recorded():
    """Recorded SN64 weights (block 9675256): 14 validators, 91 pairs."""
    r = _fixture_report()
    assert r["netuid"] == 64
    assert r["block"] == 9675256
    assert r["validators_with_weights"] == 14
    assert r["zero_weight_validators"] == 0
    assert r["distribution"]["pairs_compared"] == 91
    assert r["distribution"]["mean"] == 0.9999
    assert r["distribution"]["median"] == 0.9998
    assert r["distribution"]["max"] == 1.0
    assert r["distribution"]["above_0.9"] == 91
    # Raw cosine is not a copy signal here: median > 0.95.
    assert r["verdict"] == "identical_vectors"
    assert r["confidence"] == "heuristic"
    assert r["identical_groups"] == [
        {"uids": [6, 61, 158, 205, 234, 252], "size": 6}
    ]
    # Notes must say identical vectors are not proof of copying.
    assert any("cannot distinguish" in n for n in r["notes"])


def test_cosine_zero_vector_is_none_not_zero():
    assert cosine({}, {1: 0.5}) is None
    assert cosine({1: 0.5}, {}) is None


def test_cosine_identical_and_disjoint():
    assert cosine({1: 1.0, 2: 0.5}, {1: 1.0, 2: 0.5}) == pytest.approx(1.0)
    assert cosine({1: 1.0}, {2: 1.0}) == pytest.approx(0.0)
    # Sparse union: shared zeros must not inflate similarity.
    assert cosine({1: 1.0}, {1: 1.0, 2: 1.0}) == pytest.approx(1.0 / (2 ** 0.5))


def test_zero_vectors_excluded_and_counted():
    validators = [
        {"uid": 1, "validator_permit": True, "weights": [], "validator_trust": 100},
        {"uid": 2, "validator_permit": True, "weights": [[3, 65535]], "validator_trust": 100},
        {"uid": 3, "validator_permit": True, "weights": [[3, 65535]], "validator_trust": 100},
    ]
    r = weight_copy_report(validators, 99, 123)
    assert r["zero_weight_validators"] == 1
    assert r["validators_with_weights"] == 2
    assert r["distribution"]["pairs_compared"] == 1
    assert r["verdict"] == "identical_vectors"


def test_exact_duplicates_are_a_lead_not_proof():
    validators = [
        {"uid": 1, "validator_permit": True, "weights": [[5, 30000], [6, 35535]], "validator_trust": 1},
        {"uid": 2, "validator_permit": True, "weights": [[5, 30000], [6, 35535]], "validator_trust": 1},
        {"uid": 3, "validator_permit": True, "weights": [[5, 1000], [7, 64000]], "validator_trust": 1},
    ]
    r = weight_copy_report(validators, 99, 123)
    assert r["verdict"] == "identical_vectors"
    assert r["identical_groups"] == [{"uids": [1, 2], "size": 2}]


def test_no_signal_when_vectors_differ():
    validators = [
        {"uid": 1, "validator_permit": True, "weights": [[5, 65535]], "validator_trust": 1},
        {"uid": 2, "validator_permit": True, "weights": [[6, 65535]], "validator_trust": 1},
        {"uid": 3, "validator_permit": True, "weights": [[7, 65535]], "validator_trust": 1},
    ]
    r = weight_copy_report(validators, 99, 123)
    assert r["verdict"] == "no_signal"
    assert r["distribution"]["max"] == 0.0
    assert r["identical_groups"] == []


def test_no_validators_with_weights():
    r = weight_copy_report(
        [{"uid": 1, "validator_permit": False, "weights": [[5, 1]]}], 99, 123
    )
    assert r["verdict"] == "no_validators_with_weights"
    assert r["validators_with_weights"] == 0


def test_unavailable_report_is_diagnostic():
    r = unavailable_report(64, tried=["neurons.all(netuid, lite=False)"], reason="timeout")
    assert r["status"] == "unavailable"
    assert r["verdict"] == "unavailable"
    assert r["tried"] == ["neurons.all(netuid, lite=False)"]
    assert r["reason"] == "timeout"
    assert "diagnostic" in r["notes"][0]
