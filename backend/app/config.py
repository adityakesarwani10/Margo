from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"
    groq_vision_model: str = "qwen/qwen3.8-27b"  # reads scanned pages
    max_ocr_pages: int = 100  # per PDF
    cors_origins: str = "https://margo-aiagent.vercel.app,http://localhost:5173"

    mongodb_uri: str = ""
    mongodb_db: str = "margo"
    jwt_secret: str = ""
    jwt_expire_days: int = 7

    max_file_mb: int = 25
    max_files_per_session: int = 10

    chunk_chars: int = 1200
    chunk_overlap: int = 200
    top_k: int = 6

    # How much document text one LLM call may receive (characters, roughly 4 chars per token).
    # Kept modest so it fits Groq's free-tier tokens-per-minute limits.
    context_char_budget: int = 9000
    summary_group_chars: int = 10000
    summary_max_groups: int = 12

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
