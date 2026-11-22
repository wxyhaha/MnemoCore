"""Configuration settings for MnemoCore."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_prefix="MNEMOCORE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_path: Path = Path("data/mnemocore.db")
    export_dir: Path = Path("data/exports/markdown")

    host: str = "127.0.0.1"
    port: int = 8765

    embedding_provider: Literal["fastembed", "ollama", "hash"] = "fastembed"
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    embedding_dim: int = 512

    rerank_provider: Literal["noop", "fastembed", "http"] = "noop"
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    rerank_url: str = "http://127.0.0.1:8000/rerank"

    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_auto_manage: bool = True
    ollama_idle_stop_seconds: int = 180
    llm_provider: Literal["noop", "ollama"] = "noop"
    llm_model: str = "qwen2.5:3b"
    llm_keep_alive: str = "2m"

    cloud_llm_base_url: str = "https://api.deepseek.com/v1"
    cloud_llm_api_key: str = ""
    cloud_llm_model: str = "deepseek-chat"
    cloud_threshold_chars: int = 20000
    allow_cloud_for_personal: bool = False

    web_dist_dir: Path = Path("web/dist")
    admin_token: str = ""
    cors_origins: list[str] = ["*"]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
