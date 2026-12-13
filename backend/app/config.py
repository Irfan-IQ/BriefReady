import os
import re
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from dotenv import dotenv_values


class Settings(BaseSettings):
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    # Live Gemini is the safe default for deployed services. Local/offline work
    # must opt into mock mode explicitly.
    analysis_provider: Literal["mock", "gemini"] = "gemini"
    gemini_mock_mode: bool = False
    gemini_max_retries: int = 3
    gemini_request_timeout_seconds: float = 60
    gemini_total_timeout_seconds: float = 180
    gemini_rate_limit_cooldown_seconds: float = 60
    analysis_max_revisions: int = Field(default=2, ge=0, le=3)
    analysis_revision_flag_threshold: int = Field(default=2, ge=1, le=20)
    analysis_revision_timeout_seconds: float = Field(default=45, gt=0, le=120)
    cors_origins: list[str] = ["http://localhost:5173"]
    gmail_enabled: bool = False
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    gmail_token_encryption_key: str | None = None
    frontend_url: str = "http://localhost:5173"  # used by Gmail OAuth redirects
    gmail_cookie_secure: bool = False
    session_cookie_name: str = "briefready_session"
    session_cookie_secure: bool = False  # True in prod
    session_lifetime_days: int = 30

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    def gemini_api_keys(self) -> list[tuple[str, str]]:
        """Return unique Gemini credentials in deterministic primary-first order.

        Pydantic intentionally ignores unknown deployment variables, so numbered
        keys are discovered directly from the process environment as well as the
        optional local dotenv file loaded by BaseSettings.
        """
        values: list[tuple[str, str]] = []
        if self.gemini_api_key and self.gemini_api_key.strip():
            values.append(("PRIMARY", self.gemini_api_key.strip()))
        numbered: list[tuple[int, str, str]] = []
        # dotenv_values makes undeclared numbered keys available locally; the
        # process environment then overrides it exactly as deployment platforms do.
        environment = {**dotenv_values(".env"), **os.environ}
        for name, value in environment.items():
            match = re.fullmatch(r"GEMINI_API_KEY_(\d+)", name)
            if match and value and value.strip():
                numbered.append((int(match.group(1)), name, value.strip()))
        values.extend((name, value) for _, name, value in sorted(numbered))
        seen: set[str] = set()
        return [(name, value) for name, value in values if not (value in seen or seen.add(value))]


@lru_cache
def get_settings() -> Settings:
    return Settings()
