# Live verification log — Phase 1 (8 Dec 2026)

Everything below was checked live from the build VM (no GPU, no Docker).
Times in WIB (UTC+7). Nothing here is copied from a doc page without a
live check.

## Taoswap API (`https://api.taoswap.org`, free, no key)

| Check | Result |
| --- | --- |
| `GET /v2/subnets/` | HTTP 200, 136 subnets, ~2.6 s, 98 KB trimmed |
| `GET /v2/subnets/64/` | HTTP 200, 188 KB, ~2.9 s |
| `GET /subnet-price-history/?netuid=64&resolution=D&limit=30` | HTTP 200, 30 daily candles |
| `GET /v2/validators/` | HTTP 200, 141 validators with `total_stake` |
| `GET /v2/subnets/network-reg-cost/` | HTTP 200, 180 daily points |
| `GET /v2/subnets/64/candles?...` (first guess) | **HTTP 404** — wrong path; correct path is `/subnet-price-history/` with `resolution` in `1, 5, 15, 30, 60, 240, D, W` |
| Rate-limit headers | None returned on responses |
| Documented limits (`llms.txt`) | candles 2000/min, explore 300/min |

Two corrections to the research notes: the candles path is
`/subnet-price-history/`, not `/v2/subnets/{n}/candles`; and the list
endpoint carries **no** `inflow`/`outflow` (both null even in the detail
endpoint for SN64). Stake flow is therefore measured by diffing two
snapshots of `alpha_stake`, never from one fetch.

## Bittensor SDK (`bittensor==11.3.8`, pip)

| Check | Result |
| --- | --- |
| `bt.Subtensor(network="finney")` then `all_subnets()` | **AttributeError — method does not exist in 11.3.8** |
| `get_all_subnets_info()`, `get_subnets()`, `get_current_block()` | **Do not exist either** |
| `sub.subnets.all()` | 136 subnets in ~6 s |
| `sub.subnets.metagraph(64)` | Metagraph, 256 neurons, in ~5 s (block 9675025) |
| `sub.block` | int property (NOT a method — `sub.block()` raises TypeError) |
| Neuron fields | `uid, hotkey, coldkey, tao_stake, alpha_stake, total_stake, trust, consensus, incentive, dividends, rank, emission, validator_permit, block_at_registration, active` |
| `Metagraph.W` / `.weights` | **Absent in 11.3.8** — weight-copy analysis must use `neurons.all(netuid, lite=False)` or the `weights` namespace; to verify in Checkpoint #2 |
| Default endpoints | **Fail from this VM**: `RpcConnectionError` on `wss://lite.sub.latent.to:443`. Fixed by passing explicit `fallback_endpoints=["wss://entrypoint-finney.opentensor.ai:443", "wss://lite.chain.opentensor.ai:443"]` |
| Direct WSS handshake (websockets lib) | Works to both endpoints (`chain_getBlockHash` answered) |
| `Balance` objects | No `__float__`; use `.tao`. `str(Balance)` is `τ1.500000000` (or with the Arabic TAO mark) — the models coerce via regex |

## metagraphed (`https://api.metagraph.sh`, free, no key)

| Check | Result |
| --- | --- |
| `GET /api/v1/subnets/64` | HTTP 200, 277 KB, ~2.3 s |
| `GET /api/v1/agent-catalog` | HTTP 200, 174 KB, ~1.8 s |

## SN19 Nineteen (`https://nineteen.ai/app`)

| Check | Result |
| --- | --- |
| `nineteen.ai/app` (text fetch) | Landing page: "Bittensor Subnet 19", status Operational |
| `nineteen.ai/app/api` (text fetch) | Curl example: `POST https://api.nineteen.ai/v1/chat/completions`, `Authorization: Bearer <key>`, model example `unsloth/Llama-3.2-3B-Instruct` |
| `nineteen.ai/app/playground/...` | HTTP 500 on fetch — not re-tried |
| Signup requirements | **NOT verified live.** Third-party review (fshy, checked 18 Nov 2026): identity **email, no card, no phone**; Llama 3.1 8B at "Less Than $0.00 / M Tokens" (footnote: "currently"); key page at `nineteen.ai/app/api`; key prefix `rayon_…`; models include `unsloth/Meta-Llama-3.1-8B-Instruct` and `hugging-quants/Meta-Llama-3.1-70B-Instruct-AWQ-INT4`. Whether signup needs email alone or OAuth was **not verified**. |
| Account created? | **No.** Per the build brief, no account was created. The user must approve before any signup. |

## VM networking notes (for the next builder)

- Direct HTTPS fails (`SSL: wrong version number`) — the egress proxy
  intercepts port 443, so HTTPS **must** go through `HTTPS_PROXY`.
- `httpx`'s environment-proxy parsing crashes on this VM's `NO_PROXY`
  value (IPv6 literals like `[::1]`). Fix: pass the proxy explicitly with
  `trust_env=False` — see `data/http.py`.
- `trust_env=False` also drops `SSL_CERT_FILE`, so the egress CA bundle
  (`/run/hatch/egress-tls/ca-bundle.pem`) must be passed explicitly via
  `verify=`. See `data/http.py` and `agent/providers.py`.

## End-to-end CLI (live, 8 Dec 2026)

All six question types answered on live data with citations:

- "which subnets lost the most emission share in the last 30 days?" →
  SN59 −45.23%, SN90 −44.19%, SN107 −38.30%, SN15 −31.33%, SN28 −28.98%
- "is subnet 64 concentrated?" → HHI (norm) 0.018, Nakamoto 33, top-10
  32.7%, 11,900 holders — "spread out"
- "how has subnet 64 price moved?" → −14.47% over 30 days
- "where is stake flowing?" → snapshot-diff mechanism works (deltas +0.00
  between snapshots 36 s apart — honest no-change answer)
- "what is the subnet registration cost trend?" → 337.83 TAO on 2026-12-07,
  −3.5% over 30 days
- "who are the top validators by stake?" → top 1,347,146.92 TAO;
  validator-stake HHI 0.0819, Gini 0.8517

Tests: **25 passed** (`pytest tests/ -q`), all on recorded fixtures, no
network in tests.

## Phase 2 — Checkpoint #2 prototype (live, 8 Dec 2026)

### Weight-copy check — live probe (SN64)

| Check | Result |
| --- | --- |
| `ChainAdapter.neurons_with_weights(64)` | 256 neurons; 14 with weights, 7 validator-permit neurons with none; block 9675271 (ask) / 9675275 (MCP) |
| Recorded fixture | `tests/fixtures/chain_weights_64.json`, block **9675256**: 14 validators, 91 pairs, mean 0.9999, median 0.9998, max 1.0; identical group of 6: uids 6, 61, 158, 205, 234, 252 (earlier probe at block 9675184 saw 7 in the group — membership shifts over time) |
| Verdict | `identical_vectors` — raw cosine is NOT a copy signal on SN64 (median > 0.95); only the exact-duplicate group is informative, and it is a lead, not proof |
| `sage ask "are validators on subnet 64 copying weights?"` | Live: verdict identical_vectors, 14 validators, median 0.9998, 91 pairs; cited `bittensor-sdk neurons.all(64, lite=False) @ block 9675271` |

### MCP server (live, stdio)

- `sage mcp` served 5 tools over stdio; stdout stayed pure JSON-RPC
  (verified by a driver script: every response parsed as JSON).
- `concentration` SN64 live: verdict "spread out", HHI 0.0182, Nakamoto 33.
- `weight_copy_check` SN64 live: verdict identical_vectors, block 9675275,
  median 0.9998, identical group [6, 61, 158, 205, 234, 252].
- `emission_drift` d30 top 3 losers: SN59 −45.33%, SN90 −44.33%, SN107 −38.31%.
- `ask_network` "who are the top validators by stake?": route validators,
  7 lines, 1 citation.
- Invalid input (netuid 999) → `isError: true` with a validation message.
  Note: framework-level validation errors carry the message as text only
  (no structuredContent); runtime errors via `_err` carry both isError and
  the structured error envelope.
- Stderr during the live session: only httpx `DeprecationWarning`
  (`verify=<str>`, pre-existing Phase 1 warning) — nothing on stdout.

### Momentum, backtest, evidence bundle, dashboard (live)

- `sage ask "which subnets have the strongest momentum?"` → 120 ranked,
  16 excluded: SN99 Axonry +133.36%, SN50 Synth +87.24%, SN74 Gittensor
  +54.19%, SN11 TrajectoryRL +39.02%, SN33 +31.82% (30-day).
- `sage backtest --top 5 --days 120 --top-n 2` → 2 windows (rebalances
  2026-09-10, 2026-10-10): strategy total **+16.0%** vs benchmark **+6.82%**;
  interpretation `historical_baseline_not_forecast`. (With `--top-n 5` the
  strategy picks the whole 5-subnet universe and equals the benchmark
  exactly — degenerate by construction, not a result.)
- `sage evidence "are validators on subnet 64 copying weights?"` → bundle
  written, sha256 re-verified True, plan weight_copy, 1 citation.
- `sage snapshot --all` (136 subnets), `--validators` (141),
  `--netuid 64`, then `sage dashboard` → 4,319-byte static HTML, 0
  occurrences of `<script` / `https://`, survivorship disclaimer present.

### SN19 update (8 Dec 2026)

Signup is **BLOCKED — site-side fault, do not retry**: the "Generate a
fingerprint" button on `nineteen.ai/start` silently does nothing with a
valid reCAPTCHA token, confirmed by the user's own ~15 clicks across
three browsers. No account, no key. See `docs/subnets-integrated.md`.
Template narration is the default; track defaults to Track 2 unless
SN19 later verifies.

Tests: **53 passed** (`pytest tests/ -q`), all on recorded fixtures, no
network in tests (MCP stdout-purity test spawns the server and uses an
out-of-range input so no network is needed).
