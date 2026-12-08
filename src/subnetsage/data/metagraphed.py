"""metagraphed client (free, no key) — operational subnet registry.

Verified live 8 Dec 2026 from the build VM:
- GET /api/v1/subnets/64      -> HTTP 200, candidate API surfaces
- GET /api/v1/agent-catalog   -> HTTP 200, 126 subnets, 2,160 services

Used in Phase 1 only as a secondary source (which callable services a
subnet exposes). The primary data sources are Taoswap + the chain adapter.
"""

from __future__ import annotations

import httpx

from ..evidence import Evidence, now_iso, payload_hash
from .http import make_client

BASE_URL = "https://api.metagraph.sh"


class MetagraphedError(RuntimeError):
    pass


class MetagraphedClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = 30.0):
        self._client = make_client(base_url, timeout)

    def subnet(self, netuid: int) -> tuple[dict, Evidence]:
        path = f"/api/v1/subnets/{netuid}"
        try:
            resp = self._client.get(path)
        except httpx.HTTPError as e:
            raise MetagraphedError(f"GET {path} failed: {e}") from e
        if resp.status_code != 200:
            raise MetagraphedError(
                f"GET {path} -> HTTP {resp.status_code}: {resp.text[:200]}"
            )
        return resp.json(), Evidence(
            source="metagraphed",
            endpoint=path,
            fetched_at=now_iso(),
            payload_hash=payload_hash(resp.content),
            block=None,
        )

    def agent_catalog(self) -> tuple[dict, Evidence]:
        path = "/api/v1/agent-catalog"
        try:
            resp = self._client.get(path)
        except httpx.HTTPError as e:
            raise MetagraphedError(f"GET {path} failed: {e}") from e
        if resp.status_code != 200:
            raise MetagraphedError(
                f"GET {path} -> HTTP {resp.status_code}: {resp.text[:200]}"
            )
        return resp.json(), Evidence(
            source="metagraphed",
            endpoint=path,
            fetched_at=now_iso(),
            payload_hash=payload_hash(resp.content),
            block=None,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "MetagraphedClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
