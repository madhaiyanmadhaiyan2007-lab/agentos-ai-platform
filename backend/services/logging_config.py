"""Structured logging configuration for AgentOS backend."""

import logging
import os
import sys

from config import get_settings
from services.security import redact_secrets


class SecretRedactingFilter(logging.Filter):
    """Ensure API keys and token-shaped secrets are scrubbed from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    redact_secrets(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: redact_secrets(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging() -> logging.Logger:
    """Configure structured console logging without exposing secrets."""
    settings = get_settings()
    level = getattr(logging, settings.log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    stream = sys.stderr if os.environ.get("AGENTOS_LOG_STREAM") == "stderr" else sys.stdout
    root_logger = logging.getLogger("agentos")
    root_logger.setLevel(level)
    if not root_logger.handlers:
        handler = logging.StreamHandler(stream)
        handler.setFormatter(formatter)
        handler.addFilter(SecretRedactingFilter())
        root_logger.addHandler(handler)
    root_logger.propagate = False
    return root_logger


logger = configure_logging()
