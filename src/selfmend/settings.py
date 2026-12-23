"""Settings from the environment or a .env file."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from selfmend.logs import LogLevel


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SELFMEND_", env_file=".env", extra="ignore")

    memory: Path = Path(".selfmend")
    min_confidence: float = Field(default=0.6, ge=0, le=1)
    concurrency: int = Field(default=4, ge=1)
    delay: float = Field(default=0.5, ge=0)
    timeout: float = Field(default=20, gt=0)
    user_agent: str = "selfmend/0.1"
    log_level: LogLevel = "warning"
    json_logs: bool = False
