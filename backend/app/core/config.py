from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "Synaphex API"
    ENVIRONMENT: str = "development"
    DATABASE_URL: str = ""
    CORS_ORIGINS: str = "http://localhost:5173"
    JWT_SECRET_KEY: str = "change-this-to-a-long-random-secret-key"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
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
    MAX_UPLOAD_SIZE_BYTES: int = 5 * 1024 * 1024 * 1024

    @property
    def cors_origins_list(self) -> list[str]:
        """Return cleaned list of allowed CORS origin URLs."""
        return [
            origin.strip()
            for origin in self.CORS_ORIGINS.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    """Return a cached application settings instance."""
    return Settings()


settings = get_settings()
