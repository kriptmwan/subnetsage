"""MCP server (stdio) for SubnetSage.

Five tools over the same deterministic analyses as the CLI — the MCP
layer calls the same functions, it never re-implements an analysis:

- ask_network: route a question, run the analysis, narrate (template).
- subnet_health: Taoswap detail + metagraphed surfaces + chain block.
- emission_drift: biggest emission-share movers.
- concentration: HHI / Nakamoto / top-10 share for one subnet.
- weight_copy_check: validator weight-vector similarity (see
  analysis/weightcopy.py).

Stdout discipline (Gate 1 Phase 2): stdout is the JSON-RPC channel.
All logging goes to stderr, `warnings` are routed to stderr, and this
module never prints. Blocking SDK/HTTP calls run in a worker thread
under a 60 s per-tool deadline.

Error schema (Gate 1 Phase 2): every failure returns a CallToolResult
with isError=True AND structuredContent carrying
{error: {code, message, tool, retryable}}. Validation errors (bad
input), upstream errors (Taoswap 5xx, SDK timeout) and *unavailable*
are distinguished — unavailable is a SUCCESSFUL result with a status
field, not an error.
"""

from __future__ import annotations

import json
import logging
import sys
import warnings
from typing import Annotated

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent
from pydantic import Field

from . import __version__
from .agent.narrator import TemplateNarrator
from .agent.planner import route
from .analysis import concentration as conc
from .analysis import emission as em
from .analysis import weightcopy as wc
from .data.chain import ChainAdapter, ChainUnavailable
from .data.metagraphed import MetagraphedClient
from .data.taoswap import TaoswapClient, TaoswapError
from .evidence import Evidence

TOOL_TIMEOUT_S = 60.0

# --- stdout discipline: everything that is not JSON-RPC goes to stderr.
logging.basicConfig(stream=sys.stderr, level=logging.WARNING)
for _name in ("httpx", "httpcore", "bittensor"):
    logging.getLogger(_name).setLevel(logging.WARNING)
warnings.simplefilter("always")


def _warn_to_stderr(message, category, filename, lineno, file=None, line=None):
    print(f"{filename}:{lineno}: {category.__name__}: {message}", file=sys.stderr)


warnings.showwarning = _warn_to_stderr

server = MCPServer(
    name="subnetsage",
    version=__version__,
    instructions=(
        "SubnetSage: deterministic Bittensor network analysis. Every tool "
        "returns numbers computed by code from fetched sources, with "
        "citations. The LLM never computes. Weight-copy verdicts are "
        "heuristics (confidence: heuristic)."
    ),
)


def _ok(payload: dict) -> CallToolResult:
    text = json.dumps(payload, indent=1, ensure_ascii=False)
    return CallToolResult(
        content=[TextContent(type="text", text=text)],
        structured_content=payload,
    )


def _err(code: str, message: str, tool: str, retryable: bool) -> CallToolResult:
    envelope = {
        "ok": False,
        "error": {"code": code, "message": message, "tool": tool, "retryable": retryable},
    }
    return CallToolResult(
        content=[
            TextContent(type="text", text=json.dumps(envelope, indent=1))
        ],
        structured_content=envelope,
        is_error=True,
    )


def _citations(evs: list[Evidence]) -> list[dict]:
    return [e.__dict__ for e in evs]


async def _run_blocking(fn, *args):
    """Run a blocking (sync) callable in a worker thread, with a deadline."""
    with anyio.fail_after(TOOL_TIMEOUT_S):
        return await anyio.to_thread.run_sync(fn, *args)


def _ask_network_sync(question: str) -> dict:
    from .cli import execute_plan

    plan = route(question)
    result, citations = execute_plan(plan)
    answer = TemplateNarrator().narrate(plan, result, citations)
    return {
        "ok": True,
        "route": {"kind": plan.kind, "netuid": plan.netuid, "window": plan.window},
        "question": question,
        "title": answer.title,
        "lines": answer.lines,
        "citations": _citations(citations),
    }


def _subnet_health_sync(netuid: int) -> dict:
    client = TaoswapClient()
    meta = MetagraphedClient()
    try:
        subnet, ev1 = client.subnet(netuid)
        block = None
        try:
            adapter = ChainAdapter()
            block, _ = adapter.block()
        except ChainUnavailable:
            block = None
        try:
            mg, ev2 = meta.subnet(netuid)
            services = mg.get("services") or mg.get("endpoints") or []
            mg_summary = {
                "keys": sorted(mg.keys()),
                "service_count": len(services) if isinstance(services, list) else None,
            }
            mg_ev = ev2
        except Exception:
            mg_summary = {"keys": [], "service_count": None}
            mg_ev = None
        return {
            "ok": True,
            "netuid": netuid,
            "name": subnet.name,
            "emission_percent": subnet.emission_percent,
            "price": subnet.price,
            "price_evolution_d_30": subnet.price_evolution_d_30,
            "hhi_normalized": subnet.hhi_normalized,
            "nakamoto_coefficient": subnet.nakamoto_coefficient,
            "holders_count": subnet.holders_count,
            "active_miners": subnet.active_miners,
            "chain_block": block,
            "metagraphed": mg_summary,
            "citations": _citations([e for e in (ev1, mg_ev) if e is not None]),
        }
    finally:
        client.close()
        meta.close()


def _emission_drift_sync(window: str, top_n: int) -> dict:
    client = TaoswapClient()
    try:
        subnets, ev = client.list_subnets()
        return {
            "ok": True,
            **em.emission_movers(subnets, window=window, top=top_n),
            "citations": _citations([ev]),
        }
    finally:
        client.close()


def _concentration_sync(netuid: int) -> dict:
    client = TaoswapClient()
    try:
        subnet, ev = client.subnet(netuid)
        return {
            "ok": True,
            **conc.concentration_report(subnet),
            "citations": _citations([ev]),
        }
    finally:
        client.close()


def _weight_copy_sync(netuid: int) -> dict:
    adapter = ChainAdapter()
    try:
        payload, ev = adapter.neurons_with_weights(netuid)
    except ChainUnavailable as e:
        return {
            "ok": True,
            **wc.unavailable_report(
                netuid,
                tried=["neurons.all(netuid, lite=False)", "weights namespace"],
                reason=str(e),
            ),
            "citations": [],
        }
    return {
        "ok": True,
        **wc.weight_copy_report(payload["neurons"], netuid, payload["block"]),
        "citations": _citations([ev]),
    }


@server.tool()
async def ask_network(
    question: Annotated[str, Field(min_length=1, max_length=500)],
) -> CallToolResult:
    """Ask a plain-language question about the Bittensor network.

    Routes deterministically to one analysis and returns the template
    narration with citations. The router is a keyword router, not an
    LLM call; the chosen route is returned in the response.
    """
    try:
        return _ok(await _run_blocking(_ask_network_sync, question))
    except TimeoutError:
        return _err("timeout", "ask_network exceeded 60 s", "ask_network", True)
    except Exception as e:
        return _err("upstream_error", str(e), "ask_network", True)


@server.tool()
async def subnet_health(
    netuid: Annotated[int, Field(ge=0, le=255)] = 64,
) -> CallToolResult:
    """Health summary for one subnet: Taoswap detail, metagraphed surfaces, chain block."""
    try:
        return _ok(await _run_blocking(_subnet_health_sync, netuid))
    except TimeoutError:
        return _err("timeout", "subnet_health exceeded 60 s", "subnet_health", True)
    except (TaoswapError, ChainUnavailable) as e:
        return _err("upstream_error", str(e), "subnet_health", True)
    except Exception as e:
        return _err("upstream_error", str(e), "subnet_health", True)


@server.tool()
async def emission_drift(
    window: Annotated[str, Field(pattern="^(d1|d30)$")] = "d30",
    top_n: Annotated[int, Field(ge=1, le=50)] = 5,
) -> CallToolResult:
    """Subnets gaining/losing the most emission share in the last 24h (d1) or 30 days (d30)."""
    try:
        return _ok(await _run_blocking(_emission_drift_sync, window, top_n))
    except TimeoutError:
        return _err("timeout", "emission_drift exceeded 60 s", "emission_drift", True)
    except (TaoswapError, ChainUnavailable) as e:
        return _err("upstream_error", str(e), "emission_drift", True)
    except Exception as e:
        return _err("upstream_error", str(e), "emission_drift", True)


@server.tool()
async def concentration(
    netuid: Annotated[int, Field(ge=0, le=255)] = 64,
) -> CallToolResult:
    """Concentration report for one subnet: HHI, Nakamoto coefficient, top-10 share."""
    try:
        return _ok(await _run_blocking(_concentration_sync, netuid))
    except TimeoutError:
        return _err("timeout", "concentration exceeded 60 s", "concentration", True)
    except (TaoswapError, ChainUnavailable) as e:
        return _err("upstream_error", str(e), "concentration", True)
    except Exception as e:
        return _err("upstream_error", str(e), "concentration", True)


@server.tool()
async def weight_copy_check(
    netuid: Annotated[int, Field(ge=0, le=255)] = 64,
) -> CallToolResult:
    """Weight-copy check for one subnet: validator weight-vector similarity.

    Returns the similarity distribution, exact-duplicate vector groups,
    and a verdict. Thresholds are heuristics (confidence: heuristic).
    If the weights matrix cannot be resolved, returns a successful
    result with status 'unavailable' and the diagnostic detail.
    """
    try:
        return _ok(await _run_blocking(_weight_copy_sync, netuid))
    except TimeoutError:
        return _err("timeout", "weight_copy_check exceeded 60 s", "weight_copy_check", True)
    except Exception as e:
        return _err("upstream_error", str(e), "weight_copy_check", True)


async def serve() -> None:
    """Run the MCP server on stdio. Stdout is the protocol channel."""
    await server.run_stdio_async()
