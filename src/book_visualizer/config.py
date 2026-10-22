from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = ""
    openai_base_url: str | None = None
    openai_model: str = "gpt-5.4-mini"
    # low | medium | high — only for reasoning models; leave empty to use the model default.
    openai_reasoning_effort: str | None = None
    llm_max_concurrency: int = 4
    llm_max_output_tokens: int = 32000

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'book_visualizer.db'}"

    # Chapters longer than this are split into parts before analysis.
    max_chapter_words: int = 6000
    max_upload_mb: int = 50

    @field_validator("openai_base_url", "openai_reasoning_effort", mode="before")
    @classmethod
    def _empty_to_none(cls, value: str | None) -> str | None:
        return value or None

    @property
    def llm_configured(self) -> bool:
        return bool(self.openai_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
