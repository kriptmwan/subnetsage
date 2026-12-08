# Gate 1 — design review (8 Dec 2026)

Design reviewed **before** any code was written, through the Multi-LLM
Engineering Hub lanes (coding lane: Kimi → DeepSeek → Minimax → Mistral;
Gemma as an extra reviewer).

## Reviewers

| Reviewer | Result |
| --- | --- |
| DeepSeek V4.1 Flash (AMD) | Returned a full review (see below). |
| Gemma 4 31B IT (AMD) | Returned a full review (see below). |
| Kimi K3.1 Pro (NIM) | FAILED — spent its budget on reasoning, returned `content: null`. Not counted. |
| Minimax M3.1 Flash (NIM) | FAILED — same empty-content failure as Kimi. Not counted. |

The two NIM reasoning models both failed the same way on this prompt
(reasoning-only output, no message content). The AMD models worked. The
review below is DeepSeek + Gemma; nothing from the failed calls was used.

## What the reviewers flagged (and what changed)

1. **Pin the exact SDK version; wrap the SDK behind an adapter.**
   DeepSeek warned `bittensor` moves fast and the API surface changed
   across v7→v10. Adopted: `bittensor==11.3.8` pinned, and all SDK access
   goes through `ChainAdapter` (`data/chain.py`) returning plain dicts —
   analysis code never imports `bittensor`. (The review also proved
   prescient: `all_subnets()` / `metagraph()` do not exist in 11.3.8; see
   `verification.md`.)
2. **Every citation must carry a block height.** DeepSeek: caching without
   a block number makes "cited chain evidence" a lie. Adopted: the
   `Evidence` dataclass (`evidence.py`) carries `source`, `endpoint`,
   `block`, `fetched_at`, `payload_hash`; chain evidence carries the block,
   REST evidence leaves it `None` rather than inventing one.
3. **Template narrator is the contract; LLM output must be post-validated.**
   Both reviewers: the LLM can misattribute numbers. Adopted: the template
   narrator is the default; LLM text is checked by
   `validate_numbers_against_results` (every printed number must appear in
   the analysis results within 0.5%) and falls back to the template on any
   mismatch.
4. **Canonical data layer / pre-compute metrics.** Gemma: do not let the LLM
   touch raw API JSON; compute HHI/Gini/cosine in Python and hand the LLM
   results. Adopted: `NetworkState` in spirit — the planner routes to a
   deterministic analysis, the analysis returns numbers, the narrator only
   receives the numbers. (A single merged `NetworkState` object is deferred
   to Checkpoint #2, when the SDK and Taoswap data are combined.)
5. **Pydantic at the edge.** Gemma: validate API responses so a renamed
   field fails at the edge, not deep in analysis. Adopted: `data/models.py`
   (Pydantic v2, extra fields ignored).
6. **MCP stdio: stdout is the protocol channel.** Both reviewers: any
   `print()` to stdout corrupts the stream; log to stderr only. Adopted as
   a rule for the Checkpoint #2 MCP server; the CLI already logs warnings
   to stderr via a separate console.
7. **Drop `watch --alerts` from v1.** DeepSeek: polling multiplies
   rate-limit and staleness risk. Adopted: v1 ships `ask` + `snapshot`;
   alerts are a Checkpoint #2 item with an evidence bundle.
8. **`ask_network` should be a router, not a separate LLM path.** DeepSeek.
   Adopted: `planner.route()` is a keyword router over the deterministic
   analyses.
9. **Backtest baseline must be defined precisely.** DeepSeek. Deferred:
   the momentum analysis (and its baseline) is a Checkpoint #2 item, not
   in Phase 1.
10. **Isolate the SDK import; keep CLI startup fast.** Gemma. Adopted:
    `bittensor` is imported lazily inside `ChainAdapter._connect()`.

## Verdict

**APPROVE WITH CHANGES** — all 10 items above were adopted or scheduled
before/with code. No unresolved design objections.
