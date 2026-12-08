"""Evidence: the citation every answer carries.

The product's core claim is that every number in an answer is traceable to
a source. An Evidence record pins *where* a number came from, *when* it was
fetched, and *what* the payload was (hash), so anyone can re-fetch and check.
Chain data also carries the block height; REST sources that do not report a
block leave it as None rather than inventing one.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class Evidence:
    """One citable source for a set of numbers."""

    source: str  # e.g. "taoswap", "bittensor-sdk", "metagraphed"
    endpoint: str  # e.g. "/v2/subnets/64/" or "subnets.metagraph(64)"
    fetched_at: str  # ISO 8601 UTC
    payload_hash: str  # sha256 of the raw payload, first 16 hex chars
    block: int | None = None  # chain block height when the source reports one

    def citation(self) -> str:
        block = f" @ block {self.block}" if self.block is not None else ""
        return f"{self.source} {self.endpoint}{block} (fetched {self.fetched_at}, sha {self.payload_hash})"


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def payload_hash(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:16]
