"""Application settings and artifact path configuration for QuotaLens."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ARTIFACTS_DIR = REPO_ROOT / "artifacts"
DEFAULT_LOCAL_DB_PATH = REPO_ROOT / "local_dev.db"


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        protected_namespaces=("settings_",),
    )

    app_name: str = "QuotaLens Deal Risk Engine"
    app_version: str = "1.0.0"
    model_version: str = "quotalens-lgbm-v1"

    integration_mode: Literal["DRY_RUN", "LIVE"] = "DRY_RUN"

    turso_database_url: str = ""
    turso_auth_token: str = ""
    local_sqlite_path: str = str(DEFAULT_LOCAL_DB_PATH)

    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_api_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    hubspot_access_token: str = ""
    hubspot_api_base_url: str = "https://api.hubapi.com"
    discord_webhook_url: str = ""
    external_http_timeout_seconds: float = Field(default=15.0, gt=0)

    rate_limit_max_requests: int = Field(default=20, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR
    max_batch_rows: int = Field(default=500, ge=1)

    @field_validator("gemini_model", mode="before")
    @classmethod
    def _normalize_gemini_model(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "gemini-3.5-flash-lite"
        return str(value).strip()

    @field_validator("integration_mode", mode="before")
    @classmethod
    def _normalize_integration_mode(cls, value: object) -> str:
        if value is None or str(value).strip() == "":
            return "DRY_RUN"
        normalized = str(value).strip().upper()
        if normalized not in {"DRY_RUN", "LIVE"}:
            raise ValueError("INTEGRATION_MODE must be either 'DRY_RUN' or 'LIVE'")
        return normalized

    @field_validator("artifacts_dir", mode="before")
    @classmethod
    def _resolve_artifacts_dir(cls, value: object) -> Path:
        if value is None or str(value).strip() == "":
            return DEFAULT_ARTIFACTS_DIR
        path = Path(str(value))
        if not path.is_absolute():
            path = (REPO_ROOT / path).resolve()
        return path

    @property
    def is_local_sqlite(self) -> bool:
        url = self.turso_database_url.strip().lower()
        return not url or url.startswith("sqlite://") or url.startswith("file:")

    @property
    def model_trees_path(self) -> Path:
        return self.artifacts_dir / "model_trees.json"

    @property
    def calibrator_path(self) -> Path:
        return self.artifacts_dir / "calibrator.json"

    @property
    def feature_schema_path(self) -> Path:
        return self.artifacts_dir / "feature_schema.json"

    @property
    def eval_metrics_path(self) -> Path:
        return self.artifacts_dir / "eval_metrics.json"

    @property
    def active_pipeline_seed_path(self) -> Path:
        return self.artifacts_dir / "active_pipeline_seed.json"

    @property
    def parity_test_fixtures_path(self) -> Path:
        return self.artifacts_dir / "parity_test_fixtures.json"

    @property
    def sample_batch_csv_path(self) -> Path:
        return self.artifacts_dir / "sample_batch_upload.csv"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings instance."""
    return Settings()


def clear_settings_cache() -> None:
    """Clear cached settings (useful in automated tests)."""
    get_settings.cache_clear()
