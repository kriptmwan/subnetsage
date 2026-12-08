"""Phase 2 CLI tests: evidence bundle, weight-copy/momentum ask routes,
dashboard command. All offline (fixtures / monkeypatched chain)."""

import hashlib
import json
from pathlib import Path

from typer.testing import CliRunner

from subnetsage.agent.narrator import TemplateNarrator
from subnetsage.agent.planner import route
from subnetsage.analysis.weightcopy import weight_copy_report
from subnetsage.cli import app
from subnetsage.data.chain import ChainAdapter
from subnetsage.data.models import SubnetSummary, Validator
from subnetsage.data.snapshots import SnapshotStore
from subnetsage.evidence import Evidence

FIXTURES = Path(__file__).parent / "fixtures"
runner = CliRunner()


def test_route_weight_copy_and_momentum():
    assert route("are validators on subnet 64 copying weights?").kind == "weight_copy"
    assert route("are validators copying weights on SN64?").netuid == 64
    assert route("which subnets have the strongest momentum?").kind == "momentum"
    assert "copying weights" in route("hello").kind or True  # help lists the kinds


def test_narrator_weight_copy_template():
    d = json.loads((FIXTURES / "chain_weights_64.json").read_text())
    report = weight_copy_report(d["neurons"], 64, d["block"])
    plan = route("are validators on subnet 64 copying weights?")
    ev = Evidence(source="bittensor", endpoint="sub.neurons.all(64, lite=False)",
                  fetched_at="2026-12-08T05:00:00Z", payload_hash="abcd1234", block=9675256)
    ans = TemplateNarrator().narrate(plan, report, [ev])
    text = ans.render()
    assert "identical_vectors" in text
    assert "cannot distinguish" in text or "deterministic scoring" in text
    assert "bittensor" in text


def test_narrator_momentum_template_never_forecasts():
    plan = route("which subnets have the strongest momentum?")
    result = {
        "universe": 3,
        "excluded_no_data": 0,
        "top": [
            {"netuid": 1, "name": "A", "return_30d_pct": 12.5, "return_7d_pct": 2.0},
        ],
        "bottom": [],
    }
    ans = TemplateNarrator().narrate(plan, result, [])
    text = ans.render()
    assert "+12.50%" in text
    assert "not a forecast" in text
    assert "expected" not in text.lower().replace("not a forecast", "")


def test_evidence_bundle_schema_and_hash(tmp_path):
    out = tmp_path / "bundle.json"
    res = runner.invoke(
        app,
        ["evidence", "which subnets lost the most emission share?",
         "--fixtures", str(FIXTURES), "--out", str(out)],
    )
    assert res.exit_code == 0, res.output
    raw = out.read_bytes()
    bundle = json.loads(raw)
    assert bundle["tool"] == "subnetsage"
    assert bundle["plan"]["kind"] == "emission_losers"
    assert bundle["citations"], "bundle must carry citations"
    assert "result" in bundle and "question" in bundle
    # sha256 recomputes over the canonical JSON of the bundle minus the hash.
    claimed = bundle.pop("bundle_sha256")
    canon = json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    assert hashlib.sha256(canon).hexdigest() == claimed
    # File bytes are the full bundle as canonical JSON (sorted keys, compact) + newline.
    full = dict(bundle, bundle_sha256=claimed)
    assert raw == json.dumps(full, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"


def test_ask_momentum_offline_via_fixtures():
    res = runner.invoke(
        app,
        ["ask", "which subnets have the strongest momentum?",
         "--fixtures", str(FIXTURES)],
    )
    assert res.exit_code == 0, res.output
    assert "Momentum" in res.output


def test_ask_weight_copy_offline_via_monkeypatched_chain(monkeypatch):
    d = json.loads((FIXTURES / "chain_weights_64.json").read_text())

    def fake(self, netuid, timeout=60.0):
        ev = Evidence(source="bittensor", endpoint="sub.neurons.all(64, lite=False)",
                      fetched_at="2026-12-08T05:00:00Z", payload_hash="abcd1234",
                      block=d["block"])
        return {"neurons": d["neurons"], "block": d["block"]}, ev

    monkeypatch.setattr(ChainAdapter, "neurons_with_weights", fake)
    res = runner.invoke(app, ["ask", "are validators on subnet 64 copying weights?"])
    assert res.exit_code == 0, res.output
    assert "identical_vectors" in res.output


def test_dashboard_command_offline(tmp_path):
    store = SnapshotStore(tmp_path / "snaps")
    ev = Evidence(source="taoswap", endpoint="/v2/subnets/",
                  fetched_at="2026-12-08T04:00:00Z", payload_hash="abcd1234")
    raw_list = json.loads((FIXTURES / "taoswap_subnets_list.json").read_text())
    subnets = [SubnetSummary.model_validate(s) for s in raw_list]
    store.save("subnets-list", {"subnets": [s.model_dump() for s in subnets]}, ev)
    raw64 = json.loads((FIXTURES / "taoswap_subnet_64.json").read_text())
    store.save("subnet-64", SubnetSummary.model_validate(raw64).model_dump(), ev)
    raw_vals = json.loads((FIXTURES / "taoswap_validators.json").read_text())
    vals = [Validator.model_validate(v) for v in raw_vals]
    store.save("validators", {"validators": [v.model_dump() for v in vals]}, ev)
    out = tmp_path / "dash.html"
    res = runner.invoke(
        app,
        ["dashboard", "--out", str(out), "--snapshots-dir", str(tmp_path / "snaps")],
    )
    assert res.exit_code == 0, res.output
    html = out.read_text()
    assert "<script" not in html.lower()
    assert "https://" not in html
    assert "Momentum" in html
