# SubnetSage — an agentic analyst for the Bittensor network

Ask plain-language questions about the Bittensor network and get answers
with cited, verifiable chain evidence — not another health dashboard, an
analyst you interrogate.

```console
$ sage ask "which subnets lost the most emission share in the last 30 days?"
Emission lost — last 30 days

Subnets that lost the most emission share in the last 30 days:
  - SN59 (unnamed): -45.23% (emission share now 0.1881%)
  - SN90 (KubeTEE): -44.19% (emission share now 1.0405%)
  ...

Sources:
  - taoswap /v2/subnets/ (fetched 2026-12-08T04:38:40Z, sha 9458c6b12c99c595)
```

Built for the **2026 Bittensor Global Hackathon** (HackQuest) as a dual-fit
entry: **Track 2 — Dev Tools & Infrastructure** (CLI + MCP server + docs)
and **Track 3 — Build with Bittensor Subnets** (the agent's reasoning loop
calls subnet inference and cross-checks it against live chain data). The
track is chosen at submission.

## The one rule

**The LLM never computes.** Every number in an answer is computed by
deterministic code from a fetched source, and every answer carries its
citations (source, endpoint, block height when available, fetch time,
payload hash). The LLM only narrates numbers the code produced — and its
output is post-validated: any figure not present in the analysis results
discards the LLM text and falls back to the template narrator.

## Install

```console
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

Python 3.12+. No GPU, no Docker, no TAO, no paid APIs.

## Usage

```console
sage ask "which subnets lost the most emission share in the last 30 days?"
sage ask "which subnets gained the most emission share?"
sage ask "is subnet 64 concentrated?"
sage ask "how has subnet 64 price moved?"
sage ask "where is stake flowing?"
sage ask "what is the subnet registration cost trend?"
sage ask "who are the top validators by stake?"
sage ask "hello"            # lists what it can answer

sage snapshot --netuid 64   # save a JSON snapshot for later diffing
sage snapshot --all         # snapshot the whole subnet list
sage --help
```

`--llm` narrates via an LLM provider instead of the template (see below).
`--fixtures tests/fixtures` runs the same analyses offline on recorded
responses — that is how the test suite works, and how the demo runs without
a network.

## What it can answer (Phase 1)

| Question | Analysis | Source |
| --- | --- | --- |
| Emission losers/gainers | `emission_evolution_d_1/_d_30` ranking | Taoswap `/v2/subnets/` |
| Is subnet N concentrated? | HHI (normalized), Nakamoto, top-10 share | Taoswap `/v2/subnets/{n}/` |
| How has subnet N price moved? | 30 daily candles + 7/30d change | Taoswap `/subnet-price-history/` |
| Where is stake flowing? | Alpha-stake delta between two snapshots | `sage snapshot --all` × 2 |
| Registration cost trend? | 30-day reg-cost series | Taoswap `/v2/subnets/network-reg-cost/` |
| Top validators? | Stake ranking + HHI/Gini of validator stake | Taoswap `/v2/validators/` |

Stake flow and validator churn need two snapshots because Taoswap does not
publish flow in a single fetch — the tool says so honestly instead of
inventing numbers.

## Narration providers

The narrator is behind one OpenAI-compatible interface. The default is the
deterministic **template narrator** — the product is fully usable with no
key at all ($0).

| Provider | Model | Key | Status |
| --- | --- | --- | --- |
| SN19 Nineteen (Subnet 19) | Llama 3.1 8B | `NINETEEN_API_KEY` | **UNVERIFIED — no account created yet.** Advertised "Less Than $0.00 / M Tokens" (footnote: "currently"); email signup, no card, no phone per third-party review. Verify live before relying on it. |
| Chutes SN64 | DeepSeek V3.1 | `CHUTES_API_KEY` | Paid, BYO key, optional |
| Targon SN4 | Llama 3.1 8B | `TARGON_API_KEY` | Paid, BYO key, optional |

```console
NINETEEN_API_KEY=... sage ask "is subnet 64 concentrated?" --llm
```

## Architecture

```
src/subnetsage/
  cli.py            # `sage ask|snapshot|version` (Typer)
  evidence.py       # Evidence: source, endpoint, block, fetched_at, hash
  data/
    taoswap.py      # Taoswap REST client (free, no key)
    chain.py        # ChainAdapter: bittensor SDK behind plain dicts
    metagraphed.py  # metagraphed registry client
    snapshots.py    # JSON snapshot store + diffing
    models.py       # Pydantic models (validation at the edge)
  analysis/
    emission.py  stakeflow.py  concentration.py  churn.py
  agent/
    planner.py      # question -> deterministic plan (keyword router)
    narrator.py     # template narrator + LLM number post-validation
    providers.py    # OpenAI-compatible providers (SN19/Chutes/Targon)
tests/
  fixtures/         # recorded live responses; tests never hit the network
docs/
  verification.md   # live verification log (what was checked, when, how)
  gate1-review.md   # design review record
```

## Data sources (all free, verified live 8 Dec 2026)

- **Taoswap** `https://api.taoswap.org` — no key. 136 subnets, daily
  candles (`/subnet-price-history/?netuid=64&resolution=D`), 141 validators,
  180 registration-cost points. Limits: candles 2000/min, explore 300/min.
- **Bittensor SDK** `bittensor==11.3.8` — `sub.subnets.all()` (136 subnets),
  `sub.subnets.metagraph(64)` (256 neurons, block 9675025). Note: v11.3.8
  has **no** `all_subnets()` / `metagraph()` — the API is namespaced, and
  the SDK needs explicit `fallback_endpoints` from some networks.
- **metagraphed** `https://api.metagraph.sh` — no key. Subnet surfaces +
  agent catalog (126 subnets, 2,160 services).

## Costs

**$0 by design.** No paid APIs, no TAO purchases, no hosting. The only
money item anywhere is an optional BYO-key demo call to Chutes (~$0.01–
$0.05), explicitly not required.

## Roadmap

- **Checkpoint #2 (13–22 Dec):** MCP server (stdio, 5 tools), weight-copy
  check (needs the weights matrix — `neurons.all(lite=False)` or the
  `weights` namespace, still to verify), static HTML dashboard from
  snapshots, alert/evidence-bundle command.
- **Finalisation (3–11 Jan):** docs, demo video, pitch deck, track decision
  (Track 3 if SN19 is live and demonstrable, else Track 2).

## Licence

MIT.
