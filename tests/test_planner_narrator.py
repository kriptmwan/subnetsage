"""Tests for the planner router and the template narrator."""
from subnetsage.agent.narrator import (
    TemplateNarrator,
    validate_numbers_against_results,
)
from subnetsage.agent.planner import extract_netuid, route
from subnetsage.evidence import Evidence


def test_route_emission():
    assert route("which subnets lost the most emission share?").kind == "emission_losers"
    assert route("which subnets gained emission?").kind == "emission_gainers"
    assert route("which subnets lost emission in the last 24h?").window == "d1"


def test_route_concentration_and_netuid():
    p = route("is subnet 64 concentrated?")
    assert p.kind == "concentration" and p.netuid == 64
    assert extract_netuid("what about SN13?") == 13
    assert extract_netuid("no subnet here") is None


def test_route_others():
    assert route("how has subnet 64 price moved?").kind == "price"
    assert route("where is stake flowing?").kind == "stake_flow"
    assert route("what is the registration cost trend?").kind == "reg_cost"
    assert route("who are the top validators?").kind == "validators"
    assert route("hello there").kind == "help"


def test_template_emission_answer_contains_numbers():
    plan = route("which subnets lost the most emission share in 30 days?")
    result = {
        "window": "d30",
        "losers": [
            {"netuid": 64, "name": "Chutes", "evolution_pct": -24.17, "emission_percent": 7.0651},
        ],
        "gainers": [],
    }
    ev = Evidence(source="taoswap", endpoint="/v2/subnets/", fetched_at="2026-12-08T04:00:00Z", payload_hash="abcd1234")
    ans = TemplateNarrator().narrate(plan, result, [ev])
    text = ans.render()
    assert "SN64" in text and "-24.17%" in text and "7.0651%" in text
    assert "taoswap /v2/subnets/" in text  # citation present


def test_number_validation():
    result = {"a": 7.0651, "b": -24.17}
    assert validate_numbers_against_results("share 7.0651 and -24.17", result)
    assert not validate_numbers_against_results("share 99.99", result)
    assert validate_numbers_against_results("no numbers here", result)
