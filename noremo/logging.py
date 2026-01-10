"""Logging configuration for Noremo - dual output to CLI and files."""

import json
import logging
import sys
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from rich.console import Console
from rich.logging import RichHandler
from rich.theme import Theme

from noremo.config import settings

# Custom theme for console output
NOREMO_THEME = Theme({
    "info": "cyan",
    "warning": "yellow",
    "error": "red bold",
    "success": "green",
    "removal": "red bold on white",
    "scan": "blue",
    "article": "magenta",
})

# Global console instance
console = Console(theme=NOREMO_THEME)


class RemovalFileHandler(RotatingFileHandler):
    """Handler specifically for removal events - writes to removals.log."""

    def emit(self, record: logging.LogRecord) -> None:
        """Only emit records tagged as removal events."""
        if getattr(record, "removal_event", False):
            super().emit(record)


class JSONRemovalHandler(RotatingFileHandler):
    """Handler that writes removal events as JSON lines."""

    def emit(self, record: logging.LogRecord) -> None:
        """Write removal events as JSON."""
        if not getattr(record, "removal_event", False):
            return

        removal_data = getattr(record, "removal_data", None)
        if removal_data:
            try:
                json_line = json.dumps(removal_data, default=str) + "\n"
                stream = self.stream
                stream.write(json_line)
                self.flush()
            except Exception:
                self.handleError(record)


class SuppressionFileHandler(RotatingFileHandler):
    """Handler specifically for suppression events - writes to suppressed.log."""

    def emit(self, record: logging.LogRecord) -> None:
        """Only emit records tagged as suppression events."""
        if getattr(record, "suppression_event", False):
            super().emit(record)


class JSONSuppressionHandler(RotatingFileHandler):
    """Handler that writes suppression events as JSON lines."""

    def emit(self, record: logging.LogRecord) -> None:
        """Write suppression events as JSON."""
        if not getattr(record, "suppression_event", False):
            return

        suppression_data = getattr(record, "suppression_data", None)
        if suppression_data:
            try:
                json_line = json.dumps(suppression_data, default=str) + "\n"
                stream = self.stream
                stream.write(json_line)
                self.flush()
            except Exception:
                self.handleError(record)


class AlertFileHandler(RotatingFileHandler):
    """Handler specifically for alert events - writes to alerts.log."""

    def emit(self, record: logging.LogRecord) -> None:
        """Only emit records tagged as alert events."""
        if getattr(record, "alert_event", False):
            super().emit(record)


class JSONAlertHandler(RotatingFileHandler):
    """Handler that writes alert events as JSON lines."""

    def emit(self, record: logging.LogRecord) -> None:
        """Write alert events as JSON."""
        if not getattr(record, "alert_event", False):
            return

        alert_data = getattr(record, "alert_data", None)
        if alert_data:
            try:
                json_line = json.dumps(alert_data, default=str) + "\n"
                stream = self.stream
                stream.write(json_line)
                self.flush()
            except Exception:
                self.handleError(record)


class NoremoFormatter(logging.Formatter):
    """Custom formatter for Noremo log files."""

    def format(self, record: logging.LogRecord) -> str:
        # Format timestamp
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        # Get level name
        level = record.levelname

        # Check for special event types
        if getattr(record, "removal_event", False):
            level = "REMOVAL"
        elif getattr(record, "suppression_event", False):
            level = "SUPPRESSION"
        elif getattr(record, "alert_event", False):
            level = "ALERT"
        elif getattr(record, "scan_event", False):
            level = "SCAN"
        elif getattr(record, "check_event", False):
            level = "CHECK"

        # Build message
        message = record.getMessage()

        # Add extra context if present
        if hasattr(record, "url"):
            message += f"\n  URL: {record.url}"
        if hasattr(record, "source"):
            message += f"\n  Source: {record.source}"
        if hasattr(record, "removal_type"):
            message += f"\n  Type: {record.removal_type}"

        return f"{timestamp} [{level}] {message}"


def setup_logging(
    log_dir: Optional[Path] = None,
    log_level: Optional[str] = None,
    verbose: bool = False,
) -> logging.Logger:
    """Set up logging with dual output (CLI + files).

    Args:
        log_dir: Directory for log files
        log_level: Logging level
        verbose: Enable verbose output

    Returns:
        Configured logger
    """
    log_dir = log_dir or settings.log_dir
    log_level = log_level or settings.log_level
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    # Get the root logger for noremo
    logger = logging.getLogger("noremo")
    logger.setLevel(logging.DEBUG if verbose else getattr(logging, log_level.upper()))

    # Clear existing handlers
    logger.handlers.clear()

    # Console handler using Rich
    console_handler = RichHandler(
        console=console,
        show_time=True,
        show_path=False,
        markup=True,
        rich_tracebacks=True,
    )
    console_handler.setLevel(logging.INFO)
    logger.addHandler(console_handler)

    # Main log file handler
    main_log_path = log_dir / "noremo.log"
    main_handler = RotatingFileHandler(
        main_log_path,
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=5,
    )
    main_handler.setFormatter(NoremoFormatter())
    main_handler.setLevel(logging.DEBUG)
    logger.addHandler(main_handler)

    # Removals log file handler (human-readable)
    removals_log_path = log_dir / "removals.log"
    removals_handler = RemovalFileHandler(
        removals_log_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    removals_handler.setFormatter(NoremoFormatter())
    removals_handler.setLevel(logging.INFO)
    logger.addHandler(removals_handler)

    # JSON removals handler (machine-readable)
    json_log_path = log_dir / "removals.json"
    json_handler = JSONRemovalHandler(
        json_log_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    json_handler.setLevel(logging.INFO)
    logger.addHandler(json_handler)

    # Suppressed log file handler (human-readable)
    suppressed_log_path = log_dir / "suppressed.log"
    suppressed_handler = SuppressionFileHandler(
        suppressed_log_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    suppressed_handler.setFormatter(NoremoFormatter())
    suppressed_handler.setLevel(logging.INFO)
    logger.addHandler(suppressed_handler)

    # JSON suppressed handler (machine-readable)
    json_suppressed_path = log_dir / "suppressed.json"
    json_suppressed_handler = JSONSuppressionHandler(
        json_suppressed_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    json_suppressed_handler.setLevel(logging.INFO)
    logger.addHandler(json_suppressed_handler)

    # Alerts log file handler (human-readable)
    alerts_log_path = log_dir / "alerts.log"
    alerts_handler = AlertFileHandler(
        alerts_log_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    alerts_handler.setFormatter(NoremoFormatter())
    alerts_handler.setLevel(logging.INFO)
    logger.addHandler(alerts_handler)

    # JSON alerts handler (machine-readable)
    json_alerts_path = log_dir / "alerts.json"
    json_alerts_handler = JSONAlertHandler(
        json_alerts_path,
        maxBytes=10 * 1024 * 1024,
        backupCount=10,
    )
    json_alerts_handler.setLevel(logging.INFO)
    logger.addHandler(json_alerts_handler)

    # Error log handler
    error_log_path = log_dir / "errors.log"
    error_handler = RotatingFileHandler(
        error_log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
    )
    error_handler.setFormatter(NoremoFormatter())
    error_handler.setLevel(logging.ERROR)
    logger.addHandler(error_handler)

    return logger


def get_logger() -> logging.Logger:
    """Get the Noremo logger."""
    return logging.getLogger("noremo")


def log_removal(
    article_title: str,
    article_url: str,
    source_name: str,
    removal_type: str,
    first_seen: datetime,
    last_seen: datetime,
    notes: Optional[str] = None,
) -> None:
    """Log a removal event to all outputs.

    This logs to:
    - Console (with rich formatting)
    - noremo.log (main log)
    - removals.log (human-readable removal log)
    - removals.json (machine-readable JSON lines)
    """
    logger = get_logger()

    # Create log record with extra data
    removal_data = {
        "event": "removal",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "article": {
            "title": article_title,
            "url": article_url,
        },
        "source": source_name,
        "removal_type": removal_type,
        "first_seen": first_seen.isoformat() if first_seen else None,
        "last_seen": last_seen.isoformat() if last_seen else None,
        "notes": notes,
    }

    # Log message
    message = f'Article removed: "{article_title}"'

    # Create a custom log record
    logger.warning(
        message,
        extra={
            "removal_event": True,
            "removal_data": removal_data,
            "url": article_url,
            "source": source_name,
            "removal_type": removal_type,
        },
    )


def log_scan_complete(
    source_name: str,
    articles_found: int,
    new_articles: int,
    duration_seconds: float,
) -> None:
    """Log scan completion."""
    logger = get_logger()
    logger.info(
        f"Scan complete: {source_name} - {articles_found} articles found, {new_articles} new ({duration_seconds:.1f}s)",
        extra={"scan_event": True},
    )


def log_check_complete(
    articles_checked: int,
    removals_found: int,
    duration_seconds: float,
) -> None:
    """Log check completion."""
    logger = get_logger()
    logger.info(
        f"Check complete: {articles_checked} articles checked, {removals_found} removals found ({duration_seconds:.1f}s)",
        extra={"check_event": True},
    )


def log_suppression(
    article_title: str,
    article_url: str,
    article_excerpt: Optional[str],
    legitimacy_rating: int,
    suppression_likelihood: int,
    source_count: int,
    indicators: list[str],
    notes: Optional[str] = None,
) -> None:
    """Log a suppression detection event.

    This logs to:
    - Console (with rich formatting)
    - noremo.log (main log)
    - suppressed.log (human-readable suppression log)
    - suppressed.json (machine-readable JSON lines)
    """
    logger = get_logger()

    # Create log record with extra data
    suppression_data = {
        "event": "suppression",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "article": {
            "title": article_title,
            "url": article_url,
            "excerpt": article_excerpt,
        },
        "legitimacy_rating": legitimacy_rating,
        "suppression_likelihood": suppression_likelihood,
        "source_count": source_count,
        "indicators": indicators,
        "notes": notes,
    }

    # Log message
    message = f'Potential suppression: "{article_title}" (legit: {legitimacy_rating}/10, supp: {suppression_likelihood}/10)'

    # Create a custom log record
    logger.warning(
        message,
        extra={
            "suppression_event": True,
            "suppression_data": suppression_data,
            "url": article_url,
        },
    )


def log_alert(
    alert_type: str,
    channel: str,
    article_title: str,
    article_url: str,
    success: bool,
    error: Optional[str] = None,
    extra_data: Optional[dict] = None,
) -> None:
    """Log an alert event to all outputs.

    This logs to:
    - Console (with rich formatting)
    - noremo.log (main log)
    - alerts.log (human-readable alert log)
    - alerts.json (machine-readable JSON lines)
    """
    logger = get_logger()

    # Create log record with extra data
    alert_data = {
        "event": "alert",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "alert_type": alert_type,
        "channel": channel,
        "article": {
            "title": article_title,
            "url": article_url,
        },
        "success": success,
        "error": error,
    }

    if extra_data:
        alert_data.update(extra_data)

    # Log message
    status = "sent" if success else f"failed: {error}"
    message = f'Alert {status} via {channel}: "{article_title[:50]}"'

    # Create a custom log record
    log_level = logging.INFO if success else logging.WARNING
    logger.log(
        log_level,
        message,
        extra={
            "alert_event": True,
            "alert_data": alert_data,
            "url": article_url,
            "channel": channel,
        },
    )
