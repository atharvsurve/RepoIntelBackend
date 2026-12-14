"""Standard library logging configuration for RepoIntel."""

from __future__ import annotations

import logging
import sys

DEFAULT_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DEFAULT_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def configure_logging(level: str = "INFO") -> logging.Logger:
    """Configure root package logging and return the ``repointel`` logger."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    package_logger = logging.getLogger("app")
    package_logger.setLevel(numeric_level)

    if not package_logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter(DEFAULT_LOG_FORMAT, datefmt=DEFAULT_DATE_FORMAT))
        package_logger.addHandler(handler)
    else:
        for handler in package_logger.handlers:
            handler.setLevel(numeric_level)

    package_logger.propagate = False
    return package_logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the ``app`` namespace."""
    if name.startswith("app"):
        return logging.getLogger(name)
    return logging.getLogger(f"app.{name}")
