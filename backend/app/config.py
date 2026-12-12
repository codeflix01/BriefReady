"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(REPO_ROOT / ".env"), str(BACKEND_ROOT / ".env")],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "BriefReady"
    app_version: str = "6.0.0"

    # Database
    database_url: str = f"sqlite:///{(BACKEND_ROOT / 'briefready_dev.db').as_posix()}"

    # Security
    secret_key: str = "dev-only-briefready-secret-key-change-in-production-32bytes"
    jwt_previous_secrets: str = ""  # Comma-separated prior verification secrets during zero-downtime key rotation
    session_expire_hours: int = 24
    invitation_expiry_hours: int = 72
    max_upload_mb: int = 10
    max_request_chars: int = 25000
    rate_limit_per_minute: int = 90
    ai_rate_limit_per_minute: int = 30
    ai_user_rate_limit_per_minute: int = 20

    # Isolated Remote Playwright Verification Worker (DoneProof)
    browser_worker_url: str = ""
    browser_worker_secret: str = ""
    browser_worker_timeout_seconds: int = 45

    # AI Provider
    llm_provider: str = "auto"  # auto | gemini | openai | ollama | openai_compatible | rule_based
    llm_model: str = "gemini-2.5-flash"
    llm_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    llm_base_url: str = ""
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3:4b"
    llm_timeout_seconds: int = 45
    llm_max_retries: int = 2

    # Optional Adaption AI
    adaption_ai_api_key: str = ""
    adaption_ai_base_url: str = ""

    # URLs & CORS
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://127.0.0.1:8000"
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:5174,http://127.0.0.1:5174,"
        "http://localhost:4173,http://127.0.0.1:4173,"
        "http://localhost:3000,http://127.0.0.1:3000"
    )
    cors_origin_regex: str = ""

    # Paths
    knowledge_base_dir: str = str(REPO_ROOT / "knowledge_base")
    upload_dir: str = str(BACKEND_ROOT / "uploads")

    @staticmethod
    def is_loopback_url(url: str) -> bool:
        from urllib.parse import urlparse

        host = (urlparse((url or "").strip()).hostname or "").lower().strip("[]")
        return host in {"", "localhost", "127.0.0.1", "::1", "0.0.0.0"}

    @property
    def cors_origin_list(self) -> List[str]:
        origins: List[str] = []
        for raw in self.cors_origins.split(","):
            cleaned = raw.strip().strip('"').strip("'").rstrip("/")
            if cleaned and cleaned != "*" and cleaned not in origins:
                origins.append(cleaned)
        if self.frontend_url:
            fu = self.frontend_url.strip().strip('"').strip("'").rstrip("/")
            if fu and fu != "*" and fu not in origins:
                origins.append(fu)
        return origins

    @property
    def dev_cors_origin_regex(self) -> str | None:
        """In non-production local dev only, allow any localhost/loopback/private-LAN dev port without wildcard '*'."""
        if self.cors_origin_regex.strip():
            return self.cors_origin_regex.strip()
        if self.app_env.lower().strip() == "production":
            return None
        return (
            r"^https?://("
            r"localhost|127\.0\.0\.1|\[::1\]|"
            r"192\.168\.\d{1,3}\.\d{1,3}|"
            r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
            r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
            r")(:\d+)?$"
        )

    @property
    def jwt_verification_secrets(self) -> List[str]:
        secrets_list: List[str] = [self.secret_key]
        for part in (self.jwt_previous_secrets or "").split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in secrets_list:
                secrets_list.append(cleaned)
        return secrets_list

    @property
    def effective_api_key(self) -> str:
        return (
            self.llm_api_key
            or self.gemini_api_key
            or self.openai_api_key
            or os.getenv("GEMINI_API_KEY", "")
            or os.getenv("OPENAI_API_KEY", "")
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
