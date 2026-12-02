from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "Expert Assistant API"
    MONGODB_URI: str
    MONGODB_DB_NAME: str = "expert_assistant"
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 720
    FRONTEND_ORIGIN: str = "http://localhost:3000"
    UPLOAD_DIR: str = "uploads"
    COOKIE_SECURE: bool = False  # Set True in HTTPS production (Day 3)

    # Google Gemini (server-side only). All optional: the app starts without a key.
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_TEXT_MODEL: str = "gemini-4-hydrogen"
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-2"
    GEMINI_TIMEOUT_SECONDS: float = Field(default=60.0, gt=0, le=600)
    GEMINI_MAX_RETRIES: int = Field(default=2, ge=0, le=6)
    GEMINI_RETRY_INITIAL_DELAY_SECONDS: float = Field(default=1.0, gt=0)
    GEMINI_RETRY_MAX_DELAY_SECONDS: float = Field(default=20.0, gt=0)
    GEMINI_STORE_INTERACTIONS: bool = False
    GEMINI_DEFAULT_MAX_OUTPUT_TOKENS: int = Field(default=1024, ge=1, le=65536)
    GEMINI_EMBEDDING_DIMENSIONS: int | None = Field(default=None, ge=128, le=3072)

    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local"), env_file_encoding="utf-8"
    )

    @field_validator("GEMINI_API_KEY", mode="before")
    @classmethod
    def _blank_key_is_none(cls, value):
        # `.env.example` ships `GEMINI_API_KEY=` blank, which must mean "not configured".
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("GEMINI_EMBEDDING_DIMENSIONS", mode="before")
    @classmethod
    def _blank_dimensions_is_none(cls, value):
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def _check_gemini_retry_delays(self):
        if self.GEMINI_RETRY_INITIAL_DELAY_SECONDS > self.GEMINI_RETRY_MAX_DELAY_SECONDS:
            raise ValueError(
                "GEMINI_RETRY_INITIAL_DELAY_SECONDS must not exceed "
                "GEMINI_RETRY_MAX_DELAY_SECONDS"
            )
        return self

    @property
    def gemini_configured(self) -> bool:
        return self.GEMINI_API_KEY is not None


settings = Settings()
