"""Static HTML dashboard, generated from snapshots.

One self-contained file: no JavaScript, no external assets, no server,
no live polling. All data is escaped with ``html.escape`` and never
placed in ``href``/``src``/``style``/event handlers. A test greps the
output for external references and fails if any appear.

Sections render from snapshots; a missing snapshot renders a "missing"
note instead of failing the page. Row counts are capped (top 5
emission movers, top 5 momentum, top 10 validators) with a "showing
top N" note. Lists are sorted deterministically so regeneration is
diff-stable.
"""

from __future__ import annotations

import html
from pathlib import Path

from . import __version__
from .analysis import concentration as conc
from .analysis import emission as em
from .analysis import momentum as mom
from .data.models import SubnetSummary, Validator
from .data.snapshots import SnapshotStore
from .evidence import Evidence, now_iso

MAX_ROWS = {"emission": 5, "momentum": 5, "validators": 10}


def _esc(value) -> str:
    return html.escape(str(value), quote=True)


def _section(title: str, body: str) -> str:
    return f"<section><h2>{_esc(title)}</h2>\n{body}</section>\n"


def _missing(what: str, command: str) -> str:
    return (
        f"<p class=\"missing\">Missing: {_esc(what)}. "
        f"Run <code>{_esc(command)}</code> first.</p>\n"
    )


def _table(headers: list[str], rows: list[list]) -> str:
    head = "".join(f"<th>{_esc(h)}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_esc(c)}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>\n"


def _sources_line(evidence: Evidence) -> str:
    return (
        f"<p class=\"source\">Source: {_esc(evidence.source)} "
        f"{_esc(evidence.endpoint)} — data as of {_esc(evidence.fetched_at)}, "
        f"sha {_esc(evidence.payload_hash)}"
        + (f", block {_esc(evidence.block)}" if evidence.block is not None else "")
        + ".</p>\n"
    )


def render_dashboard(
    snapshots_dir: Path,
    version: str = __version__,
    git_commit: str | None = None,
) -> str:
    store = SnapshotStore(snapshots_dir)
    parts: list[str] = []
    gen = f"subnetsage {version}" + (f" ({git_commit})" if git_commit else "")

    # --- subnet list sections (emission + momentum) ---
    if store.exists("subnets-list"):
        payload, ev = store.load("subnets-list")
        subnets = [SubnetSummary.model_validate(s) for s in payload["subnets"]]
        movers = em.emission_movers(subnets, window="d30", top=MAX_ROWS["emission"])
        rows = [
            [f"SN{r['netuid']}", r.get("name") or "unnamed", f"{r['evolution_pct']:+.2f}%"]
            for r in movers["losers"]
        ]
        parts.append(
            _section(
                "Emission losers — last 30 days",
                _table(["Subnet", "Name", "Change"], rows)
                + f"<p>Showing top {MAX_ROWS['emission']}.</p>\n"
                + _sources_line(ev),
            )
        )
        rank = mom.momentum_rank(subnets, top=MAX_ROWS["momentum"])
        rows = [
            [f"SN{r['netuid']}", r.get("name") or "unnamed", f"{r['return_30d_pct']:+.2f}%"]
            for r in rank["top"]
        ]
        parts.append(
            _section(
                "Momentum — top subnets by 30-day return",
                _table(["Subnet", "Name", "30d return"], rows)
                + f"<p>Showing top {MAX_ROWS['momentum']} of {rank['universe']} ranked; "
                f"{rank['excluded_no_data']} excluded for missing data. "
                "Momentum is a historical ranking, not a forecast.</p>\n"
                + _sources_line(ev),
            )
        )
    else:
        parts.append(
            _section(
                "Emission losers — last 30 days",
                _missing("subnets-list snapshot", "sage snapshot --all"),
            )
        )
        parts.append(
            _section(
                "Momentum — top subnets by 30-day return",
                _missing("subnets-list snapshot", "sage snapshot --all"),
            )
        )

    # --- single-subnet concentration ---
    if store.exists("subnet-64"):
        payload, ev = store.load("subnet-64")
        report = conc.concentration_report(SubnetSummary.model_validate(payload))
        parts.append(
            _section(
                f"Concentration — SN{report['netuid']}",
                f"<p>{_esc(report['verdict'])}.</p>\n"
                + _table(
                    ["Metric", "Value"],
                    [
                        ["HHI (normalized)", report["hhi_normalized"]],
                        ["Nakamoto coefficient", report["nakamoto"]],
                        ["Top-10 holders share", report["top10_share"]],
                        ["Holders", report["holders"]],
                    ],
                )
                + _sources_line(ev),
            )
        )
    else:
        parts.append(
            _section(
                "Concentration — SN64",
                _missing("subnet-64 snapshot", "sage snapshot --netuid 64"),
            )
        )

    # --- top validators ---
    if store.exists("validators"):
        payload, ev = store.load("validators")
        validators = [Validator.model_validate(v) for v in payload["validators"]]
        ranked = sorted(
            (v for v in validators if v.total_stake),
            key=lambda v: v.total_stake,
            reverse=True,
        )[: MAX_ROWS["validators"]]
        stakes = [v.total_stake for v in validators if v.total_stake]
        rows = [
            [
                v.validator_hotkey[:12] + "…",
                f"{round(v.total_stake, 2)}",
                v.take if v.take is not None else "—",
                v.count_delegators if v.count_delegators is not None else "—",
            ]
            for v in ranked
        ]
        parts.append(
            _section(
                "Top validators by stake",
                _table(["Hotkey", "Total stake (TAO)", "Take %", "Delegators"], rows)
                + f"<p>Showing top {MAX_ROWS['validators']}. Validator-stake "
                f"concentration: HHI {round(conc.hhi(stakes), 4)}, "
                f"Gini {round(conc.gini(stakes), 4)}.</p>\n"
                + _sources_line(ev),
            )
        )
    else:
        parts.append(
            _section(
                "Top validators by stake",
                _missing("validators snapshot", "sage snapshot --validators"),
            )
        )

    body = "".join(parts)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>SubnetSage dashboard</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 900px; margin: 2em auto; padding: 0 1em; color: #111; }}
h1 {{ font-size: 1.6em; }} h2 {{ font-size: 1.2em; margin-top: 1.5em; }}
table {{ border-collapse: collapse; width: 100%; }} th, td {{ border: 1px solid #ccc; padding: 0.3em 0.6em; text-align: left; }}
th {{ background: #f0f0f0; }} .missing {{ color: #856404; }} .source {{ color: #555; font-size: 0.85em; }}
.disclaimer {{ border: 1px solid #c00; padding: 0.8em; margin-top: 2em; }}
footer {{ color: #555; font-size: 0.85em; margin-top: 2em; }}
</style>
</head>
<body>
<h1>SubnetSage dashboard</h1>
<p>Deterministic Bittensor network analysis. Every number below comes from a cited snapshot — no live polling, no JavaScript.</p>
<div class="disclaimer"><strong>Read this first:</strong> momentum and backtest figures are historical baselines, never forecasts. Results are subject to survivorship bias: subnets that deregistered vanish from the data, so only the relative comparison between a strategy and its benchmark is defensible, not absolute returns. Nothing here is financial advice.</div>
{body}
<footer>Generated {_esc(now_iso())} by {_esc(gen)}. Regenerate with <code>sage dashboard</code> after refreshing snapshots.</footer>
</body>
</html>
"""
