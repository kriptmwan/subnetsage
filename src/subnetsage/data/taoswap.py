"""Taoswap REST client (free, no key).

Verified live 8 Dec 2026 from the build VM:
- GET /v2/subnets/                    -> 136 subnets, ~2.6 s, HTTP 200
- GET /v2/subnets/{netuid}/           -> full subnet detail, HTTP 200
- GET /subnet-price-history/?netuid=N&resolution=D&limit=30
                                        -> daily OHLCV candles, HTTP 200
                                          (resolution must be one of
                                           1, 5, 15, 30, 60, 240, D, W)
- GET /v2/validators/                -> 141 validators with total_stake
- GET /v2/subnets/network-reg-cost/   -> 180 daily registration-cost points

Documented limits (llms.txt): candles 2000/min, explore 300/min.
The client throttles to one request per 0.25 s and retries 429/5xx with
exponential backoff, so a CLI never hammers the free endpoint.
"""

from __future__ import annotations

import json
import time

import httpx

from ..evidence import Evidence, now_iso, payload_hash
from .http import make_client
from .models import Candle, RegCostPoint, SubnetSummary, Validator

BASE_URL = "https://api.taoswap.org"
_MIN_INTERVAL_S = 0.25
_MAX_RETRIES = 3


class TaoswapError(RuntimeError):
    pass


class TaoswapClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = 30.0):
        self._client = make_client(base_url, timeout)
        self._last_call = 0.0

    def _get(self, path: str, params: dict | None = None) -> tuple[dict, Evidence]:
        for attempt in range(_MAX_RETRIES + 1):
            wait = _MIN_INTERVAL_S - (time.monotonic() - self._last_call)
            if wait > 0:
                time.sleep(wait)
            try:
                resp = self._client.get(path, params=params)
            except httpx.HTTPError as e:
                raise TaoswapError(f"GET {path} failed: {e}") from e
            self._last_call = time.monotonic()
            if resp.status_code in (429, 500, 502, 503) and attempt < _MAX_RETRIES:
                time.sleep(2**attempt)
                continue
            if resp.status_code != 200:
                raise TaoswapError(
                    f"GET {path} -> HTTP {resp.status_code}: {resp.text[:200]}"
                )
            raw = resp.content
            ev = Evidence(
                source="taoswap",
                endpoint=path,
                fetched_at=now_iso(),
                payload_hash=payload_hash(raw),
                block=None,  # Taoswap does not report a block height
            )
            return resp.json(), ev
        raise TaoswapError(f"GET {path} failed after {_MAX_RETRIES} retries")

    def list_subnets(self) -> tuple[list[SubnetSummary], Evidence]:
        data, ev = self._get("/v2/subnets/")
        results = data["results"] if isinstance(data, dict) else data
        return [SubnetSummary.model_validate(s) for s in results], ev

    def subnet(self, netuid: int) -> tuple[SubnetSummary, Evidence]:
        data, ev = self._get(f"/v2/subnets/{netuid}/")
        return SubnetSummary.model_validate(data), ev

    def candles(
        self, netuid: int, resolution: str = "D", limit: int = 30
    ) -> tuple[list[Candle], Evidence]:
        data, ev = self._get(
            "/subnet-price-history/",
            params={"netuid": netuid, "resolution": resolution, "limit": limit},
        )
        return [Candle.model_validate(c) for c in data["results"]], ev

    def validators(self) -> tuple[list[Validator], Evidence]:
        data, ev = self._get("/v2/validators/")
        return [Validator.model_validate(v) for v in data["results"]], ev

    def reg_cost(self) -> tuple[list[RegCostPoint], Evidence]:
        data, ev = self._get("/v2/subnets/network-reg-cost/")
        return [RegCostPoint.model_validate(p) for p in data["results"]], ev

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "TaoswapClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()
