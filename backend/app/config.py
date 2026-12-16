import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[1]
RENDER_HOST = "codemind-backend-c581.onrender.com"
VERCEL_ORIGIN = "https://code-mind-eosin.vercel.app"


def _storage_key(directory: Path) -> SecretStr:
    """Bootstrap a private key on the single-worker Render service only."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / ".personal-key"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return SecretStr(path.read_text(encoding="ascii").strip())
    value = secrets.token_hex(32)
    with os.fdopen(fd, "w", encoding="ascii") as handle:
        handle.write(value)
    return SecretStr(value)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / ".env",
        extra="ignore",
        hide_input_in_errors=True,
        str_strip_whitespace=True,
    )

    app_name: str = "CodeMind"
    render_external_hostname: str = ""
    app_env: Literal["development", "production"] = "development"
    workspace_token: SecretStr = SecretStr("")
    access_mode: Literal["shared", "invites", "self_service"] = "shared"
    google_client_id: str = Field(
        "", pattern=r"^([a-zA-Z0-9_-]+\.apps\.googleusercontent\.com)?$"
    )
    key_encryption_secret: SecretStr = SecretStr("")
    max_personal_accounts: int = Field(500, ge=1, le=100000)
    google_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    gemini_embedding_model: str = Field("gemini-embedding-001", pattern=r"^[\w.-]+$")
    gemini_chat_model: str = Field("gemini-3.8-flash", pattern=r"^[\w.-]+$")
    vector_store_path: Path = BASE_DIR / "storage" / "faiss"
    max_upload_size_mb: int = Field(50, ge=1, le=100)
    max_upload_chunks: int = Field(1000, ge=1, le=5000)
    max_index_chunks: int = Field(10000, ge=1, le=50000)
    chunk_size: int = Field(1200, ge=100, le=4000)
    chunk_overlap: int = Field(200, ge=0)
    retrieval_k: int = Field(5, ge=1, le=10)
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @property
    def parsed_cors_origins(self) -> list[str]:
        return [
            s.strip().rstrip("/") for s in self.cors_origins.split(",") if s.strip()
        ]

    @property
    def google_genai_api_key(self) -> str:
        for secret in (self.google_api_key, self.gemini_api_key):
            value = secret.get_secret_value().strip()
            if value and value != "your_gemini_api_key_here":
                return value
        return ""

    @model_validator(mode="after")
    def check_settings(self):
        hosted = self.render_external_hostname == RENDER_HOST
        if hosted:
            self.app_env = "production"
            if "cors_origins" not in self.model_fields_set:
                self.cors_origins = VERCEL_ORIGIN
            if "access_mode" not in self.model_fields_set:
                self.access_mode = "self_service"
            if self.access_mode == "self_service" and not self.key_encryption_secret:
                self.key_encryption_secret = _storage_key(self.vector_store_path)
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE.")
        token = self.workspace_token.get_secret_value()
        if self.access_mode == "self_service":
            secret = self.key_encryption_secret.get_secret_value()
            if (
                len(secret) != 64
                or any(c not in "0123456789abcdef" for c in secret)
                or secret in (token, self.google_genai_api_key)
            ):
                raise ValueError(
                    "Set KEY_ENCRYPTION_SECRET to a separate random 32-byte lowercase hex value."
                )
        # The hosted self-service API can operate without an owner login.
        owner_optional = (hosted and self.access_mode == "self_service") or (
            self.app_env == "development" and self.access_mode == "shared"
        )
        if token or not owner_optional:
            if (
                len(token) < 32
                or not token.isascii()
                or not token.isprintable()
                or " " in token
            ):
                raise ValueError(
                    "Set WORKSPACE_TOKEN to at least 32 printable ASCII characters without spaces."
                )
            if token == self.google_genai_api_key:
                raise ValueError("Use a separate workspace token.")
        if self.app_env == "production" and "*" in self.parsed_cors_origins:
            raise ValueError("Set explicit CORS_ORIGINS in production.")
        return self


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.vector_store_path.mkdir(parents=True, exist_ok=True)
    return settings
