import os
import re
from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field
from dotenv import dotenv_values


DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


class Settings(BaseSettings):
    database_url: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = DEFAULT_GEMINI_MODEL
    # Live Gemini is the safe default for deployed services. Local/offline work
    # must opt into mock mode explicitly.
    analysis_provider: Literal["mock", "gemini"] = "gemini"
    gemini_mock_mode: bool = False
    gemini_max_retries: int = 2
    # Tightened for responsiveness: a healthy Gemini response lands in ~5-15s.
    # A hung call (upstream 503, slow model) now fails over in ~25s instead of
    # stealing the whole 60s budget before we fall back to the next credential.
    gemini_request_timeout_seconds: float = 25
    gemini_total_timeout_seconds: float = 75
    gemini_rate_limit_cooldown_seconds: float = 30
    # One revision instead of two. Phase 9's weighted scoring already stops
    # chasing paraphrase noise; a second revision rarely improves issue count
    # and nearly doubles wall-clock on the hot path.
    analysis_max_revisions: int = Field(default=1, ge=0, le=3)
    analysis_revision_flag_threshold: int = Field(default=2, ge=1, le=20)
    analysis_revision_timeout_seconds: float = Field(default=20, gt=0, le=120)
    analysis_deadline_seconds: float = Field(default=25, gt=1, le=300)
    analysis_extraction_budget_seconds: float = Field(default=23, gt=0, le=300)
    analysis_verification_budget_seconds: float = Field(default=8, gt=0, le=300)
    analysis_reconciliation_budget_seconds: float = Field(default=5, gt=0, le=300)
    analysis_finalization_reserve_seconds: float = Field(default=1, ge=0, le=30)
    analysis_reconciliation_max_claims: int = Field(default=12, ge=1, le=50)
    analysis_reconciliation_max_omissions: int = Field(default=6, ge=0, le=30)
    semantic_mode: Literal["off", "auto", "required"] = "auto"
    semantic_model_root: str = "models/semantic"
    embedding_model_id: str = "sentence-transformers/all-MiniLM-L6-v2@5641a78"
    nli_model_id: str = "cross-encoder/nli-MiniLM2-L6-H768@c847a3c"
    semantic_top_k: int = Field(default=4, ge=1, le=10)
    semantic_deadline_seconds: float = Field(default=12.0, gt=0, le=120)
    semantic_max_source_segments: int = Field(default=120, ge=1, le=1000)
    semantic_max_requirements: int = Field(default=100, ge=1, le=1000)
    semantic_max_input_chars: int = Field(default=20000, ge=1000, le=1000000)
    semantic_max_coverage_clauses: int = Field(default=200, ge=1, le=2000)
    semantic_entailment_threshold: float = Field(default=0.72, ge=0.5, le=1)
    semantic_contradiction_threshold: float = Field(default=0.70, ge=0.5, le=1)
    version_match_similarity_threshold: float = Field(default=0.78, ge=0.5, le=1)
    version_conflict_similarity_threshold: float = Field(default=0.65, ge=0.5, le=1)
    version_conflict_nli_threshold: float = Field(default=0.75, ge=0.5, le=1)
    cors_origins: list[str] = ["http://localhost:5173"]
    gmail_enabled: bool = False
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    gmail_token_encryption_key: str | None = None
    frontend_url: str = "http://localhost:5173"  # used by Gmail OAuth redirects
    clarification_frontend_url: str | None = None
    clarification_public_read_capacity: int = Field(default=60, ge=1, le=1000)
    clarification_public_submit_capacity: int = Field(default=10, ge=1, le=1000)
    clarification_request_max_bytes: int = Field(default=1024 * 1024, ge=1024, le=10 * 1024 * 1024)
    gmail_cookie_secure: bool = False
    session_cookie_name: str = "briefready_session"
    session_cookie_secure: bool = False  # True in prod
    session_lifetime_days: int = 30
    demo_session_ttl_hours: int = Field(default=24, ge=1, le=720)
    demo_cleanup_batch_size: int = Field(default=25, ge=1, le=500)
    demo_seed_project_enabled: bool = True
    conversion_max_file_bytes: int = Field(default=20 * 1024 * 1024, ge=1)
    conversion_max_text_bytes: int = Field(default=1 * 1024 * 1024, ge=1)
    conversion_max_audio_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    conversion_max_audio_duration_seconds: float = Field(default=600.0, gt=0, le=7200)
    conversion_audio_max_concurrent: int = Field(default=1, ge=1, le=64)
    conversion_document_max_concurrent: int = Field(default=2, ge=1, le=64)
    conversion_audio_timeout_seconds: float = Field(default=60.0, gt=0, le=600)
    conversion_audio_queue_timeout_seconds: float = Field(default=0.0, ge=0, le=60)
    conversion_document_queue_timeout_seconds: float = Field(default=0.0, ge=0, le=60)
    conversion_timeout_seconds: float = Field(default=30.0, gt=0, le=600)
    conversion_max_filename_length: int = Field(default=255, ge=16, le=1024)
    conversion_pdf_max_pages: int = Field(default=100, ge=1, le=10000)
    conversion_pdf_ocr_enabled: bool = False
    conversion_pdf_ocr_language: str = "eng"
    conversion_pdf_ocr_dpi: int = Field(default=200, ge=72, le=600)
    conversion_pdf_ocr_max_pixels: int = Field(default=20_000_000, ge=1_000_000)
    conversion_pdf_ocr_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    conversion_docx_max_members: int = Field(default=10000, ge=1, le=100000)
    conversion_docx_max_uncompressed_bytes: int = Field(default=100 * 1024 * 1024, ge=1)
    conversion_docx_max_compression_ratio: int = Field(default=1000, ge=1, le=100000)
    conversion_legacy_doc_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    conversion_legacy_doc_enabled: bool = False
    conversion_rate_limit_capacity: int = Field(default=20, ge=1, le=1000)
    conversion_rate_limit_refill_per_second: float = Field(default=20 / 60, gt=0)
    conversion_libreoffice_binary: str = "soffice"
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    whisper_vad_enabled: bool = True
    whisper_download_root: str | None = None
    whisper_local_files_only: bool = False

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
