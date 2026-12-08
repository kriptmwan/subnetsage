"""Tests for the MCP server (mcp_server.py).

- Import-time network test: importing the module must not touch the
  network (no client construction at import).
- Stdout-purity subprocess test: every line the server writes to stdout
  must be valid JSON-RPC — no log lines may leak onto the protocol
  channel. A validation-error call is used so the test stays offline.
- Error-schema unit tests: _err returns isError=True AND a structured
  error envelope; _ok returns the payload as structured content.
"""

import json
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from subnetsage.mcp_server import _err, _ok

ROOT = Path(__file__).parent.parent


def test_import_makes_no_network_calls(monkeypatch):
    """Importing mcp_server must not open any socket."""
    for mod in [m for m in list(sys.modules) if m.startswith("subnetsage.mcp_server")]:
        del sys.modules[mod]

    def _blocked(*a, **k):
        raise AssertionError("network touched at import time")

    monkeypatch.setattr(socket, "socket", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)
    import subnetsage.mcp_server  # noqa: F811

    assert subnetsage.mcp_server.server.name == "subnetsage"


def test_error_envelope_has_is_error_and_structured_content():
    r = _err("upstream_error", "Taoswap 500", "concentration", retryable=True)
    assert r.is_error is True
    assert r.structured_content["error"]["code"] == "upstream_error"
    assert r.structured_content["error"]["tool"] == "concentration"
    assert r.structured_content["error"]["retryable"] is True
    assert r.structured_content["ok"] is False
    assert r.content and "upstream_error" in r.content[0].text


def test_ok_result_carries_structured_content():
    payload = {"ok": True, "netuid": 64}
    r = _ok(payload)
    assert r.is_error is False
    assert r.structured_content == payload


def _rpc(proc, msg_id, method, params=None):
    req = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        req["params"] = params
    proc.stdin.write((json.dumps(req) + "\n").encode())
    proc.stdin.flush()


def _read_response(proc, timeout=30.0):
    """Read one stdout line, with a deadline (select-based)."""
    import select

    r, _, _ = select.select([proc.stdout], [], [], timeout)
    if not r:
        raise TimeoutError("no response from MCP server within 30 s")
    line = proc.stdout.readline()
    if not line:
        raise EOFError("MCP server closed stdout")
    return json.loads(line.decode())


def test_stdout_is_pure_jsonrpc_and_tools_listed(tmp_path):
    """Spawn the server, list tools, make a validation-error call.

    Requests are sent one at a time and each response is read before
    the next request goes out — closing stdin while a call is still
    queued lets the server exit before answering it. The call uses
    netuid 999 (out of range) so no network is needed.
    """
    code = (
        "import asyncio\n"
        "from subnetsage.mcp_server import serve\n"
        "asyncio.run(serve())\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(ROOT),
    )
    try:
        _rpc(proc, 1, "initialize", {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        })
        init = _read_response(proc)
        assert init["id"] == 1 and "result" in init
        proc.stdin.write(b'{"jsonrpc": "2.0", "method": "notifications/initialized"}\n')
        proc.stdin.flush()
        _rpc(proc, 2, "tools/list")
        listed = _read_response(proc)
        tools = listed["result"]["tools"]
        assert {t["name"] for t in tools} == {
            "ask_network",
            "subnet_health",
            "emission_drift",
            "concentration",
            "weight_copy_check",
        }
        _rpc(proc, 3, "tools/call", {
            "name": "concentration",
            "arguments": {"netuid": 999},
        })
        call = _read_response(proc)
        assert call["id"] == 3
        assert call["result"]["isError"] is True
        # Framework-level validation errors carry the message as text;
        # structuredContent is only emitted for runtime errors via _err.
        assert "999" in json.dumps(call["result"]["content"])
    finally:
        try:
            proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    # Stdout purity: every line the server wrote must be valid JSON.
    # (All responses above were parsed with json.loads already.)
    assert proc.returncode in (0, None)
