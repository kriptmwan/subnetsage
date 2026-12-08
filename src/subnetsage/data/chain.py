"""Chain adapter: read-only access to the Bittensor chain via the SDK.

Verified live 8 Dec 2026 from the build VM with bittensor==11.3.8:
- sub.subnets.all()        -> 136 subnets in ~6 s
- sub.subnets.metagraph(64) -> Metagraph, 256 neurons in ~5 s
- sub.block                -> int property (NOT a method)

Two things the research notes got wrong, corrected here:
1. ``all_subnets()`` / ``metagraph(netuid)`` do not exist in v11.3.8. The
   API is namespaced: ``sub.subnets.all()``, ``sub.subnets.metagraph(n)``,
   ``sub.neurons.all(n, lite=True)``.
2. The SDK's default endpoint list fails from this VM (RpcConnectionError
   on wss://lite.sub.latent.to). Passing explicit fallback endpoints
   fixes it. The adapter therefore always connects with explicit endpoints.

The SDK is imported lazily, inside the adapter, so `sage --help` and the
Taoswap-only paths never pay the import cost and never fail when the SDK
is absent. Analysis code never imports ``bittensor`` directly — it only
sees the plain dicts this adapter returns. No wallet is ever created, no
call is ever signed, no transaction is ever submitted.
"""

from __future__ import annotations

import concurrent.futures
import time

from ..evidence import Evidence, now_iso, payload_hash
from .models import ChainNeuron

DEFAULT_ENDPOINTS = [
    "wss://entrypoint-finney.opentensor.ai:443",
    "wss://lite.chain.opentensor.ai:443",
]

_NEURON_FIELDS = [
    "uid",
    "hotkey",
    "coldkey",
    "tao_stake",
    "alpha_stake",
    "total_stake",
    "trust",
    "consensus",
    "incentive",
    "dividends",
    "rank",
    "emission",
    "validator_permit",
    "block_at_registration",
    "active",
]


class ChainUnavailable(RuntimeError):
    pass


class ChainAdapter:
    """Read-only chain reads, behind a plain-dict interface."""

    def __init__(self, endpoints: list[str] | None = None):
        self._endpoints = endpoints or DEFAULT_ENDPOINTS
        self._sub = None

    def _connect(self):
        if self._sub is not None:
            return self._sub
        try:
            import bittensor as bt
        except ImportError as e:
            raise ChainUnavailable(
                "bittensor SDK not installed (pip install bittensor==11.3.8)"
            ) from e
        try:
            self._sub = bt.Subtensor(
                network="finney", fallback_endpoints=self._endpoints
            )
        except Exception as e:
            raise ChainUnavailable(f"could not connect to finney: {e}") from e
        return self._sub

    def block(self) -> tuple[int, Evidence]:
        sub = self._connect()
        try:
            block = int(sub.block)
        except Exception as e:
            raise ChainUnavailable(f"could not read block height: {e}") from e
        return block, Evidence(
            source="bittensor-sdk",
            endpoint="block",
            fetched_at=now_iso(),
            payload_hash=payload_hash(str(block).encode()),
            block=block,
        )

    def subnets_all(self) -> tuple[list[dict], Evidence]:
        sub = self._connect()
        t0 = time.time()
        try:
            infos = sub.subnets.all()
        except Exception as e:
            raise ChainUnavailable(f"subnets.all() failed: {e}") from e
        block, _ = self.block()
        out = [
            {"netuid": s.netuid, "name": getattr(s, "name", None)}
            for s in infos
        ]
        return out, Evidence(
            source="bittensor-sdk",
            endpoint="subnets.all()",
            fetched_at=now_iso(),
            payload_hash=payload_hash(str(len(out)).encode()),
            block=block,
        )

    def neurons_with_weights(
        self, netuid: int, timeout_s: float = 60.0
    ) -> tuple[dict, Evidence]:
        """Neurons with their weight vectors (``neurons.all(lite=False)``).

        Verified live 8 Dec 2026: each neuron's ``raw`` record carries
        ``weights`` as ``[[miner_uid, u16 value], ...]`` and ``bonds``.
        The call runs in a thread with a timeout — the sync SDK call has
        no timeout of its own, and a slow node must not hang the caller
        (notably the MCP server). Subnets with >512 neurons are refused
        as too large for a pairwise comparison.
        """
        sub = self._connect()

        def _fetch():
            return sub.neurons.all(netuid, lite=False)

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
                neurons = ex.submit(_fetch).result(timeout=timeout_s)
        except concurrent.futures.TimeoutError as e:
            raise ChainUnavailable(
                f"neurons.all({netuid}, lite=False) timed out after "
                f"{timeout_s}s"
            ) from e
        except Exception as e:
            raise ChainUnavailable(
                f"neurons.all({netuid}, lite=False) failed: {e}"
            ) from e
        if len(neurons) > 512:
            raise ChainUnavailable(
                f"subnet {netuid} has {len(neurons)} neurons — too large "
                "for a pairwise weight comparison (cap 512)"
            )
        block = int(sub.block)
        out = []
        for n in neurons:
            raw = n.raw or {}
            out.append(
                {
                    "uid": int(n.uid),
                    "hotkey": str(n.hotkey),
                    "validator_permit": bool(n.validator_permit),
                    "weights": [
                        [int(u), int(v)] for u, v in (raw.get("weights") or [])
                    ],
                    "validator_trust": raw.get("validator_trust"),
                    "trust": raw.get("trust"),
                }
            )
        payload = {
            "netuid": netuid,
            "block": block,
            "fetched_at": now_iso(),
            "num_uids": len(out),
            "neurons": out,
        }
        return payload, Evidence(
            source="bittensor-sdk",
            endpoint=f"neurons.all({netuid}, lite=False)",
            fetched_at=payload["fetched_at"],
            payload_hash=payload_hash(
                str(len(out)).encode() + str(block).encode()
            ),
            block=block,
        )

    def metagraph(self, netuid: int) -> tuple[dict, Evidence]:
        """Full metagraph for one subnet as plain data (chain-verified)."""
        sub = self._connect()
        try:
            mg = sub.subnets.metagraph(netuid)
        except Exception as e:
            raise ChainUnavailable(f"subnets.metagraph({netuid}) failed: {e}") from e
        if mg is None:
            raise ChainUnavailable(f"subnet {netuid} does not exist on chain")
        block = int(mg.block)
        neurons = []
        for n in mg.neurons:
            raw = {k: getattr(n, k, None) for k in _NEURON_FIELDS}
            neurons.append(ChainNeuron.model_validate(raw).model_dump())
        payload = {
            "netuid": netuid,
            "block": block,
            "fetched_at": now_iso(),
            "num_uids": len(neurons),
            "neurons": neurons,
        }
        return payload, Evidence(
            source="bittensor-sdk",
            endpoint=f"subnets.metagraph({netuid})",
            fetched_at=payload["fetched_at"],
            payload_hash=payload_hash(
                str(len(neurons)).encode() + str(block).encode()
            ),
            block=block,
        )
