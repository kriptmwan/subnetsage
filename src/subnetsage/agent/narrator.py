"""Narrator: turn analysis results into an answer.

The template narrator is the contract — it works with no key, no network
beyond the data fetch, and no LLM. An LLM narrator (see providers.py) must
produce the same Answer shape, and its output is post-validated: every
number it prints must appear in the analysis results, or the answer falls
back to the template. The LLM never computes; it only narrates numbers the
code produced.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..evidence import Evidence
from .planner import HELP_TEXT, Plan

_NUM_RE = re.compile(r"-?\d[\d,]*\.?\d*")


@dataclass
class Answer:
    title: str
    lines: list[str]
    citations: list[Evidence] = field(default_factory=list)
    via: str = "template"  # "template" or the provider name

    def render(self) -> str:
        out = [self.title, ""]
        out.extend(self.lines)
        if self.citations:
            out.append("")
            out.append("Sources:")
            for c in self.citations:
                out.append(f"  - {c.citation()}")
        return "\n".join(out)


class TemplateNarrator:
    """Deterministic narration: fill fixed templates with computed numbers."""

    def narrate(self, plan: Plan, result: dict, citations: list[Evidence]) -> Answer:
        fn = {
            "emission_losers": self._emission,
            "emission_gainers": self._emission,
            "concentration": self._concentration,
            "price": self._price,
            "stake_flow": self._stake_flow,
            "reg_cost": self._reg_cost,
            "validators": self._validators,
            "help": self._help,
        }.get(plan.kind, self._help)
        return fn(plan, result, citations)

    def _emission(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        rows = r["losers"] if plan.kind == "emission_losers" else r["gainers"]
        direction = "lost" if plan.kind == "emission_losers" else "gained"
        window = "last 24h" if r["window"] == "d1" else "last 30 days"
        lines = [
            f"Subnets that {direction} the most emission share in the {window}:"
        ]
        for row in rows:
            lines.append(
                f"  - SN{row['netuid']} ({row.get('name') or 'unnamed'}): "
                f"{row['evolution_pct']:+.2f}% (emission share now {row['emission_percent']:.4f}%)"
            )
        return Answer(
            title=f"Emission {direction} — {window}",
            lines=lines,
            citations=cits,
        )

    def _concentration(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        lines = [
            f"SN{r['netuid']} ({r.get('name') or 'unnamed'}): {r['verdict']}.",
            f"  - HHI (normalized): {r['hhi_normalized']}",
            f"  - Nakamoto coefficient: {r['nakamoto']} holders control >50%",
            f"  - Top-10 holders share: {r['top10_share']}",
            f"  - Holders: {r['holders']}",
        ]
        return Answer(title=f"Concentration — SN{r['netuid']}", lines=lines, citations=cits)

    def _price(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        lines = [
            f"SN{r['netuid']} ({r.get('name') or 'unnamed'}): "
            f"{r['change_pct']:+.2f}% over {r['days']} days "
            f"(from {r['first_close']} to {r['last_close']} TAO/alpha).",
            f"  - 7-day change: {r['chg_7d']:+.2f}% | 30-day change: {r['chg_30d']:+.2f}%",
            f"  - Latest daily candle: open {r['last_open']}, high {r['last_high']}, "
            f"low {r['last_low']}, close {r['last_close']}, volume {r['last_volume']}",
        ]
        return Answer(title=f"Price — SN{r['netuid']}", lines=lines, citations=cits)

    def _stake_flow(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        if r.get("needs_snapshot"):
            return Answer(
                title="Stake flow — no baseline yet",
                lines=[
                    "Stake flow is measured by diffing two snapshots of the "
                    "subnet list (Taoswap does not publish flow in one fetch).",
                    "Run `sage snapshot --all` now to set a baseline, then ask "
                    "again after some time has passed.",
                ],
                citations=cits,
            )
        if not r["gainers"] and not r["losers"]:
            return Answer(
                title="Stake flow — no measurable change",
                lines=[
                    "No subnet's alpha stake moved measurably between the two "
                    "snapshots. Take a new baseline with `sage snapshot --all` "
                    "and ask again later.",
                ],
                citations=cits,
            )
        lines = ["Stake is flowing into these subnets (net inflow):"]
        for row in r["gainers"]:
            lines.append(self._flow_row(row, positive=True))
        lines.append("And out of these (net outflow):")
        for row in r["losers"]:
            lines.append(self._flow_row(row, positive=False))
        return Answer(title="Stake flow", lines=lines, citations=cits)

    @staticmethod
    def _flow_row(row: dict, positive: bool) -> str:
        name = row.get("name") or "unnamed"
        if "delta" in row:
            # Snapshot diff: alpha-stake change between two snapshots.
            return (
                f"  - SN{row['netuid']} ({name}): alpha stake "
                f"{row['old_alpha_stake']} -> {row['new_alpha_stake']} "
                f"(change {row['delta']:+.2f})"
            )
        sign = "+" if positive else ""
        return (
            f"  - SN{row['netuid']} ({name}): "
            f"net {sign}{row['net_flow']} (in {row['inflow']}, out {row['outflow']})"
        )

    def _reg_cost(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        lines = [
            f"Subnet registration cost: {r['latest']} TAO on {r['latest_date']} "
            f"(30 days ago: {r['first']} TAO, change {r['change_pct']:+.1f}%).",
            f"  - 30-day range: {r['min']} – {r['max']} TAO.",
        ]
        return Answer(title="Registration cost trend", lines=lines, citations=cits)

    def _validators(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        lines = ["Top validators by total stake:"]
        for v in r["top"]:
            lines.append(
                f"  - {v['hotkey'][:12]}…: {v['total_stake']} TAO "
                f"(take {v['take']}%, {v['delegators']} delegators)"
            )
        lines.append(f"Concentration of validator stake: HHI {r['hhi']}, Gini {r['gini']}.")
        return Answer(title="Top validators", lines=lines, citations=cits)

    def _help(self, plan: Plan, r: dict, cits: list[Evidence]) -> Answer:
        return Answer(
            title="What can I answer?",
            lines=HELP_TEXT.splitlines(),
            citations=cits,
        )


def numbers_in(text: str) -> list[float]:
    """All numbers printed in a text, for post-validation of LLM output."""
    out = []
    for m in _NUM_RE.finditer(text):
        try:
            out.append(float(m.group(0).replace(",", "")))
        except ValueError:
            continue
    return out


def validate_numbers_against_results(text: str, result: dict) -> bool:
    """True if every number in `text` appears (within 0.5%) in `result`.

    Numbers that fail the check mean the narrator invented a figure; the
    caller must then fall back to the template answer.
    """
    result_numbers: list[float] = []

    def collect(obj):
        if isinstance(obj, (int, float)):
            result_numbers.append(float(obj))
        elif isinstance(obj, dict):
            for v in obj.values():
                collect(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                collect(v)

    collect(result)
    for n in numbers_in(text):
        if not result_numbers:
            return False
        closest = min(result_numbers, key=lambda x: abs(x - n))
        denom = max(abs(n), abs(closest), 1e-9)
        if abs(n - closest) / denom > 0.005:
            return False
    return True
