from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    analysis_provider: Literal["mock", "gemini"] = "mock"
    cors_origins: list[str] = ["http://localhost:5173"]
    gmail_enabled: bool = False
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    gmail_token_encryption_key: str | None = None
    frontend_url: str = "http://localhost:5173"
    gmail_cookie_secure: bool = False
    session_cookie_name: str = "briefready_session"
    session_cookie_secure: bool = False  # True in prod
    session_lifetime_days: int = 30
    password_reset_token_lifetime_hours: int = 1
    email_verification_token_lifetime_hours: int = 24
    auth_token_secret: str | None = None  # itsdangerous signing key; required when auth is on
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: str | None = None
    google_oauth_redirect_uri: str | None = None  # e.g. http://localhost:8000/auth/google/callback
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_address: str = "no-reply@briefready.local"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
