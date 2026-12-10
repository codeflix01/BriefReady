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

    def __post_init__(self) -> None:
        if self.error:
            from app.security.auth import redact_secrets
            self.error = str(redact_secrets(self.error))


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
    def __init__(self) -> None:
        self._resolved_gemini_model: Optional[str] = None
        self._gemini_candidates: list[str] = []
        self._failed_gemini_models: set[str] = set()
        self._resolved_compat_model: Optional[str] = None
        self._failed_compat_models: set[str] = set()

    @property
    def settings(self):
        return get_settings()

    def _is_groq_base(self) -> bool:
        return "api.groq.com" in (self.settings.llm_base_url or "").lower()

    def _groq_fallback_models(self, primary: str) -> list[str]:
        """Bounded free-tier Groq model preference list (never rotates indefinitely)."""
        ordered = [
            primary,
            "openai/gpt-oss-120b",
            "openai/gpt-oss-20b",
            "llama-3.3-70b-versatile",
        ]
        deduped: list[str] = []
        for m in ordered:
            cleaned = (m or "").strip()
            if cleaned and cleaned not in deduped and cleaned not in self._failed_compat_models:
                deduped.append(cleaned)
        return deduped[:3]

    async def resolve_gemini_model(self, api_key: str, force_discover: bool = False) -> str:
        """Return an active generateContent-capable Gemini Flash model, auto-discovering via /v1beta/models on 404."""
        configured = (self.settings.llm_model or "gemini-flash-latest").strip().removeprefix("models/")
        if not force_discover and self._resolved_gemini_model and self._resolved_gemini_model not in self._failed_gemini_models:
            return self._resolved_gemini_model
        if not force_discover and configured and configured not in self._failed_gemini_models:
            return configured
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                r = await client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    params={"key": api_key, "pageSize": 100},
                )
            if r.status_code == 200:
                models_raw = r.json().get("models") or []
                candidates: list[str] = []
                for m in models_raw:
                    methods = m.get("supportedGenerationMethods") or []
                    name = str(m.get("name") or "").removeprefix("models/")
                    low = name.lower()
                    if "generateContent" not in methods or "gemini" not in low:
                        continue
                    if any(bad in low for bad in ("embedding", "tts", "imagen", "veo", "aqa", "bison", "gecko", "robotics", "computer-use", "image-gen", "native-audio")):
                        continue
                    if name not in self._failed_gemini_models:
                        candidates.append(name)

                def _rank(name: str) -> tuple[int, int, int, str]:
                    low = name.lower()
                    if low == "gemini-flash-latest":
                        return (0, 999, 999, name)
                    is_flash = "flash" in low
                    is_lite = "lite" in low
                    is_exp = any(t in low for t in ("exp", "preview", "thinking"))
                    ver_match = re.search(r"gemini-(\d+)(?:\.(\d+))?", low)
                    maj = int(ver_match.group(1)) if ver_match else 0
                    minor = int(ver_match.group(2) or 0) if ver_match else 0
                    tier = 1 if (is_flash and not is_lite and not is_exp) else (
                        2 if (is_flash and not is_exp) else (
                            3 if is_flash else 4
                        )
                    )
                    return (tier, -maj, -minor, name)

                if candidates:
                    candidates.sort(key=_rank)
                    self._gemini_candidates = candidates
                    self._resolved_gemini_model = candidates[0]
                    return self._resolved_gemini_model
        except Exception:
            pass
        fallback_list = ["gemini-2.5-flash-lite", "gemini-flash-latest", "gemini-2.0-flash", "gemini-2.0-flash-lite"]
        self._gemini_candidates = [fb for fb in fallback_list if fb not in self._failed_gemini_models]
        for fb in self._gemini_candidates:
            self._resolved_gemini_model = fb
            return fb
        return configured or "gemini-flash-latest"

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
                    api_key = (self.settings.gemini_api_key or self.settings.llm_api_key or "").strip().strip('"').strip("'")
                    statuses["active_provider"] = "gemini"
                    statuses["active_model"] = await self.resolve_gemini_model(api_key, force_discover=self._resolved_gemini_model is None)
            elif prov in {"openai", "openai_compatible"} and (self.settings.openai_api_key or self.settings.llm_api_key):
                label = "groq (openai_compatible)" if (prov == "openai_compatible" and self._is_groq_base()) else prov
                statuses["available_providers"].append(label)
                if not statuses["active_provider"]:
                    statuses["active_provider"] = label
                    statuses["active_model"] = self._resolved_compat_model or self.settings.llm_model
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
                # Do not retry immediately if provider isn't running locally or already exhausted free-tier 429 rotation
                if "ConnectError" in last_error or "refused" in last_error.lower() or "429" in last_error:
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
                api_key = (self.settings.gemini_api_key or self.settings.llm_api_key or "").strip().strip('"').strip("'")
                if not api_key:
                    return LLMResult(ok=False, provider="gemini", model=self.settings.llm_model, error="Missing Gemini API key")
                model = await self.resolve_gemini_model(api_key)
                payload: dict[str, Any] = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {"temperature": temperature},
                }
                if expect_json:
                    payload["generationConfig"]["responseMimeType"] = "application/json"
                async with httpx.AsyncClient(timeout=timeout) as client:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                    resp = await client.post(url, params={"key": api_key}, json=payload)
                    # Self-heal retired/renamed (404) or per-model free-tier quota-limited (429) Gemini models automatically!
                    if resp.status_code in {404, 429}:
                        if resp.status_code == 404:
                            self._failed_gemini_models.add(model)
                        if not self._gemini_candidates:
                            await self.resolve_gemini_model(api_key, force_discover=True)
                        tried_alts = 0
                        for alt in list(self._gemini_candidates):
                            if alt == model or alt in self._failed_gemini_models:
                                continue
                            if tried_alts >= 2:
                                break
                            tried_alts += 1
                            alt_url = f"https://generativelanguage.googleapis.com/v1beta/models/{alt}:generateContent"
                            alt_resp = await client.post(alt_url, params={"key": api_key}, json=payload)
                            if alt_resp.status_code == 404:
                                self._failed_gemini_models.add(alt)
                                continue
                            if alt_resp.status_code < 400:
                                model = alt
                                resp = alt_resp
                                break
                            if alt_resp.status_code != 429:
                                model = alt
                                resp = alt_resp
                                break
                    # Retry without responseMimeType if a specific model rejects JSON mime mode with 400
                    if resp.status_code == 400 and expect_json and "responseMimeType" in payload.get("generationConfig", {}):
                        retry_payload = {
                            "systemInstruction": payload["systemInstruction"],
                            "contents": payload["contents"],
                            "generationConfig": {"temperature": temperature},
                        }
                        resp_retry = await client.post(
                            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                            params={"key": api_key},
                            json=retry_payload,
                        )
                        if resp_retry.status_code < 400:
                            resp = resp_retry
                elapsed = int((time.perf_counter() - t0) * 1000)
                if resp.status_code == 429:
                    return LLMResult(ok=False, provider="gemini", model=model, latency_ms=elapsed, error="Rate limited (429)")
                if resp.status_code >= 400:
                    err_msg = ""
                    try:
                        err_msg = str((resp.json().get("error") or {}).get("message") or "")[:140]
                    except Exception:
                        err_msg = ""
                    err_label = f"HTTP {resp.status_code}: {err_msg}" if err_msg else f"HTTP {resp.status_code}"
                    return LLMResult(ok=False, provider="gemini", model=model, latency_ms=elapsed, error=err_label)
                self._resolved_gemini_model = model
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
                api_key = (
                    (self.settings.llm_api_key or self.settings.openai_api_key or "")
                    if provider == "openai_compatible"
                    else (self.settings.openai_api_key or self.settings.llm_api_key or "")
                ).strip().strip('"').strip("'")
                if not api_key:
                    return LLMResult(ok=False, provider=provider, model=self.settings.llm_model, error="Missing LLM/OpenAI API key")
                base_url = (self.settings.llm_base_url or "https://api.openai.com/v1").rstrip("/")
                is_groq = "api.groq.com" in base_url.lower()
                provider_label = "groq" if is_groq else provider
                primary_model = (self._resolved_compat_model or self.settings.llm_model or "gpt-4o-mini").strip()
                models_to_try = self._groq_fallback_models(primary_model) if is_groq else [primary_model]

                # Groq requires the word "json" in the prompt when using response_format={"type": "json_object"}
                eff_sys = system_prompt
                if expect_json and "json" not in (system_prompt + " " + user_prompt).lower():
                    eff_sys = system_prompt.rstrip() + "\nRespond strictly with a valid JSON object."

                def _build_compat_payload(mdl: str, use_json_mode: bool) -> dict[str, Any]:
                    p: dict[str, Any] = {
                        "model": mdl,
                        "temperature": temperature,
                        "messages": [
                            {"role": "system", "content": eff_sys},
                            {"role": "user", "content": user_prompt},
                        ],
                    }
                    if use_json_mode:
                        p["response_format"] = {"type": "json_object"}
                    if is_groq and "gpt-oss" in mdl.lower():
                        # Keep reasoning effort bounded so JSON emits fast within free-tier token budgets
                        p["reasoning_effort"] = "low"
                        p["max_completion_tokens"] = 4096
                    return p

                resp: Optional[httpx.Response] = None
                chosen_model = models_to_try[0]
                async with httpx.AsyncClient(timeout=timeout) as client:
                    for idx_m, mdl in enumerate(models_to_try):
                        chosen_model = mdl
                        payload = _build_compat_payload(mdl, expect_json)
                        r = await client.post(
                            f"{base_url}/chat/completions",
                            headers={"Authorization": f"Bearer {api_key}"},
                            json=payload,
                        )
                        # If Groq JSON mode returns 400 (e.g., json_validate_failed), retry once without strict json_object
                        if r.status_code == 400 and expect_json:
                            r_retry = await client.post(
                                f"{base_url}/chat/completions",
                                headers={"Authorization": f"Bearer {api_key}"},
                                json=_build_compat_payload(mdl, False),
                            )
                            if r_retry.status_code < 400:
                                r = r_retry
                        resp = r
                        if r.status_code < 400:
                            break
                        if r.status_code == 404:
                            self._failed_compat_models.add(mdl)
                            continue
                        if r.status_code == 429:
                            # Brief bounded backoff before trying next allowed model (max 2 fallbacks)
                            if idx_m < len(models_to_try) - 1:
                                await asyncio.sleep(0.8)
                                continue
                            break
                        # Other 4xx (e.g. 401 invalid key): stop immediately
                        if r.status_code in {401, 403}:
                            break

                elapsed = int((time.perf_counter() - t0) * 1000)
                if resp is None:
                    return LLMResult(ok=False, provider=provider_label, model=chosen_model, latency_ms=elapsed, error="No response")
                if resp.status_code == 429:
                    return LLMResult(ok=False, provider=provider_label, model=chosen_model, latency_ms=elapsed, error="Rate limited (429)")
                if resp.status_code >= 400:
                    err_msg = ""
                    try:
                        err_msg = str((resp.json().get("error") or {}).get("message") or "")[:140]
                    except Exception:
                        err_msg = ""
                    err_label = f"HTTP {resp.status_code}: {err_msg}" if err_msg else f"HTTP {resp.status_code}"
                    return LLMResult(ok=False, provider=provider_label, model=chosen_model, latency_ms=elapsed, error=err_label)

                data = resp.json()
                msg = (data.get("choices") or [{}])[0].get("message") or {}
                text = (msg.get("content") or "").strip()
                if not text and msg.get("reasoning"):
                    text = str(msg.get("reasoning") or "").strip()
                usage = data.get("usage", {})
                parsed = _extract_json_block(text) if expect_json else None
                if (parsed is not None) if expect_json else bool(text):
                    self._resolved_compat_model = chosen_model
                return LLMResult(
                    ok=bool(parsed) if expect_json else bool(text),
                    provider=provider_label,
                    model=chosen_model,
                    content=text,
                    parsed_json=parsed,
                    latency_ms=elapsed,
                    prompt_tokens=int(usage.get("prompt_tokens", 0)),
                    completion_tokens=int(usage.get("completion_tokens", 0)),
                    error=None if (parsed or not expect_json) else f"Malformed JSON from {provider_label}/{chosen_model}",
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
