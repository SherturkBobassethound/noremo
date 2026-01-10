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

    # Ollama LLM Configuration
    ollama_url: str = Field(
        default="http://localhost:11434",
        description="Ollama API base URL",
    )
    ollama_model: str = Field(
        default="deepseek-r1:8b",
        description="Ollama model to use (e.g., deepseek-r1:8b, llama3.2, mistral)",
    )
    ollama_timeout: int = Field(
        default=120,
        description="Timeout for Ollama requests in seconds",
    )
    llm_max_tokens: int = Field(
        default=2000,
        description="Maximum tokens for LLM responses",
    )
    llm_temperature: float = Field(
        default=0.3,
        description="LLM temperature (lower = more deterministic)",
    )

    # NLP Configuration
    spacy_model: str = Field(
        default="en_core_web_sm",
        description="spaCy model for NER (en_core_web_sm, en_core_web_md, en_core_web_lg)",
    )

    # Sentence-Transformers Configuration
    embedding_model: str = Field(
        default="all-MiniLM-L6-v2",
        description="Sentence-transformers model for embeddings",
    )
    similarity_threshold: float = Field(
        default=0.75,
        description="Minimum cosine similarity for story correlation (0-1)",
    )

    # Alert Configuration
    alerts_enabled: bool = Field(
        default=True,
        description="Enable/disable all alerts",
    )
    desktop_notifications: bool = Field(
        default=True,
        description="Enable macOS desktop notifications",
    )
    slack_webhook_url: Optional[str] = Field(
        default=None,
        description="Slack incoming webhook URL",
    )
    discord_webhook_url: Optional[str] = Field(
        default=None,
        description="Discord webhook URL",
    )
    alert_min_suppression: int = Field(
        default=7,
        description="Minimum suppression score to trigger alerts (1-10)",
    )
    alert_min_legitimacy: int = Field(
        default=6,
        description="Minimum legitimacy score to trigger alerts (1-10)",
    )
    alert_cooldown_minutes: int = Field(
        default=60,
        description="Minimum minutes between alerts for same article",
    )

    def get_log_path(self, name: str) -> Path:
        """Get full path for a log file."""
        self.log_dir.mkdir(parents=True, exist_ok=True)
        return self.log_dir / name


# Global settings instance
settings = Settings()
