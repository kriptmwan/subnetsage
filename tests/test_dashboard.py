"""Tests for the static HTML dashboard (dashboard.py)."""

import json
from pathlib import Path

from subnetsage.dashboard import render_dashboard
from subnetsage.data.models import SubnetSummary, Validator
from subnetsage.data.snapshots import SnapshotStore
from subnetsage.evidence import Evidence

FIXTURES = Path(__file__).parent / "fixtures"


def _ev(source="taoswap", endpoint="/v2/subnets/"):
    return Evidence(
        source=source,
        endpoint=endpoint,
        fetched_at="2026-12-08T04:00:00Z",
        payload_hash="abcd1234",
        block=9675000,
    )


def _build_snapshots(tmp_path: Path) -> Path:
    store = SnapshotStore(tmp_path)
    raw_list = json.loads((FIXTURES / "taoswap_subnets_list.json").read_text())
    subnets = [SubnetSummary.model_validate(s) for s in raw_list]
    store.save("subnets-list", {"subnets": [s.model_dump() for s in subnets]}, _ev())
    raw64 = json.loads((FIXTURES / "taoswap_subnet_64.json").read_text())
    store.save("subnet-64", SubnetSummary.model_validate(raw64).model_dump(), _ev(endpoint="/v2/subnets/64/"))
    raw_vals = json.loads((FIXTURES / "taoswap_validators.json").read_text())
    vals = [Validator.model_validate(v) for v in raw_vals]
    store.save("validators", {"validators": [v.model_dump() for v in vals]}, _ev(endpoint="/v2/validators/"))
    return tmp_path


def test_dashboard_renders_all_sections(tmp_path):
    html = render_dashboard(_build_snapshots(tmp_path))
    assert "Emission losers" in html
    assert "Momentum" in html
    assert "Concentration" in html
    assert "Top validators" in html
    assert "data as of 2026-12-08T04:00:00Z" in html
    assert "survivorship" in html.lower()  # disclaimer present on both sides


def test_dashboard_has_no_script_and_no_external_assets(tmp_path):
    html = render_dashboard(_build_snapshots(tmp_path))
    lowered = html.lower()
    assert "<script" not in lowered
    assert "http://" not in lowered
    assert "https://" not in lowered
    assert "src=" not in lowered
    assert "href=" not in lowered
    assert "onerror" not in lowered
    assert "onclick" not in lowered


def test_dashboard_escapes_snapshot_data(tmp_path):
    store = SnapshotStore(tmp_path)
    raw_list = json.loads((FIXTURES / "taoswap_subnets_list.json").read_text())
    subnets = [SubnetSummary.model_validate(s) for s in raw_list]
    # Poison every name with markup; it must be escaped, never interpreted.
    for s in subnets:
        s.name = '<script>alert("x")</script> & "quoted"'
    store.save("subnets-list", {"subnets": [s.model_dump() for s in subnets]}, _ev())
    html = render_dashboard(tmp_path)
    assert "<script>alert" not in html
    assert "&lt;script&gt;" in html
    assert "&quot;quoted&quot;" in html


def test_dashboard_missing_snapshot_renders_note(tmp_path):
    html = render_dashboard(tmp_path)  # empty snapshots dir
    assert "Missing" in html
    assert "sage snapshot --all" in html
    assert "<script" not in html.lower()
