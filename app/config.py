from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # LLM settings
    llm_provider: Literal["deepseek", "gemini", "openai", "mock"] = "deepseek"
    deepseek_api_key: str = ""
    deepseek_model: str = "deepseek-chat"
    deepseek_base_url: str = "https://api.deepseek.com"

    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = ""

    # Embedding settings
    embedding_provider: Literal["local", "gemini", "openai", "mock"] = "local"
    embedding_model: str = "local-hybrid-768"
    embedding_dim: int = 768

    # LLM-as-a-Judge settings (separate model to reduce self-preference bias, temperature=0)
    judge_provider: Literal["auto", "deepseek", "gemini", "openai", "mock"] = "auto"
    judge_model: str = "deepseek-reasoner"

    use_mock_llm: bool = False

    # Storage / Retrieval settings
    storage_backend: Literal["pgvector", "sqlite"] = "pgvector"
    database_url: str = "postgresql://postgres:postgres@localhost:5432/cv_tailor"
    sqlite_path: str = "./data/cv_tailor.db"

    # Retrieval & Pipeline tuning
    retrieval_top_k: int = 5
    rrf_k: int = 60
    max_retries: int = 3

    # Server & CORS
    api_host: str = "127.0.0.1"
    api_port: int = 8001
    api_base_url: str = "http://127.0.0.1:8001"
    frontend_url: str = "http://localhost:5173"
    cors_origins: str = ""
    cookie_secure: bool = False

    # Authentication & Admin
    jwt_secret_key: str = "change-this-dev-jwt-secret-key-please"
    jwt_expire_hours: int = 168  # 7 days
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8001/api/auth/google/callback"
    admin_emails: str = ""

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def is_https_production(self) -> bool:
        return self.cookie_secure or self.frontend_url.strip().lower().startswith("https://")

    @property
    def allowed_origins_list(self) -> list[str]:
        base = [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
        if self.frontend_url.strip():
            base.append(self.frontend_url.strip().rstrip("/"))
        for item in self.cors_origins.split(","):
            cleaned = item.strip().rstrip("/")
            if cleaned:
                base.append(cleaned)
        return list(dict.fromkeys(base))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
