"""Planner: turn a plain-language question into a deterministic plan.

The planner is a keyword router, not an LLM call: the question maps to one
of the deterministic analyses, with parameters (netuid, window, top-N).
Anything it cannot route returns the help plan, which lists what the tool
can answer — it never guesses an analysis.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_NETUID_RE = re.compile(r"(?:subnet|sn|netuid)\s*#?\s*(\d+)", re.IGNORECASE)


@dataclass
class Plan:
    kind: str
    netuid: int | None = None
    window: str = "d30"
    top: int = 5
    question: str = ""
    params: dict = field(default_factory=dict)


def extract_netuid(question: str) -> int | None:
    m = _NETUID_RE.search(question)
    return int(m.group(1)) if m else None


def route(question: str) -> Plan:
    q = question.lower()
    netuid = extract_netuid(question)
    if any(w in q for w in ("weight", "copi", "identical", "weight-copy", "weight copy")):
        return Plan(kind="weight_copy", netuid=netuid, question=question)
    if any(w in q for w in ("momentum", "moment")):
        return Plan(kind="momentum", netuid=netuid, question=question)
    if any(w in q for w in ("emission", "emisi")):
        if "gain" in q or "naik" in q or "most" in q and "gain" in q:
            return Plan(kind="emission_gainers", window=_window(q), question=question)
        return Plan(kind="emission_losers", window=_window(q), question=question)
    if any(w in q for w in ("concentrat", "centraliz", "hhi", "gini", "nakamoto", "pusat")):
        return Plan(kind="concentration", netuid=netuid, question=question)
    if any(w in q for w in ("price", "harga", "candle")):
        return Plan(kind="price", netuid=netuid, question=question)
    if any(w in q for w in ("validator", "churn")):
        return Plan(kind="validators", netuid=netuid, question=question)
    if any(w in q for w in ("stake", "flow", "inflow", "outflow", "aliran")):
        return Plan(kind="stake_flow", question=question)
    if any(w in q for w in ("registration", "registrasi", "reg cost", "burn")):
        return Plan(kind="reg_cost", question=question)
    return Plan(kind="help", question=question)


def _window(q: str) -> str:
    if "24h" in q or "1 day" in q or "today" in q or "hari ini" in q:
        return "d1"
    return "d30"


HELP_TEXT = (
    "I can answer these kinds of questions:\n"
    "- Which subnets lost/gained the most emission share? "
    '("which subnets lost the most emission share in the last 30 days?")\n'
    '- Is a subnet concentrated? ("is subnet 64 concentrated?")\n'
    '- How has a subnet price moved? ("how has subnet 64 price moved?")\n'
    "- Where is stake flowing? (\"where is stake flowing?\")\n"
    '- What does registration cost? ("what is the subnet registration cost trend?")\n'
    '- Who are the top validators? ("who are the top validators by stake?")\n'
    '- Which subnets have the strongest momentum? ("which subnets have the strongest momentum?")\n'
    '- Are validators on a subnet copying weights? ("are validators on subnet 64 copying weights?")'
)
