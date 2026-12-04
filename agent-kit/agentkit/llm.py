"""Model-neutral AI client with per-task routing, fallbacks and a hard monthly budget cap.

Providers are called over plain HTTPS so no vendor SDK is required. Switching a task to
another model is a config change, e.g.:

    models:
      ask:      [gemini/gemini-3.1-flash-lite@free, anthropic/claude-haiku-5-5]
      brief:    [anthropic/claude-haiku-5-5]
      research: [anthropic/claude-sonnet-5-5]
    prices_per_mtok:          # USD per million tokens [input, output]; @free costs 0
      anthropic/claude-haiku-5-5: [0.10, 0.50]
    monthly_cap_usd: 25

API keys come from environment variables: ANTHROPIC_API_KEY, GEMINI_API_KEY,
CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import requests


class BudgetExceeded(RuntimeError):
    pass


class ProviderError(RuntimeError):
    pass


@dataclass
class Reply:
    text: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float


class Ledger:
    """Month-by-month spend record kept in a small JSON file."""

    def __init__(self, path: Path, cap_usd: float):
        self.path, self.cap = Path(path), cap_usd

    def _load(self) -> dict:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def month(self) -> str:
        return time.strftime("%Y-%m")

    def spent(self) -> float:
        return self._load().get(self.month(), 0.0)

    def check(self) -> None:
        if self.spent() >= self.cap:
            raise BudgetExceeded(f"monthly cap ${self.cap:.2f} reached")

    def add(self, usd: float) -> None:
        d = self._load()
        d[self.month()] = round(d.get(self.month(), 0.0) + usd, 6)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(d, indent=2))


def _anthropic(model: str, system: str, prompt: str, max_tokens: int) -> tuple[str, int, int]:
    r = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                 "content-type": "application/json"},
        json={"model": model, "max_tokens": max_tokens, "system": system,
              "messages": [{"role": "user", "content": prompt}]},
        timeout=120,
    )
    if r.status_code != 200:
        raise ProviderError(f"anthropic {r.status_code}: {r.text[:300]}")
    j = r.json()
    text = "".join(b.get("text", "") for b in j["content"] if b.get("type") == "text")
    return text, j["usage"]["input_tokens"], j["usage"]["output_tokens"]


def _gemini(model: str, system: str, prompt: str, max_tokens: int) -> tuple[str, int, int]:
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"], "content-type": "application/json"},
        json={"systemInstruction": {"parts": [{"text": system}]},
              "contents": [{"role": "user", "parts": [{"text": prompt}]}],
              "generationConfig": {"maxOutputTokens": max_tokens}},
        timeout=120,
    )
    if r.status_code != 200:
        raise ProviderError(f"gemini {r.status_code}: {r.text[:300]}")
    j = r.json()
    text = "".join(p.get("text", "") for p in j["candidates"][0]["content"]["parts"])
    u = j.get("usageMetadata", {})
    return text, u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0)


def _cloudflare(model: str, system: str, prompt: str, max_tokens: int) -> tuple[str, int, int]:
    acct = os.environ["CLOUDFLARE_ACCOUNT_ID"]
    r = requests.post(
        f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}",
        headers={"Authorization": f"Bearer {os.environ['CLOUDFLARE_API_TOKEN']}"},
        json={"messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
              "max_tokens": max_tokens},
        timeout=120,
    )
    if r.status_code != 200:
        raise ProviderError(f"cloudflare {r.status_code}: {r.text[:300]}")
    j = r.json()["result"]
    u = j.get("usage", {})
    return j.get("response", ""), u.get("prompt_tokens", 0), u.get("completion_tokens", 0)


PROVIDERS = {"anthropic": _anthropic, "gemini": _gemini, "cloudflare": _cloudflare}


class Client:
    def __init__(self, config: dict, ledger_path: Path):
        self.routes: dict[str, list[str]] = config["models"]
        self.prices: dict[str, list[float]] = config.get("prices_per_mtok", {})
        self.ledger = Ledger(ledger_path, float(config.get("monthly_cap_usd", 10)))

    def _cost(self, route: str, tin: int, tout: int) -> float:
        if route.endswith("@free"):
            return 0.0
        pin, pout = self.prices.get(route, [0.0, 0.0])
        return tin / 1e6 * pin + tout / 1e6 * pout

    def ask(self, task: str, system: str, prompt: str, max_tokens: int = 800) -> Reply:
        """Try each model routed to this task in order; free tiers first, cap enforced."""
        errors = []
        for route in self.routes[task]:
            if not route.endswith("@free"):
                self.ledger.check()
            provider, model = route.split("/", 1)
            model = model.removesuffix("@free")
            try:
                text, tin, tout = PROVIDERS[provider](model, system, prompt, max_tokens)
            except (ProviderError, KeyError, requests.RequestException) as e:
                errors.append(f"{route}: {e}")
                continue
            cost = self._cost(route, tin, tout)
            self.ledger.add(cost)
            return Reply(text, route, tin, tout, cost)
        raise ProviderError("all routes failed: " + " | ".join(errors))
