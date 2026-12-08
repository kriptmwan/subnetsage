# Gate 1 — design review, Phase 2 (8 Dec 2026)

Design reviewed **before** implementation, through the Multi-LLM
Engineering Hub lanes (coding lane: Kimi → DeepSeek → Minimax → Mistral;
Gemma as an extra reviewer). Same process as Phase 1
(`docs/gate1-review.md`).

## Reviewers

| Reviewer | Result |
| --- | --- |
| DeepSeek V4.1 Flash (AMD) | Returned a full review (~12 KB, hit the 3000-token cap mid-sentence in §5; the verdict line was cut off, but the review is framed as required changes with no rejection — recorded as **APPROVE WITH CHANGES**). Took ~235 s. |
| Gemma 4 31B IT (AMD) | Returned a full review. Verdict: **APPROVE WITH CHANGES** (5 required changes). Took ~162 s. |
| Kimi K3.1 Pro (NIM) | FAILED — same failure as Phase 1: spent its budget on reasoning, returned `content: null` (0 bytes). Not counted. Second consecutive Kimi failure on this prompt shape. |

The Kimi reasoning fragment (visible in the provider envelope) agreed with
the other reviewers on using the official MCP SDK and running blocking SDK
calls in a worker thread — nothing from it was used as a review finding.

## Live probe that changed the design (before review)

While the reviews were running, the weights API was resolved live
(SN64, block 9675184): `sub.neurons.all(64, lite=False)` returns 256
neurons; each `raw` record carries `weights` as `[uid, u16]` pairs.
**Critical finding: on SN64 all 14 validators with weights target the
same 15 miners, pairwise cosine similarity is ~1.0 for all 91 pairs
(mean 0.9999), and 7 of 14 validators share a BIT-IDENTICAL weight
vector.** Raw cosine similarity is therefore NOT a copy signal on this
subnet — it would flag everything. The weight-copy design below was
changed to report the distribution plus exact-duplicate groups, with the
caveat that identical vectors are consistent with copying AND with
independent validators running the same deterministic scoring code.
DeepSeek independently flagged the same sparse-vector inflation risk.

## Adopted changes (merged DeepSeek + Gemma + probe)

### MCP server
1. **Stdout discipline is enforced, not promised.** All logging goes to
   stderr (`logging.basicConfig(stream=sys.stderr)`), `warnings` routed to
   stderr, no `print()` anywhere in MCP mode. Added a stdout-purity test:
   spawn `sage mcp` as a subprocess, send `initialize` + `tools/list`,
   assert the byte stream parses as JSON-RPC.
2. **Import-time network test.** Importing the MCP module with network
   entry points monkeypatched to raise must succeed; `sage mcp --help`
   must not touch the network.
3. **Explicit error schema.** Every tool failure returns
   `{isError: true, content: [{type: "text", text: "<json>"}],
   structuredContent: {error: {code, message, tool, retryable}}}`.
   Validation errors (bad input), upstream errors (Taoswap 5xx, SDK
   timeout) and *unavailable* are distinguished — unavailable is a
   **successful** result with a status field, not an error.
4. **Per-tool timeouts.** Every network call runs in
   `anyio.to_thread` under `anyio.fail_after(60)`; a timeout returns a
   structured timeout error. No reliance on MCP cancellation over stdio.
5. **Router is a pure deterministic function.** `planner.route()` is the
   only router; `ask_network` returns the chosen route in its response.
   Fuzzy/embedding-based routing is explicitly forbidden.
6. **Tool inputs validated with Pydantic, `extra="forbid"`, bounded
   ranges** (netuid 0–255, top_n 1–50).
7. **Official MCP Python SDK** (`mcp==2.3.0`, `MCPServer` +
   `run_stdio_async`). No hand-rolled JSON-RPC.

### Weight-copy check
8. **Cosine over the union of nonzero indices per pair** (not the full
   miner dimension — shared zeros inflate similarity). Zero vectors are
   excluded and counted. Thresholds 0.9 / 0.75 are labeled heuristics;
   the machine field is a `likely_copy` *label* with
   `confidence: "heuristic"`.
9. **Verdict logic from the live probe.** The result reports the full
   similarity distribution (mean/median) and exact-duplicate vector
   groups. If median pairwise cosine > 0.95 the verdict is
   `no_discriminating_signal` (all validators agree — similarity is
   uninformative on this subnet). Exact-duplicate groups are reported as
   `identical_vectors` with the caveat that they are consistent with
   copying AND with shared deterministic scoring code; the tool cannot
   distinguish. `vtrust` is reported as context only, never as copy
   evidence.
10. **"Unavailable" is diagnostic.** It lists the resolution paths tried
    (`neurons.all(lite=False)`, `weights` namespace), the reason, and
    netuid/block.
11. **Size/time guard on `neurons.all(lite=False)`**: thread with 60 s
    timeout; >512 neurons returns "unavailable (too large)".

### Dashboard
12. `html.escape` for text **and** attributes; no data in `href`/`src`/
    `style`/event handlers; **no `<script>` at all**. A test greps the
    output for `http://`, `https://`, `//` in `src`/`href` and fails.
13. Row caps (top 20 subnets, top 10 validators) with a "truncated"
    note; "data as of" line plus generator version and snapshot hashes;
    partial snapshots render per-section "missing" notes instead of
    failing; deterministic sort so regeneration is diff-stable.

### Momentum + backtest
14. **Price series defined precisely**: Taoswap daily candles, `close`,
    UTC day boundary, missing days excluded; subnets with <30 days of
    candles are excluded and the surviving-set size is reported.
15. **Rebalance**: every 30 days from the first candle date (fixed
    epoch); the final incomplete window is dropped; N windows reported.
    A test asserts the ranking at rebalance date `t` is unchanged when
    the dataset is shifted forward (look-ahead guard).
16. **Survivorship caveat covers the benchmark too**: the
    equal-weight-all-subnets benchmark is itself survivorship-biased, so
    only the *relative* comparison is defensible. Newly-registered
    subnets mid-sample are noted. The baseline is an **upper bound** on a
    frictionless strategy (no fees/slippage), never a tradeable one.
17. **No-overclaiming is mechanical**: the output schema carries
    `"interpretation": "historical_baseline_not_forecast"`, and a test
    forbids forward-looking language ("expected", "will return",
    "projected") in narrator templates. Sample size (subnets × windows)
    is reported. A survivorship disclaimer is visible on the dashboard
    and backtest output.

### Evidence bundle
18. **`ask` and `evidence` share one code path**: both call
    `plan(question)` → `execute(plan)`; `evidence` only serializes. A
    test asserts identical plan/result for the same question (modulo
    timestamps).
19. **Canonicalization defined**: sorted keys, UTF-8, no whitespace;
    the bundle includes the raw upstream payload hash (Evidence) and the
    normalized result, plus `bundle_sha256` over the canonical bundle
    minus that field. Includes `fetched_at` per citation, chain block,
    tool/SDK versions, sage version + git commit.
20. **File writing safety**: atomic write (temp file + `os.replace`),
    refuse to overwrite without `--force`, default output path is a
    timestamped filename.

## Verdict

**APPROVE WITH CHANGES** — all 20 items above are adopted before/with
code. No unresolved design objections.
