"""Configuration management for Noremo."""

import os
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="NOREMO_",
        case_sensitive=False,
    )

    # Database
    database_url: str = Field(
        default="postgresql+asyncpg://localhost:5432/noremo",
        description="PostgreSQL connection URL",
    )

    # Monitoring
    scan_interval: int = Field(
        default=300,
        description="Interval between scans in seconds (default: 5 minutes)",
    )
    check_interval: int = Field(
        default=3600,
        description="Interval between re-checks in seconds (default: 1 hour)",
    )
    request_timeout: int = Field(
        default=30,
        description="HTTP request timeout in seconds",
    )
    max_retries: int = Field(
        default=3,
        description="Maximum retries for failed requests",
    )
    concurrent_requests: int = Field(
        default=10,
        description="Maximum concurrent HTTP requests",
    )

    # NewsAPI
    newsapi_key: Optional[str] = Field(
        default=None,
        description="NewsAPI.org API key",
    )

    # Logging
    log_dir: Path = Field(
        default=Path("logs"),
        description="Directory for log files",
    )
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR)",
    )
    log_rotation_size: str = Field(
        default="10MB",
        description="Log file rotation size",
    )
    log_retention_days: int = Field(
        default=30,
        description="Days to keep old log files",
    )

    # User agent for requests
    user_agent: str = Field(
        default="Noremo/0.1.0 (News Monitoring Bot)",
        description="User-Agent header for HTTP requests",
    )

    def get_log_path(self, name: str) -> Path:
        """Get full path for a log file."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self.log_dir / name


# Global settings instance
settings = Settings()
