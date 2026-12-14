from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"

DEFAULT_SECRET_KEY = "dev-insecure-secret-key-change-me"
MIN_SECRET_KEY_LENGTH = 32
LOCALHOST_ORIGIN_REGEX = r"https?://(localhost|127\.0\.0\.1)(:\d+)?"


class Settings(BaseSettings):
    # Konfigurasi aplikasi
    APP_NAME: str = "DietMate AI Backend"
    APP_VERSION: str = "0.1.0"

    # Database
    DATABASE_URL: str | None = None
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_NAME: str = "dietmate_db"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "password"
    DB_CONNECT_TIMEOUT: int = Field(default=10, ge=1, le=60)

    # "production" mengaktifkan pemeriksaan keamanan saat startup
    ENVIRONMENT: Literal["development", "production"] = "development"

    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    # Auth
    SECRET_KEY: str = DEFAULT_SECRET_KEY
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24

    CORS_ORIGINS: Annotated[list[str], NoDecode] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    CORS_ORIGIN_REGEX: str | None = None

    # Standar BMI
    BMI_STANDARD: Literal["kemenkes", "who"] = "kemenkes"

    # Parameter validasi meal plan
    NUTRITION_TOLERANCE_PCT: float = 10.0
    MAX_RECIPE_REPEATS: int = 2

    # Toleransi makro harian (protein/karbohidrat/lemak)
    MACRO_TOLERANCE_PCT: float = 20.0

    # RAG
    GOOGLE_API_KEY: str | None = None
    LLM_MODEL: str = "gemini-3.5-flash-lite"
    LLM_BASE_URL: str | None = None
    LLM_TIMEOUT_SECONDS: float = Field(default=120.0, gt=0)
    EMBEDDING_MODEL: str = "gemini-embedding-001"
    CHROMA_PATH: str = "chroma_db"
    RETRIEVAL_K: int = Field(default=20, ge=1, le=50)
    MAX_GENERATION_ATTEMPTS: int = Field(default=3, ge=1, le=5)

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value):
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                import json

                value = json.loads(text)
            else:
                value = text.split(",")
        return [str(origin).strip().rstrip("/") for origin in value if str(origin).strip()]

    @model_validator(mode="after")
    def _check_production(self):
        # Pemeriksaan keamanan production
        if self.ENVIRONMENT != "production":
            return self
        problems = []
        if self.SECRET_KEY == DEFAULT_SECRET_KEY or len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
            problems.append(
                f"SECRET_KEY harus diisi string acak minimal {MIN_SECRET_KEY_LENGTH} karakter "
                '(python -c "import secrets;print(secrets.token_hex(32))")'
            )
        if not self.DATABASE_URL:
            problems.append("DATABASE_URL harus diisi (koneksi database produksi)")
        if not self.GOOGLE_API_KEY:
            problems.append("GOOGLE_API_KEY harus diisi (Gemini untuk embedding dan pembuatan meal plan)")
        if not self.CORS_ORIGINS and not self.CORS_ORIGIN_REGEX:
            problems.append("CORS_ORIGINS harus berisi domain frontend (mis. https://dietmate.vercel.app)")
        if any(origin == "*" for origin in self.CORS_ORIGINS):
            problems.append('CORS_ORIGINS tidak boleh "*" karena backend memakai header Authorization')
        if problems:
            raise ValueError("Konfigurasi production tidak aman: " + "; ".join(problems))
        return self

    @property
    def effective_cors_origin_regex(self) -> str | None:
        if self.CORS_ORIGIN_REGEX:
            return self.CORS_ORIGIN_REGEX
        return LOCALHOST_ORIGIN_REGEX if self.ENVIRONMENT == "development" else None

    @property
    def effective_database_url(self) -> str:
        """Mengembalikan URL koneksi database aktif untuk SQLAlchemy."""
        if self.DATABASE_URL:
            url = self.DATABASE_URL.strip()
            if url.startswith("postgres://"):
                url = "postgresql://" + url[len("postgres://"):]
            return url
        return (
            f"postgresql+psycopg2://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )


settings = Settings()

