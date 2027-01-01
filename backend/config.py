"""Centralized environment configuration with Cloud Run safety guards."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _bool_env(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_env: str = field(default_factory=lambda: os.getenv("APP_ENV", "local_dev"))
    port: int = field(default_factory=lambda: int(os.getenv("PORT", "8080")))
    is_cloud_run: bool = field(default_factory=lambda: bool(os.getenv("K_SERVICE")))

    database_backend: str = field(default_factory=lambda: os.getenv("DATABASE_BACKEND", "local"))
    local_db_path: Path = field(
        default_factory=lambda: Path(os.getenv("LOCAL_DB_PATH", str(BASE_DIR / "data" / "company_db.json")))
    )
    backup_dir: Path = field(
        default_factory=lambda: Path(os.getenv("BACKUP_DIR", str(BASE_DIR / "data" / "backups")))
    )
    workspace_files_dir: Path = field(
        default_factory=lambda: Path(os.getenv("WORKSPACE_FILES_DIR", str(BASE_DIR / "data" / "files")))
    )

    auth_mode: str = field(default_factory=lambda: os.getenv("AUTH_MODE", "local_dev"))
    owner_uid: str = field(default_factory=lambda: os.getenv("OWNER_UID", "owner-local-001"))
    owner_email: str = field(default_factory=lambda: os.getenv("OWNER_EMAIL", "owner@local.internal"))
    owner_name: str = field(default_factory=lambda: os.getenv("OWNER_NAME", "Company Owner"))
    local_session_secret: str = field(
        default_factory=lambda: os.getenv("LOCAL_SESSION_SECRET") or secrets.token_hex(32)
    )

    google_cloud_project: str = field(default_factory=lambda: os.getenv("GOOGLE_CLOUD_PROJECT", ""))
    firestore_database_id: str = field(default_factory=lambda: os.getenv("FIRESTORE_DATABASE_ID", "ai-company-db"))
    firebase_web_api_key: str = field(default_factory=lambda: os.getenv("FIREBASE_WEB_API_KEY", ""))
    firebase_auth_domain: str = field(default_factory=lambda: os.getenv("FIREBASE_AUTH_DOMAIN", ""))

    # Server-side AI provider keys — never returned to the browser.
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    openai_api_key: str = field(default_factory=lambda: os.getenv("OPENAI_API_KEY", ""))
    anthropic_api_key: str = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""))

    default_model_provider: str = field(default_factory=lambda: os.getenv("DEFAULT_MODEL_PROVIDER", "gemini"))
    default_model_name: str = field(default_factory=lambda: os.getenv("DEFAULT_MODEL_NAME", "gemini-2.5-flash"))
    fallback_model_provider: str = field(default_factory=lambda: os.getenv("FALLBACK_MODEL_PROVIDER", "unconfigured"))
    fallback_model_name: str = field(default_factory=lambda: os.getenv("FALLBACK_MODEL_NAME", "none"))

    monthly_budget_limit_usd: float = field(
        default_factory=lambda: float(os.getenv("MONTHLY_BUDGET_LIMIT_USD", "50.0"))
    )
    daily_budget_limit_usd: float = field(
        default_factory=lambda: float(os.getenv("DAILY_BUDGET_LIMIT_USD", "5.0"))
    )
    default_approval_ttl_seconds: int = field(
        default_factory=lambda: int(os.getenv("DEFAULT_APPROVAL_TTL_SECONDS", "3600"))
    )
    enable_external_comms: bool = field(default_factory=lambda: _bool_env("ENABLE_EXTERNAL_COMMS", False))
    enable_deployments: bool = field(default_factory=lambda: _bool_env("ENABLE_DEPLOYMENTS", False))
    enable_payments: bool = field(default_factory=lambda: _bool_env("ENABLE_PAYMENTS", False))

    def validate(self) -> None:
        if self.is_cloud_run and self.auth_mode != "google":
            raise RuntimeError("SECURITY VIOLATION: AUTH_MODE=local_dev is forbidden on Cloud Run.")
        if self.database_backend not in {"local", "firestore"}:
            raise RuntimeError(f"Unsupported DATABASE_BACKEND: {self.database_backend}")
        if self.auth_mode not in {"local_dev", "google"}:
            raise RuntimeError(f"Unsupported AUTH_MODE: {self.auth_mode}")

    def provider_configured(self, provider: str) -> bool:
        p = (provider or "").strip().lower()
        if p == "gemini":
            return bool(self.gemini_api_key)
        if p == "openai":
            return bool(self.openai_api_key)
        if p == "anthropic":
            return bool(self.anthropic_api_key)
        return False

    def public_runtime_status(self) -> dict:
        """Safe non-secret runtime metadata for the Owner UI."""
        return {
            "app_env": self.app_env,
            "database_backend": self.database_backend,
            "firestore_connected": self.database_backend == "firestore" and bool(self.google_cloud_project),
            "auth_mode": self.auth_mode,
            "google_auth_configured": self.auth_mode == "google" and bool(self.firebase_auth_domain),
            "providers": {
                "gemini": {"configured": self.provider_configured("gemini"), "label": "Google Gemini"},
                "openai": {"configured": self.provider_configured("openai"), "label": "OpenAI"},
                "anthropic": {"configured": self.provider_configured("anthropic"), "label": "Anthropic Claude"},
            },
            "external_comms_enabled": self.enable_external_comms,
            "deployments_enabled": self.enable_deployments,
            "payments_enabled": self.enable_payments,
            "cloud_run_environment": self.is_cloud_run,
        }


settings = Settings()
