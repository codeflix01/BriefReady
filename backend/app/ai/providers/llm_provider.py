"""Unified LLM Provider architecture: Gemini, OpenAI, OpenAI-compatible, and local Ollama.

Never exposes API keys to the browser and never silently fakes LLM output when unavailable.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app.config import get_settings


@dataclass
class LLMResult:
    ok: bool
    provider: str
    model: str
    content: str = ""
    parsed_json: Optional[dict[str, Any]] = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: Optional[str] = None


def _extract_json_block(text: str) -> Optional[dict[str, Any]]:
    """Safely parse strict JSON from an LLM response (handling optional markdown fences)."""
    if not text:
        return None
    cleaned = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1).strip()
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        return None
    return None


class UnifiedLLMProvider:
    @property
    def settings(self):
        return get_settings()

    def _resolve_provider_order(self) -> list[str]:
        pref = (self.settings.llm_provider or "auto").lower().strip()
        if pref == "rule_based":
            return []
        if pref in {"gemini", "openai", "openai_compatible", "ollama"}:
            return [pref]
        # Auto mode: prefer configured hosted API key first, then local Ollama
        order: list[str] = []
        if self.settings.gemini_api_key or (
            self.settings.llm_api_key and "gemini" in self.settings.llm_model.lower()
        ):
            order.append("gemini")
        if self.settings.openai_api_key or (
            self.settings.llm_api_key and "gemini" not in self.settings.llm_model.lower()
        ):
            order.append("openai_compatible" if self.settings.llm_base_url else "openai")
        order.append("ollama")
        return order

    async def health_check(self) -> dict[str, Any]:
        order = self._resolve_provider_order()
        statuses: dict[str, Any] = {
            "configured_provider": self.settings.llm_provider,
            "configured_model": self.settings.llm_model,
            "ollama_model": self.settings.ollama_model,
            "available_providers": [],
            "active_provider": None,
            "active_model": None,
            "fallback_mode": False,
        }
        for prov in order:
            if prov == "gemini" and (self.settings.gemini_api_key or self.settings.llm_api_key):
                statuses["available_providers"].append("gemini")
                if not statuses["active_provider"]:
                    statuses["active_provider"] = "gemini"
                    statuses["active_model"] = self.settings.llm_model
            elif prov in {"openai", "openai_compatible"} and (self.settings.openai_api_key or self.settings.llm_api_key):
                statuses["available_providers"].append(prov)
                if not statuses["active_provider"]:
                    statuses["active_provider"] = prov
                    statuses["active_model"] = self.settings.llm_model
            elif prov == "ollama":
                try:
                    async with httpx.AsyncClient(timeout=2.5) as client:
                        resp = await client.get(f"{self.settings.ollama_base_url.rstrip('/')}/api/tags")
                        if resp.status_code == 200:
                            models = [m.get("name", "") for m in resp.json().get("models", [])]
                            statuses["available_providers"].append("ollama")
                            statuses["ollama_models_installed"] = models
                            if not statuses["active_provider"]:
                                statuses["active_provider"] = "ollama"
                                chosen = self.settings.ollama_model
                                if models and chosen not in models:
                                    chosen = models[0]
                                statuses["active_model"] = chosen
                except Exception:
                    pass
        if not statuses["active_provider"]:
            statuses["active_provider"] = "deterministic_nlp_rag_fallback"
            statuses["active_model"] = "briefready-hybrid-nlp-v2"
            statuses["fallback_mode"] = True
        return statuses

    async def generate_json(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.1,
    ) -> LLMResult:
        order = self._resolve_provider_order()
        last_error = "No live LLM provider configured or reachable."
        for prov in order:
            for attempt in range(self.settings.llm_max_retries + 1):
                res = await self._call_provider(prov, system_prompt, user_prompt, temperature, expect_json=True)
                if res.ok and res.parsed_json is not None:
                    return res
                last_error = res.error or "Malformed JSON response from LLM."
                # Do not retry immediately if provider isn't running locally
                if "ConnectError" in last_error or "refused" in last_error.lower():
                    break
                if attempt < self.settings.llm_max_retries:
                    await asyncio.sleep(0.5 * (attempt + 1))
        return LLMResult(
            ok=False,
            provider="none",
            model="none",
            error=last_error,
        )

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
    ) -> LLMResult:
        order = self._resolve_provider_order()
        last_error = "No live LLM provider configured or reachable."
        for prov in order:
            res = await self._call_provider(prov, system_prompt, user_prompt, temperature, expect_json=False)
            if res.ok and res.content.strip():
                return res
            last_error = res.error or "Empty response from LLM."
        return LLMResult(ok=False, provider="none", model="none", error=last_error)

    async def _call_provider(
        self,
        provider: str,
        system_prompt: str,
        user_prompt: str,
        temperature: float,
        expect_json: bool,
    ) -> LLMResult:
        t0 = time.perf_counter()
        timeout = float(self.settings.llm_timeout_seconds)
        try:
            if provider == "gemini":
                api_key = self.settings.gemini_api_key or self.settings.llm_api_key
                if not api_key:
                    return LLMResult(ok=False, provider="gemini", model=self.settings.llm_model, error="Missing Gemini API key")
                model = self.settings.llm_model or "gemini-2.5-flash"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                payload: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": temperature},
                }
                if expect_json:
                    payload["generationConfig"]["responseMimeType"] = "application/json"
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, params={"key": api_key}, json=payload)
                elapsed = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 429:
                    return LLMResult(ok=False, provider="gemini", model=model, latency_ms=elapsed, error="Rate limited (429)")
                if resp.status_code >= 400:
                    return LLMResult(ok=False, provider="gemini", model=model, latency_ms=elapsed, error=f"HTTP {resp.status_code}")
                data = resp.json()
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                )
                usage = data.get("usageMetadata", {})
                parsed = _extract_json_block(text) if expect_json else None
                return LLMResult(
                    ok=bool(parsed) if expect_json else bool(text.strip()),
                    provider="gemini",
                    model=model,
                    content=text,
                    parsed_json=parsed,
                    latency_ms=elapsed,
                    prompt_tokens=int(usage.get("promptTokenCount", 0)),
                    completion_tokens=int(usage.get("candidatesTokenCount", 0)),
                    error=None if (parsed or not expect_json) else "Malformed JSON from Gemini",
                )

            if provider in {"openai", "openai_compatible"}:
                api_key = self.settings.openai_api_key or self.settings.llm_api_key
                if not api_key:
                    return LLMResult(ok=False, provider=provider, model=self.settings.llm_model, error="Missing OpenAI API key")
                base_url = (self.settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
                model = self.settings.llm_model or "gpt-4o-mini"
                payload = {
                    "model": model,
                    "temperature": temperature,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                if expect_json:
                    payload["response_format"] = {"type": "json_object"}
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {api_key}"},
                        json=payload,
                    )
                elapsed = int((time.perf_counter() - t0) * 1000)
                if resp.status_code >= 400:
                    return LLMResult(ok=False, provider=provider, model=model, latency_ms=elapsed, error=f"HTTP {resp.status_code}")
                data = resp.json()
                text = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                usage = data.get("usage", {})
                parsed = _extract_json_block(text) if expect_json else None
                return LLMResult(
                    ok=bool(parsed) if expect_json else bool(text.strip()),
                    provider=provider,
                    model=model,
                    content=text,
                    parsed_json=parsed,
                    latency_ms=elapsed,
                    prompt_tokens=int(usage.get("prompt_tokens", 0)),
                    completion_tokens=int(usage.get("completion_tokens", 0)),
                    error=None if (parsed or not expect_json) else "Malformed JSON from OpenAI",
                )

            if provider == "ollama":
                model = self.settings.ollama_model or "gemma3:4b"
                base_url = self.settings.ollama_base_url.rstrip("/")
                payload = {
                    "model": model,
                    "stream": False,
                    "options": {"temperature": temperature, "num_predict": 900},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                if expect_json:
                    payload["format"] = "json"
                async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=2.5)) as client:
                    resp = await client.post(f"{base_url}/api/chat", json=payload)
                elapsed = int((time.perf_counter() - t0) * 1000)
                if resp.status_code >= 400:
                    return LLMResult(ok=False, provider="ollama", model=model, latency_ms=elapsed, error=f"HTTP {resp.status_code}")
                data = resp.json()
                text = data.get("message", {}).get("content", "")
                parsed = _extract_json_block(text) if expect_json else None
                return LLMResult(
                    ok=bool(parsed) if expect_json else bool(text.strip()),
                    provider="ollama",
                    model=model,
                    content=text,
                    parsed_json=parsed,
                    latency_ms=elapsed,
                    prompt_tokens=int(data.get("prompt_eval_count", 0)),
                    completion_tokens=int(data.get("eval_count", 0)),
                    error=None if (parsed or not expect_json) else "Malformed JSON from Ollama",
                )

            return LLMResult(ok=False, provider=provider, model="unknown", error=f"Unsupported provider {provider}")
        except Exception as exc:
            elapsed = int((time.perf_counter() - t0) * 1000)
            return LLMResult(
                ok=False,
                provider=provider,
                model=self.settings.llm_model,
                latency_ms=elapsed,
                error=f"{type(exc).__name__}: {exc}",
            )


llm_provider = UnifiedLLMProvider()
