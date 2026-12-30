from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_INSECURE_DEFAULT_JWT_SECRET = "change-this-to-a-long-random-secret-key"


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "Synaphex API"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    JWT_SECRET_KEY: str = _INSECURE_DEFAULT_JWT_SECRET
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    BCRYPT_ROUNDS: int = 10
    REDIS_URL: str = ""
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    LLM_PROVIDER: str = "google"
    OPENAI_COMPATIBLE_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_COMPATIBLE_API_KEY: str = ""
    OPENAI_COMPATIBLE_MODEL: str = "gpt-4o-mini"
    OPENAI_COMPATIBLE_EMBEDDING_MODEL: str = "text-embedding-3-small"
    LLM_MAX_CONCURRENCY: int = 2
    TAVILY_API_KEY: str = ""
    EXA_API_KEY: str = ""
    RESEARCH_HTTP_TIMEOUT_SECONDS: float = 12.0
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_REQUESTS_PER_MINUTE: int = 180
    MAX_UPLOAD_SIZE_MB: int = 1024
    MAX_UPLOAD_SIZE_BYTES: int = 1024 * 1024 * 1024  # 1 GB streaming limit

    @property
    def cors_origins_list(self) -> list[str]:
        """Return cleaned list of allowed CORS origin URLs."""
        return [
            origin.strip()
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]

    def validate_security_settings(self) -> None:
        """Fail fast on startup in non-development environments if JWT_SECRET_KEY is insecure."""
        env = self.ENVIRONMENT.strip().lower()
        if env in {"development", "dev", "local", "test", "testing"}:
            return
        secret = self.JWT_SECRET_KEY.strip()
        if not secret or secret == _INSECURE_DEFAULT_JWT_SECRET or len(secret) < 32:
            raise RuntimeError(
                "Insecure JWT_SECRET_KEY detected in non-development environment. "
                "Set a strong random secret (>= 32 characters) in backend/.env."
            )


@lru_cache
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()


settings = get_settings()
