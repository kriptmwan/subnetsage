"""Typed models for the free data sources (Pydantic v2).

Every API response is validated at the edge: if a provider renames a field,
we get a validation error here instead of a KeyError deep in the analysis.
Unknown fields are ignored so providers can add fields without breaking us.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, BeforeValidator, ConfigDict
from typing import Annotated

_NUM_RE = re.compile(r"[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?")


def _to_float(v):
    """Coerce the shapes providers actually send to float.

    - None stays None.
    - Bittensor Balance objects have no __float__; use .tao.
    - Strings may carry a currency symbol (Taoswap sends plain numbers,
      the SDK stringifies balances as 'tau1.500000000' or with the
      Arabic-letter TAO mark) — extract the leading numeric part.
    """
    if v is None:
        return None
    if hasattr(v, "tao"):
        try:
            return float(v.tao)
        except Exception:
            pass
    if isinstance(v, str):
        m = _NUM_RE.search(v)
        if m is None:
            raise ValueError(f"could not convert string to float: {v!r}")
        return float(m.group(0))
    return float(v)


F = Annotated[float | None, BeforeValidator(_to_float)]


class SubnetSummary(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: int
    name: str | None = None
    symbol: str | None = None
    emission_percent: F = None
    emission_evolution_d_1: F = None
    emission_evolution_d_30: F = None
    alpha_stake: F = None
    alpha_in_pool: F = None
    hhi_normalized: F = None
    nakamoto_coefficient: int | None = None
    top10_share: F = None
    inflow: F = None
    outflow: F = None
    registration_cost: F = None
    price: F = None
    price_evolution_d_7: F = None
    price_evolution_d_30: F = None
    tempo: int | None = None
    mechanism_count: int | None = None
    active_miners: int | None = None
    # "neurons" is a count in the list endpoint but a full neuron list in
    # the per-subnet detail endpoint; accept both shapes.
    neurons: int | list | None = None
    holders_count: int | None = None
    volume_24h: F = None
    total_supply: F = None


class Candle(BaseModel):
    model_config = ConfigDict(extra="ignore")

    time: int
    open: float
    high: float
    low: float
    close: float
    volume: F = None


class Validator(BaseModel):
    model_config = ConfigDict(extra="ignore")

    validator_hotkey: str
    validator_coldkey: str | None = None
    total_stake: F = None
    total_stake_alpha: F = None
    take: F = None
    dominance: F = None
    apr_30d: F = None
    count_delegators: int | None = None


class RegCostPoint(BaseModel):
    model_config = ConfigDict(extra="ignore")

    date: str
    subnet_reg_cost: float


class ChainNeuron(BaseModel):
    """One neuron from the Bittensor SDK metagraph (chain data)."""

    model_config = ConfigDict(extra="ignore")

    uid: int
    hotkey: str
    coldkey: str | None = None
    tao_stake: F = None
    alpha_stake: F = None
    total_stake: F = None
    trust: F = None
    consensus: F = None
    incentive: F = None
    dividends: F = None
    rank: F = None
    emission: F = None
    validator_permit: bool | None = None
    block_at_registration: int | None = None
    active: bool | None = None
