"""Documented Adaption AI REST Client (https://api.prod.adaptionlabs.ai).

Uses ONLY documented Adaption Labs endpoints (/api/v1/datasets) and Bearer ptlive_* auth.
Never fabricates API calls or training results when ADAPTION_AI_API_KEY is missing.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.config import get_settings

DEFAULT_ADAPTION_BASE_URL = "https://api.prod.adaptionlabs.ai"


class AdaptionAIClient:
    @property
    def api_key(self) -> str:
        return (get_settings().adaption_ai_api_key or "").strip()

    @property
    def base_url(self) -> str:
        return (get_settings().adaption_ai_base_url or DEFAULT_ADAPTION_BASE_URL).rstrip("/")

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def status(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "configured": False,
                "base_url": self.base_url,
                "status": "not_configured",
                "blocker": (
                    "Set ADAPTION_AI_API_KEY (ptlive_* Bearer token from your Adaption Labs dashboard) in .env "
                    "to enable live Adaptive Data API (/api/v1/datasets) sync and AutoScientist runs."
                ),
            }
        return {
            "configured": True,
            "base_url": self.base_url,
            "status": "ready",
            "key_prefix": self.api_key[:7] + "...",
        }

    async def list_datasets(self) -> dict[str, Any]:
        if not self.is_configured:
            return {"ok": False, "error": self.status()["blocker"]}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(
                    f"{self.base_url}/api/v1/datasets",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
            if resp.status_code >= 400:
                return {"ok": False, "status_code": resp.status_code, "error": resp.text[:300]}
            return {"ok": True, "data": resp.json()}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    async def upload_synthetic_dataset(self, name: str, records: list[dict[str, Any]]) -> dict[str, Any]:
        """Upload reviewed non-confidential synthetic evaluation records to Adaption Adaptive Data API."""
        if not self.is_configured:
            return {"ok": False, "error": self.status()["blocker"]}
        payload = {
            "name": name,
            "description": "BriefReady reviewed synthetic freelance requirement evaluation dataset (no private customer data).",
            "records": records,
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/v1/datasets",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
            if resp.status_code >= 400:
                return {"ok": False, "status_code": resp.status_code, "error": resp.text[:300]}
            return {"ok": True, "data": resp.json()}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


adaption_client = AdaptionAIClient()
