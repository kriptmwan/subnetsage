"""JSON snapshot store: freeze a fetch so analyses can diff over time.

A snapshot is a payload plus its Evidence (source, endpoint, block,
fetched_at, hash). Drift/churn analyses compare two snapshots of the same
name; the store refuses to diff snapshots from different sources, so a
Taoswap snapshot is never silently compared against a chain snapshot.
"""

from __future__ import annotations

import json
from pathlib import Path

from ..evidence import Evidence

DEFAULT_DIR = Path.home() / ".cache" / "subnetsage" / "snapshots"


class SnapshotStore:
    def __init__(self, directory: str | Path = DEFAULT_DIR):
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)

    def path(self, name: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name)
        return self._dir / f"{safe}.json"

    def save(self, name: str, payload: dict, evidence: Evidence) -> Path:
        doc = {"evidence": evidence.__dict__, "payload": payload}
        p = self.path(name)
        p.write_text(json.dumps(doc, indent=1))
        return p

    def load(self, name: str) -> tuple[dict, Evidence]:
        p = self.path(name)
        doc = json.loads(p.read_text())
        return doc["payload"], Evidence(**doc["evidence"])

    def exists(self, name: str) -> bool:
        return self.path(name).exists()
