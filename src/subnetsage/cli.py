"""SubnetSage CLI: `sage ask|snapshot|version`.

Read-only by design: every command fetches public data and prints an
answer. No wallet is created, nothing is signed, nothing is submitted.
"""

from __future__ import annotations

import json
import sys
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
from .analysis import stakeflow as sf
from .data.models import Candle, RegCostPoint, SubnetSummary, Validator
from .data.snapshots import SnapshotStore
from .data.taoswap import TaoswapClient
from .evidence import Evidence

app = typer.Typer(add_completion=False, help="An agentic analyst for the Bittensor network.")
console = Console()
err = Console(stderr=True)

DEFAULT_NETUID = 64  # Chutes, the best-known subnet, when no netuid is named


def _load_fixtures(fixtures_dir: Path) -> dict:
    def load(name: str):
        return json.loads((fixtures_dir / name).read_text())

    return {
        "subnets": [SubnetSummary.model_validate(s) for s in load("taoswap_subnets_list.json")],
        "subnet_64": SubnetSummary.model_validate(load("taoswap_subnet_64.json")),
        "candles_64": [Candle.model_validate(c) for c in load("taoswap_candles_64.json")["results"]],
        "regcost": [RegCostPoint.model_validate(p) for p in load("taoswap_regcost.json")["results"]],
        "validators": [Validator.model_validate(v) for v in load("taoswap_validators.json")],
    }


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
            first, last = candles[0], candles[-1]
            change = (last.close - first.close) / first.close * 100 if first.close else 0.0
            result = {
                "netuid": netuid,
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
            return result, [ev1, ev2]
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
            }, [ev]
        return {}, []
    finally:
        client.close()


def _run_plan_fixtures(plan: Plan, fx: dict) -> tuple[dict, list[Evidence]]:
    """Same analyses, on the recorded fixtures (offline, for tests/demos)."""
    subnets = fx["subnets"]
    if plan.kind in ("emission_losers", "emission_gainers"):
        return em.emission_movers(subnets, window=plan.window, top=plan.top), []
    if plan.kind == "stake_flow":
        # Fixtures carry no inflow/outflow (Taoswap does not publish them in
        # one fetch); live flow is a snapshot diff — see test_stakeflow_churn.
        return {"gainers": [], "losers": [], "needs_snapshot": True}, []
    if plan.kind == "concentration":
        netuid = plan.netuid or DEFAULT_NETUID
        subnet = fx["subnet_64"] if netuid == 64 else None
        if subnet is None:
            subnet = next((s for s in subnets if s.id == netuid), None)
        if subnet is None:
            raise typer.BadParameter(f"no fixture for subnet {netuid}")
        return conc.concentration_report(subnet), []
    if plan.kind == "price":
        candles = fx["candles_64"]
        subnet = fx["subnet_64"]
        first, last = candles[0], candles[-1]
        change = (last.close - first.close) / first.close * 100 if first.close else 0.0
        return {
            "netuid": 64,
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
        }, []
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
        }, []
    if plan.kind == "validators":
        validators = fx["validators"]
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
        }, []
    return {}, []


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
    if fixtures is not None:
        fx = _load_fixtures(fixtures)
        result, citations = _run_plan_fixtures(plan, fx)
    else:
        result, citations = _run_plan_live(plan)
    answer = _narrate(plan, result, citations, use_llm=llm)
    console.print(answer.render())
    if answer.via != "template":
        console.print(f"\n[narrated via {answer.via}]")


@app.command()
def snapshot(
    netuid: int = typer.Option(64, "--netuid", help="Subnet to snapshot."),
    all_subnets: bool = typer.Option(False, "--all", help="Snapshot the whole subnet list."),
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
        else:
            subnet, ev = client.subnet(netuid)
            p = store.save(f"subnet-{netuid}", subnet.model_dump(), ev)
            console.print(f"Saved subnet {netuid} -> {p}")
    finally:
        client.close()


@app.command()
def version():
    """Print the version."""
    console.print(f"subnetsage {__version__}")


if __name__ == "__main__":
    app()
