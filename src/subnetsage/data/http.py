"""Shared HTTP client construction.

This VM reaches the internet through an egress proxy (HTTPS_PROXY in the
environment). Two facts force this helper:
- Direct HTTPS fails (the proxy intercepts port 443), so a proxy is required.
- httpx's environment-proxy parsing crashes on this machine's NO_PROXY
  value (it contains IPv6 literals like ``[::1]`` that httpx tries to parse
  as URL patterns). Passing the proxy explicitly with ``trust_env=False``
  avoids that crash.

The proxy URL is read from the environment at runtime, never hardcoded and
never logged.
"""

from __future__ import annotations

import os

import httpx


def make_client(base_url: str, timeout: float = 30.0) -> httpx.Client:
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    # trust_env=False also drops SSL_CERT_FILE, so pass the egress CA
    # bundle explicitly (it is what curl/requests use on this VM).
    verify = os.environ.get("SSL_CERT_FILE", True)
    return httpx.Client(
        base_url=base_url,
        timeout=timeout,
        proxy=proxy,
        trust_env=False,
        verify=verify,
    )
