# Subnets integrated

SubnetSage is designed as a dual-fit project: Track 2 (dev tool) and
Track 3 (build with subnets). This page records exactly which subnets
are integrated, how, and what is verified — so the track decision at
submission time is evidence-based, not aspirational.

## SN19 Nineteen (Rayon Labs) — LLM narration — UNVERIFIED

- **Role:** the LLM brain for `sage ask --llm` (and the MCP server's
  narration when a key is configured). The template narrator is the
  contract; the LLM never computes numbers and its output is
  post-validated against the computed results, falling back to the
  template on any mismatch.
- **Status (8 Dec 2026): adapter implemented, UNVERIFIED.** nineteen.ai
  has no email signup: the account is a 16-digit "fingerprint"
  generated after a reCAPTCHA on `nineteen.ai/start`. On 8 Dec 2026
  the "Generate a fingerprint" button silently did nothing with a
  valid reCAPTCHA token — confirmed by the user's own ~15 clicks
  across three browser environments (device, cloud 1, cloud 2). The
  reCAPTCHA itself cleared successfully many times, including once
  with a full image-grid challenge. No account exists, no fingerprint
  was issued, no API key was created, and the email was never entered
  anywhere. **Do not retry the signup** unless the site fixes it or
  the user says so.
- **What this means for the track:** if SN19 stays unverified, the
  project defaults to **Track 2** (dev tool) — the CLI, MCP server,
  weight-copy analysis, dashboard, and evidence bundles are all
  Track 2 value on their own. If SN19 later verifies, the project can
  credibly claim Track 3 as well (a working integration with a live
  subnet's inference service).

## SN64 Chutes — optional BYO-key provider — UNVERIFIED

- **Role:** optional alternative LLM brain (`CHUTES_API_KEY`), never
  required, never spent by the tool on its own.
- **Status:** adapter implemented; not exercised live (no key, no spend
  by design).

## SN4 Targon — optional BYO-key provider — UNVERIFIED

- **Role:** optional alternative LLM brain (`TARGON_API_KEY`), never
  required, never spent by the tool on its own.
- **Status:** adapter implemented; not exercised live (no key, no spend
  by design).

## Chain data (not a subnet integration)

- **Bittensor chain via SDK 11.3.8** (read-only): block height,
  metagraph neurons, weights matrix (SN64 verified live at block
  9675184, 8 Dec 2026 — see `docs/verification.md`).
- **Taoswap REST API** (read-only): subnet list, detail, candles.
- **metagraphed API** (read-only): subnet services/endpoints.

## Track decision (to be made at submission, 9–11 Jan 2027)

- SN19 live → Track 3 (with the SN19 integration as the Track 3
  evidence) or dual-fit Track 2 + 3.
- SN19 still blocked → **Track 2**.
