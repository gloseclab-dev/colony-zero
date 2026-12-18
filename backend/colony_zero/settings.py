"""Typed, local-first application settings."""

from functools import lru_cache
from pathlib import Path
import re
import tempfile
from uuid import uuid4
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="COLONY_",
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    mode: Literal["mock", "ollama", "groq", "gemini"] = "mock"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    frontend_port: int = Field(default=5173, ge=1, le=65535)
    database_path: Path = Field(default_factory=lambda: Path(tempfile.gettempdir()) / f"colony-{uuid4().hex}.sqlite3")
    allow_existing_database: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3:8b-instruct-q4_K_M"
    ollama_context_window: int = Field(default=4096, ge=512, le=131072)
    ollama_concurrent_requests: int = Field(default=1, ge=1, le=1)
    ollama_keep_alive: str = Field(default="5m", min_length=1, max_length=16)
    groq_model: str = Field(default="openai/gpt-oss-20b", min_length=1, max_length=128)
    groq_response_mode: Literal["json_schema", "json_object"] = "json_schema"
    groq_reasoning_effort: Literal["low", "medium", "high"] = "low"
    groq_cloud_consent: bool = False
    # Gemini is opt-in and routes only the ANALYST/MNEMOS gateway calls.
    gemini_model: str = Field(default="gemini-3.5-flash-lite", min_length=1, max_length=128)
    gemini_cloud_consent: bool = False
    # Memory disclosure is a separate opt-in from permission to call a cloud provider.
    cloud_private_memory_consent: bool = False
    cloud_collective_memory_consent: bool = False
    memory_context_max_bytes: int = Field(default=4096, ge=512, le=16384)
    memory_context_max_tokens: int = Field(default=512, ge=128, le=2048)
    memory_context_token_budget_per_mission: int = Field(default=2048, ge=128, le=8192)
    llm_timeout_seconds: float = Field(default=180.0, gt=0, le=300)
    llm_max_output_tokens: int = Field(default=512, ge=1, le=2048)
    llm_request_budget: int = Field(default=100, ge=1, le=10000)
    llm_token_budget: int = Field(default=50000, ge=1, le=10_000_000)
    llm_local_only: bool = True
    agents_config_path: Path = Path("config/agents.json")
    policy_config_path: Path = Path("config/policy.json")
    synthetic_dataset_path: Path = Path("config/datasets/synthetic_events.json")
    task_queue_capacity: int = Field(default=16, ge=1, le=64)
    task_timeout_seconds: float = Field(default=20.0, gt=0, le=60)

    @field_validator("ollama_keep_alive")
    @classmethod
    def validate_ollama_keep_alive(cls, value: str) -> str:
        if not re.fullmatch(r"(?:-1|0|[1-9][0-9]*(?:ns|us|ms|s|m|h)?)", value):
            raise ValueError("COLONY_OLLAMA_KEEP_ALIVE must be -1, 0, or a bounded duration such as 5m")
        return value

    @field_validator("host")
    @classmethod
    def require_loopback(cls, value: str) -> str:
        if value not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("COLONY_HOST must be loopback for the local-first foundation")
        return value

    @field_validator("database_path", "agents_config_path", "policy_config_path", "synthetic_dataset_path", mode="before")
    @classmethod
    def resolve_project_paths(cls, value: Path | str) -> Path:
        path = Path(value).expanduser()
        return path if path.is_absolute() else ROOT_DIR / path


@lru_cache
def get_settings() -> Settings:
    return Settings()
