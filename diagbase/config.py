"""Application settings, read from environment variables (prefix ``DIAGBASE_``)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DIAGBASE_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./var/diagbase.db"
    # Connection used to run natural-language queries. For PostgreSQL this must be a
    # dedicated read-only role. Empty = derive a read-only connection from database_url.
    readonly_database_url: str = ""
    readonly_password: str = "lecture"

    data_dir: Path = Path("./var")
    inbox_dir: Path = Path("./var/inbox")
    reference_dir: Path = Path("./data/reference")

    ai_provider: str = "mock"  # "mock" | "litellm"
    ai_model: str = "anthropic/claude-sonnet-5-5"
    ai_temperature: float = 0.0
    ai_timeout_s: float = 120.0
    # Estimated price in USD per million tokens (input, output), used for cost reporting.
    ai_price_input_per_mtok: float = 3.0
    ai_price_output_per_mtok: float = 15.0
    # Double reading of the critical fields of each domain (issue #217), off by default.
    # DIAGBASE_DOUBLE_LECTURE / DIAGBASE_LLM_MODEL_SECONDE_LECTURE (empty = ai_model).
    double_lecture: bool = False
    llm_model_seconde_lecture: str = ""

    quality_threshold: int = 60
    max_retry_structure: int = 3
    max_retry_donnees: int = 3
    watchdog_timeout_s: int = 600
    review_lock_minutes: int = 15
    worker_poll_s: float = 2.0
    # Run the pipeline workers inside the web process (demo convenience).
    embedded_worker: bool = False

    # Journal purge (issue #30): entries older than this many days can be deleted by
    # ``diagbase purge-journal``. 0 = purge disabled (default until the duration is chosen).
    journal_retention_days: int = 365

    sql_max_rows: int = 500
    sql_timeout_ms: int = 5000

    # Signs the session tokens. Empty (or a published example value): a random key is generated
    # once and kept in ``data_dir`` (diagbase.security.cle_session).
    secret_key: str = ""
    # A visitor without an account reads and questions the base (SPEC §8). False: every
    # screen asks for a DiagBase account.
    acces_anonyme: bool = True
    # When true, trust the X-Utilisateur header (only behind an authenticating proxy).
    auth_trust_header: bool = False

    ocr_enabled: bool = True
    ocr_lang: str = "fra"

    @property
    def storage_dir(self) -> Path:
        return self.data_dir / "rapports"

    @property
    def archive_dir(self) -> Path:
        return self.data_dir / "archives"


@lru_cache
def get_settings() -> Settings:
    return Settings()
