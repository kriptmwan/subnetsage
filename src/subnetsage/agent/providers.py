"""LLM providers behind one OpenAI-compatible interface.

Primary: SN19 Nineteen (Bittensor Subnet 19, Rayon Labs) at
https://api.nineteen.ai/v1 — Llama 3.1 8B advertised at "Less Than $0.00 /
M Tokens" (footnote: "currently"). Key from nineteen.ai/app (email signup,
no card, no phone — per third-party review, 18 Nov 2026).

SIGNUP STATUS (8 Dec 2026): BLOCKED — site-side fault, do not retry.
nineteen.ai has NO email signup: the account is a 16-digit
"fingerprint" generated after a reCAPTCHA on nineteen.ai/start. On
8 Dec 2026 the "Generate a fingerprint" button silently did nothing
with a valid reCAPTCHA token — confirmed by the user's own ~15 clicks
across three browser environments (device, cloud 1, cloud 2); the
reCAPTCHA itself cleared successfully many times, including once with
a full image-grid challenge. No account exists, no fingerprint was
issued, no API key was created, and the email was never entered
anywhere. The SN19 adapter is implemented but UNVERIFIED; the template
narrator is the default and the track defaults to Track 2 unless SN19
later verifies after the site is fixed. Retry the signup only if the
site fixes it or the user says so.

Optional BYO-key adapters (paid, never required): Chutes SN64 and Targon
SN4. They exist so a user with their own key can swap the brain; the tool
never spends money on its own.

Every provider returns plain text; the caller post-validates the numbers
(see narrator.validate_numbers_against_results) and falls back to the
template on any mismatch.
"""

from __future__ import annotations

import os

import httpx


class ProviderUnavailable(RuntimeError):
    pass


def _client(timeout: float = 60.0) -> httpx.Client:
    # Same egress-proxy constraint as subnetsage.data.http: httpx's env
    # proxy parsing crashes on this VM's NO_PROXY value, so pass the proxy
    # explicitly and ignore the environment. trust_env=False also drops
    # SSL_CERT_FILE, so pass the egress CA bundle explicitly.
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    verify = os.environ.get("SSL_CERT_FILE", True)
    return httpx.Client(timeout=timeout, proxy=proxy, trust_env=False, verify=verify)


class OpenAICompatibleProvider:
    """One chat-completions client for any OpenAI-compatible endpoint."""

    def __init__(
        self,
        name: str,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: float = 60.0,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self._client = _client(timeout)

    def complete(self, system: str, user: str) -> str:
        if not self.api_key:
            raise ProviderUnavailable(f"{self.name}: no API key configured")
        try:
            resp = self._client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    "temperature": 0.0,
                },
            )
        except httpx.HTTPError as e:
            raise ProviderUnavailable(f"{self.name}: request failed: {e}") from e
        if resp.status_code != 200:
            raise ProviderUnavailable(
                f"{self.name}: HTTP {resp.status_code}: {resp.text[:200]}"
            )
        try:
            return resp.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderUnavailable(f"{self.name}: unexpected response shape") from e


def nineteen_provider() -> OpenAICompatibleProvider:
    """SN19 Nineteen. Key via env NINETEEN_API_KEY (from nineteen.ai/app)."""
    return OpenAICompatibleProvider(
        name="nineteen-sn19",
        base_url="https://api.nineteen.ai/v1",
        model="unsloth/Meta-Llama-3.1-8B-Instruct",
        api_key=os.environ.get("NINETEEN_API_KEY"),
    )


def chutes_provider() -> OpenAICompatibleProvider:
    """Chutes SN64 (paid, BYO key). Never required."""
    return OpenAICompatibleProvider(
        name="chutes-sn64",
        base_url="https://llm.chutes.ai/v1",
        model="deepseek-ai/DeepSeek-V3.1",
        api_key=os.environ.get("CHUTES_API_KEY"),
    )


def targon_provider() -> OpenAICompatibleProvider:
    """Targon SN4 (paid, BYO key). Never required."""
    return OpenAICompatibleProvider(
        name="targon-sn4",
        base_url="https://api.targon.com/v1",
        model="meta-llama/Llama-3.1-8B-Instruct",
        api_key=os.environ.get("TARGON_API_KEY"),
    )


def default_provider() -> OpenAICompatibleProvider | None:
    """The narrator brain if a key is configured, else None (template)."""
    for factory in (nineteen_provider, chutes_provider, targon_provider):
        p = factory()
        if p.api_key:
            return p
    return None
