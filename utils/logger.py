"""
utils/logger.py — structured logging setup for the entire application.

Usage:
    from utils.logger import get_logger
    logger = get_logger(__name__)
    logger.info("Pipeline started", extra={"song": "track.mp3"})
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

# Log file lives alongside the project root
_LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
_LOG_DIR.mkdir(exist_ok=True)
_LOG_FILE = _LOG_DIR / "app.log"

# ── Formatter ────────────────────────────────────────────────────────────────
_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FMT = "%Y-%m-%d %H:%M:%S"
_formatter = logging.Formatter(_FORMAT, datefmt=_DATE_FMT)

# ── Handlers (created once) ─────────────────────────────────────────────────
_console_handler = logging.StreamHandler(sys.stdout)
_console_handler.setFormatter(_formatter)
_console_handler.setLevel(logging.INFO)

_file_handler = logging.FileHandler(_LOG_FILE, encoding="utf-8")
_file_handler.setFormatter(_formatter)
_file_handler.setLevel(logging.DEBUG)

# Keep track of loggers we've already configured to avoid duplicate handlers
_configured: set[str] = set()


def get_logger(name: str) -> logging.Logger:
    """Return a logger with console + file handlers attached exactly once."""
    if name in _configured:
        return logging.getLogger(name)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.addHandler(_console_handler)
    logger.addHandler(_file_handler)
    logger.propagate = False  # prevent duplicate output from root logger

    _configured.add(name)
    return logger
