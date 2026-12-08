"""SubnetSage CLI: `sage ask|snapshot|evidence|dashboard|backtest|mcp|version`.

Read-only by design: every command fetches public data and prints an
answer. No wallet is created, nothing is signed, nothing is submitted.

`ask` and `evidence` share one code path (`execute_plan`) — the evidence
bundle is a serialization of exactly what `ask` computed, never a
parallel implementation (Gate 1 Phase 2, item 18).
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import typer
from rich.console import Console

from . import __version__
from .agent.narrator import (
    Answer,
    TemplateNarrator,
    validate_numbers_against_results,
)
from .agent.planner import Plan, route
from .agent.providers import default_provider
from .analysis import concentration as conc
from .analysis import emission as em
from .analysis import momentum as mom
from .analysis import stakeflow as sf
from .analysis import weightcopy as wc
from .data.chain import ChainAdapter, ChainUnavailable
from .data.models import Candle, RegCostPoint, SubnetSummary, Validator
from .data.snapshots import SnapshotStore
from .data.taoswap import TaoswapClient
from .evidence import Evidence, now_iso

app = typer.Typer(add_completion=False, help="An agentic analyst for the Bittensor network.")
console = Console()
err = Console(stderr=True)

DEFAULT_NETUID = 64  # Chutes, the best-known subnet, when no netuid is named


def _load_fixtures(fixtures_dir: Path) -> dict:
    def load(name: str):
        return json.loads((fixtures_dir / name).read_text())

    def ev_for(name: str, source: str = "fixture") -> Evidence:
        from .evidence import payload_hash as _ph

        raw = (fixtures_dir / name).read_bytes()
        return Evidence(
            source=source,
            endpoint=f"tests/fixtures/{name}",
            fetched_at="2026-12-08 (recorded)",
            payload_hash=_ph(raw),
        )

    weights_path = fixtures_dir / "chain_weights_64.json"
    weights = json.loads(weights_path.read_text()) if weights_path.exists() else None
    return {
        "subnets": [SubnetSummary.model_validate(s) for s in load("taoswap_subnets_list.json")],
        "subnet_64": SubnetSummary.model_validate(load("taoswap_subnet_64.json")),
        "candles_64": [Candle.model_validate(c) for c in load("taoswap_candles_64.json")["results"]],
        "regcost": [RegCostPoint.model_validate(p) for p in load("taoswap_regcost.json")["results"]],
        "validators": [Validator.model_validate(v) for v in load("taoswap_validators.json")],
        "weights_64": weights,
        "evidence": {
            "subnets_list": ev_for("taoswap_subnets_list.json"),
            "subnet_64": ev_for("taoswap_subnet_64.json"),
            "candles_64": ev_for("taoswap_candles_64.json"),
            "regcost": ev_for("taoswap_regcost.json"),
            "validators": ev_for("taoswap_validators.json"),
            "weights_64": (
                Evidence(
                    source=weights["source"],
                    endpoint=weights["endpoint"],
                    fetched_at=weights["fetched_at"],
                    payload_hash=ev_for("chain_weights_64.json").payload_hash,
                    block=weights["block"],
                )
                if weights is not None
                else None
            ),
        },
    }


def _price_result(subnet: SubnetSummary, candles: list[Candle]) -> dict:
    first, last = candles[0], candles[-1]
    change = (last.close - first.close) / first.close * 100 if first.close else 0.0
    return {
        "netuid": subnet.id,
        "name": subnet.name,
        "days": len(candles),
        "change_pct": round(change, 2),
        "first_close": first.close,
        "last_close": last.close,
        "chg_7d": subnet.price_evolution_d_7,
        "chg_30d": subnet.price_evolution_d_30,
        "last_open": last.open,
        "last_high": last.high,
        "last_low": last.low,
        "last_volume": last.volume,
    }


def _validators_result(validators: list[Validator]) -> dict:
    ranked = sorted(
        (v for v in validators if v.total_stake),
        key=lambda v: v.total_stake,
        reverse=True,
    )[:5]
    stakes = [v.total_stake for v in validators if v.total_stake]
    return {
        "top": [
            {
                "hotkey": v.validator_hotkey,
                "total_stake": round(v.total_stake, 2),
                "take": round(v.take, 2) if v.take is not None else None,
                "delegators": v.count_delegators,
            }
            for v in ranked
        ],
        "hhi": round(conc.hhi(stakes), 4),
        "gini": round(conc.gini(stakes), 4),
    }


def _weight_copy_live(netuid: int) -> tuple[dict, list[Evidence]]:
    """Resolve the weights matrix and run the check (diagnostic on failure)."""
    adapter = ChainAdapter()
    try:
        payload, ev = adapter.neurons_with_weights(netuid)
    except ChainUnavailable as e:
        return (
            wc.unavailable_report(
                netuid,
                tried=["neurons.all(netuid, lite=False)", "weights namespace"],
                reason=str(e),
            ),
            [],
        )
    return (
        wc.weight_copy_report(payload["neurons"], netuid, payload["block"]),
        [ev],
    )


def _run_plan_live(plan: Plan) -> tuple[dict, list[Evidence]]:
    """Fetch live data and run the planned analysis. Returns (result, citations)."""
    client = TaoswapClient()
    try:
        if plan.kind in ("emission_losers", "emission_gainers"):
            subnets, ev = client.list_subnets()
            return em.emission_movers(subnets, window=plan.window, top=plan.top), [ev]
        if plan.kind == "stake_flow":
            # Taoswap does not publish inflow/outflow in one fetch (both
            # fields are null), so flow is measured by diffing two snapshots
            # of alpha_stake. Without a baseline snapshot, say so honestly.
            store = SnapshotStore()
            subnets, ev = client.list_subnets()
            if not store.exists("subnets-list"):
                return {"gainers": [], "losers": [], "needs_snapshot": True}, [ev]
            old_payload, old_ev = store.load("subnets-list")
            new_rows = [s.model_dump() for s in subnets]
            return (
                sf.stake_flow_from_snapshots(
                    old_payload["subnets"], new_rows, top=plan.top
                ),
                [old_ev, ev],
            )
        if plan.kind == "concentration":
            netuid = plan.netuid or DEFAULT_NETUID
            subnet, ev = client.subnet(netuid)
            return conc.concentration_report(subnet), [ev]
        if plan.kind == "price":
            netuid = plan.netuid or DEFAULT_NETUID
            subnet, ev1 = client.subnet(netuid)
            candles, ev2 = client.candles(netuid, resolution="D", limit=30)
            return _price_result(subnet, candles), [ev1, ev2]
        if plan.kind == "reg_cost":
            points, ev = client.reg_cost()
            points = points[-30:]
            first, last = points[0], points[-1]
            change = (last.subnet_reg_cost - first.subnet_reg_cost) / first.subnet_reg_cost * 100
            return {
                "latest": last.subnet_reg_cost,
                "latest_date": last.date,
                "first": first.subnet_reg_cost,
                "change_pct": round(change, 1),
                "min": min(p.subnet_reg_cost for p in points),
                "max": max(p.subnet_reg_cost for p in points),
            }, [ev]
        if plan.kind == "validators":
            validators, ev = client.validators()
            return _validators_result(validators), [ev]
        if plan.kind == "weight_copy":
            return _weight_copy_live(plan.netuid or DEFAULT_NETUID)
        if plan.kind == "momentum":
            subnets, ev = client.list_subnets()
            return mom.momentum_rank(subnets, top=plan.top), [ev]
        return {}, []
    finally:
        client.close()


def _run_plan_fixtures(plan: Plan, fx: dict) -> tuple[dict, list[Evidence]]:
    """Same analyses, on the recorded fixtures (offline, for tests/demos)."""
    subnets = fx["subnets"]
    ev = fx["evidence"]
    if plan.kind in ("emission_losers", "emission_gainers"):
        return em.emission_movers(subnets, window=plan.window, top=plan.top), [ev["subnets_list"]]
    if plan.kind == "stake_flow":
        # Fixtures carry no inflow/outflow (Taoswap does not publish them in
        # one fetch); live flow is a snapshot diff — see test_stakeflow_churn.
        return {"gainers": [], "losers": [], "needs_snapshot": True}, [ev["subnets_list"]]
    if plan.kind == "concentration":
        netuid = plan.netuid or DEFAULT_NETUID
        subnet = fx["subnet_64"] if netuid == 64 else None
        if subnet is None:
            subnet = next((s for s in subnets if s.id == netuid), None)
        if subnet is None:
            raise typer.BadParameter(f"no fixture for subnet {netuid}")
        return conc.concentration_report(subnet), [ev["subnet_64"]]
    if plan.kind == "price":
        return _price_result(fx["subnet_64"], fx["candles_64"]), [ev["subnet_64"], ev["candles_64"]]
    if plan.kind == "reg_cost":
        points = fx["regcost"]
        first, last = points[0], points[-1]
        change = (last.subnet_reg_cost - first.subnet_reg_cost) / first.subnet_reg_cost * 100
        return {
            "latest": last.subnet_reg_cost,
            "latest_date": last.date,
            "first": first.subnet_reg_cost,
            "change_pct": round(change, 1),
            "min": min(p.subnet_reg_cost for p in points),
            "max": max(p.subnet_reg_cost for p in points),
        }, [ev["regcost"]]
    if plan.kind == "validators":
        return _validators_result(fx["validators"]), [ev["validators"]]
    if plan.kind == "weight_copy":
        weights = fx.get("weights_64")
        if weights is None:
            return (
                wc.unavailable_report(
                    plan.netuid or DEFAULT_NETUID,
                    tried=["fixtures/chain_weights_64.json"],
                    reason="no weights fixture recorded",
                ),
                [],
            )
        return (
            wc.weight_copy_report(
                weights["neurons"], weights["netuid"], weights.get("block")
            ),
            [ev["weights_64"]],
        )
    if plan.kind == "momentum":
        return mom.momentum_rank(subnets, top=plan.top), [ev["subnets_list"]]
    return {}, []


def execute_plan(
    plan: Plan, fixtures: Path | None = None
) -> tuple[dict, list[Evidence]]:
    """The single code path for `ask` and `evidence`.

    Returns (result, citations). Fixtures run offline; otherwise live.
    """
    if fixtures is not None:
        return _run_plan_fixtures(plan, _load_fixtures(fixtures))
    return _run_plan_live(plan)


def _narrate(plan: Plan, result: dict, citations: list[Evidence], use_llm: bool) -> Answer:
    template = TemplateNarrator().narrate(plan, result, citations)
    if not use_llm:
        return template
    provider = default_provider()
    if provider is None:
        err.print(
            "[yellow]No LLM key configured (NINETEEN_API_KEY / CHUTES_API_KEY / "
            "TARGON_API_KEY). Using the template narrator.[/yellow]"
        )
        return template
    system = (
        "You narrate pre-computed Bittensor network analysis. "
        "Only use the numbers given in the JSON. Never compute, estimate, or "
        "invent numbers. Answer in 3-5 short sentences."
    )
    user = f"Question: {plan.question}\nAnalysis result (JSON):\n{json.dumps(result, indent=1)}"
    try:
        text = provider.complete(system, user)
    except Exception as e:
        err.print(f"[yellow]{provider.name} failed ({e}); using template.[/yellow]")
        return template
    if not validate_numbers_against_results(text, result):
        err.print(
            "[yellow]LLM output failed number validation (a figure was not in "
            "the analysis); using template.[/yellow]"
        )
        return template
    return Answer(
        title=template.title,
        lines=[text],
        citations=citations,
        via=provider.name,
    )


def _git_commit() -> str | None:
    """Best-effort short git commit of this repo (None when unavailable)."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parent.parent.parent,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def _canonical_json(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _write_atomic(path: Path, data: bytes, force: bool) -> None:
    if path.exists() and not force:
        raise typer.BadParameter(
            f"{path} already exists — pass --force to overwrite"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


@app.command()
def ask(
    question: str = typer.Argument(..., help="Plain-language question about the network."),
    llm: bool = typer.Option(False, "--llm", help="Narrate via the LLM provider (needs a key)."),
    fixtures: Path | None = typer.Option(
        None, "--fixtures", help="Use recorded fixtures instead of live data."
    ),
):
    """Ask a question about the Bittensor network."""
    plan = route(question)
    result, citations = execute_plan(plan, fixtures)
    answer = _narrate(plan, result, citations, use_llm=llm)
    console.print(answer.render())
    if answer.via != "template":
        console.print(f"\n[narrated via {answer.via}]")


@app.command()
def evidence(
    question: str = typer.Argument(..., help="Question to run and bundle as evidence."),
    out: Path | None = typer.Option(
        None, "--out", help="Output path (default: evidence-<timestamp>.json in cwd)."
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing output file."),
    fixtures: Path | None = typer.Option(
        None, "--fixtures", help="Use recorded fixtures instead of live data."
    ),
):
    """Run a question and write a machine-readable evidence bundle (JSON).

    The bundle is a serialization of exactly what `ask` computes for the
    same question — same plan, same result — plus citations, tool
    versions, and a bundle hash. No polling, no live loop.
    """
    plan = route(question)
    result, citations = execute_plan(plan, fixtures)
    bundle = {
        "tool": "subnetsage",
        "version": __version__,
        "git_commit": _git_commit(),
        "generated_at": now_iso(),
        "question": question,
        "plan": {
            "kind": plan.kind,
            "netuid": plan.netuid,
            "window": plan.window,
            "top": plan.top,
        },
        "result": result,
        "citations": [c.__dict__ for c in citations],
    }
    bundle["bundle_sha256"] = hashlib.sha256(
        _canonical_json({k: v for k, v in bundle.items()})
    ).hexdigest()
    path = out or Path(f"evidence-{bundle['generated_at'].replace(':', '').replace('-', '')}.json")
    _write_atomic(path, _canonical_json(bundle) + b"\n", force)
    console.print(f"Wrote evidence bundle -> {path} (sha {bundle['bundle_sha256'][:16]})")


@app.command()
def snapshot(
    netuid: int = typer.Option(64, "--netuid", help="Subnet to snapshot."),
    all_subnets: bool = typer.Option(False, "--all", help="Snapshot the whole subnet list."),
    validators: bool = typer.Option(False, "--validators", help="Snapshot the validator list."),
    out_dir: Path = typer.Option(Path.home() / ".cache" / "subnetsage" / "snapshots"),
):
    """Save a JSON snapshot of live data for later diffing."""
    store = SnapshotStore(out_dir)
    client = TaoswapClient()
    try:
        if all_subnets:
            subnets, ev = client.list_subnets()
            payload = {"subnets": [s.model_dump() for s in subnets]}
            p = store.save("subnets-list", payload, ev)
            console.print(f"Saved {len(subnets)} subnets -> {p}")
        if validators:
            vals, ev = client.validators()
            payload = {"validators": [v.model_dump() for v in vals]}
            p = store.save("validators", payload, ev)
            console.print(f"Saved {len(vals)} validators -> {p}")
        if not all_subnets and not validators:
            subnet, ev = client.subnet(netuid)
            p = store.save(f"subnet-{netuid}", subnet.model_dump(), ev)
            console.print(f"Saved subnet {netuid} -> {p}")
    finally:
        client.close()


@app.command()
def dashboard(
    out: Path = typer.Option(
        Path("subnetsage-dashboard.html"),
        "--out",
        help="Output HTML path (default: subnetsage-dashboard.html in cwd).",
    ),
    snapshots_dir: Path = typer.Option(
        Path.home() / ".cache" / "subnetsage" / "snapshots",
        "--snapshots-dir",
        help="Directory holding sage snapshots.",
    ),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing output file."),
):
    """Generate a self-contained static HTML dashboard from snapshots.

    No server, no JavaScript, no external assets — the file is ready for
    GitHub Pages. Sections whose snapshot is missing render a "missing"
    note instead of failing. Run `sage snapshot --all` (and
    `sage snapshot --validators`) first for a full page.
    """
    from .dashboard import render_dashboard

    html = render_dashboard(snapshots_dir)
    _write_atomic(out, html.encode("utf-8"), force)
    console.print(f"Wrote dashboard -> {out}")


@app.command()
def backtest(
    top: int = typer.Option(20, "--top", help="Universe: top N subnets by emission share."),
    days: int = typer.Option(120, "--days", help="Daily candles fetched per subnet."),
    top_n: int = typer.Option(5, "--top-n", help="Momentum picks per rebalance."),
    out: Path | None = typer.Option(None, "--out", help="Write the JSON report to this path."),
    force: bool = typer.Option(False, "--force", help="Overwrite an existing output file."),
):
    """Run the momentum backtest baseline (see docs/backtest.md).

    Universe is the top N subnets by emission share (a documented limit,
    not the whole network). Fetches daily candles per subnet, so this
    takes a while — progress goes to stderr.
    """
    client = TaoswapClient()
    try:
        subnets, ev = client.list_subnets()
        ranked = sorted(
            (s for s in subnets if s.emission_percent is not None),
            key=lambda s: s.emission_percent,
            reverse=True,
        )[:top]
        series: dict[int, list[Candle]] = {}
        for s in ranked:
            try:
                candles, _ = client.candles(s.id, resolution="D", limit=days)
            except Exception as e:
                err.print(f"[yellow]SN{s.id}: candles failed ({e}); skipped.[/yellow]")
                continue
            if candles:
                series[s.id] = candles
            err.print(f"fetched SN{s.id} ({len(candles)} candles)")
    finally:
        client.close()
    result = mom.backtest(series, top_n=top_n)
    console.print(json.dumps(result, indent=1))
    if out is not None:
        _write_atomic(out, _canonical_json(result) + b"\n", force)
        console.print(f"Wrote backtest report -> {out}")


@app.command()
def mcp():
    """Run the MCP server (stdio). Stdout is the protocol channel — logs go to stderr only."""
    import anyio

    from .mcp_server import serve

    anyio.run(serve)


@app.command()
def version():
    """Print the version."""
    console.print(f"subnetsage {__version__}")


if __name__ == "__main__":
    app()
