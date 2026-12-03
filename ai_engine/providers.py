"""LLM provider abstraction (OpenAI / Gemini via REST). Optional – the app works without AI.

Guardrails:
* Never called unless a provider is configured AND the user has authorised external processing.
* Outputs are parsed as JSON and validated against a minimal schema; invalid output is rejected.
* Outputs are always labelled as drafts/suggestions and never written into calculations.
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from config import settings


class ProviderError(RuntimeError):
    pass


@dataclass
class AIResult:
    provider: str
    model: str
    data: dict
    raw: str
    label: str = "AI DRAFT – suggestion only; requires professional review"


class LLMProvider:
    name = "none"

    def available(self) -> tuple[bool, str]:
        return False, "AI disabled (PRANYA_AI_PROVIDER=none)"

    def complete_json(self, system: str, user: str, required_keys: list[str]) -> AIResult:
        raise ProviderError("No AI provider configured – deterministic features remain available")


def _post(url: str, payload: dict, headers: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json",
                                                                                   **headers})
    try:
        with urllib.request.urlopen(req, timeout=settings.AI_TIMEOUT_SECONDS) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise ProviderError(f"Provider HTTP {e.code}: {e.read()[:300]!r}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderError(f"Provider unreachable: {e}") from e


def parse_json(text: str, required_keys: list[str]) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ProviderError("AI output was not JSON – rejected")
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise ProviderError(f"AI output JSON invalid – rejected ({e})") from e
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ProviderError(f"AI output missing required fields {missing} – rejected")
    return data


class OpenAIProvider(LLMProvider):
    name = "openai"

    def available(self):
        if not settings.OPENAI_API_KEY or not settings.OPENAI_MODEL:
            return False, "Set OPENAI_API_KEY and OPENAI_MODEL in .env"
        return True, f"OpenAI ({settings.OPENAI_MODEL})"

    def complete_json(self, system, user, required_keys):
        ok, msg = self.available()
        if not ok:
            raise ProviderError(msg)
        body = _post("https://api.openai.com/v1/chat/completions",
                     {"model": settings.OPENAI_MODEL, "temperature": 0,
                      "response_format": {"type": "json_object"},
                      "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
                     {"Authorization": f"Bearer {settings.OPENAI_API_KEY}"})
        raw = body["choices"][0]["message"]["content"]
        return AIResult(self.name, settings.OPENAI_MODEL, parse_json(raw, required_keys), raw)


class GeminiProvider(LLMProvider):
    name = "gemini"

    def available(self):
        if not settings.GEMINI_API_KEY or not settings.GEMINI_MODEL:
            return False, "Set GEMINI_API_KEY and GEMINI_MODEL in .env"
        return True, f"Gemini ({settings.GEMINI_MODEL})"

    def complete_json(self, system, user, required_keys):
        ok, msg = self.available()
        if not ok:
            raise ProviderError(msg)
        url = (f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent")
        body = _post(url, {"systemInstruction": {"parts": [{"text": system}]},
                           "contents": [{"role": "user", "parts": [{"text": user}]}],
                           "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}},
                     {"x-goog-api-key": settings.GEMINI_API_KEY})
        raw = body["candidates"][0]["content"]["parts"][0]["text"]
        return AIResult(self.name, settings.GEMINI_MODEL, parse_json(raw, required_keys), raw)


def get_provider() -> LLMProvider:
    return {"openai": OpenAIProvider, "gemini": GeminiProvider}.get(settings.AI_PROVIDER, LLMProvider)()
