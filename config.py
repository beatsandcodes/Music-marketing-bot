"""
config.py — centralised settings loaded from environment variables.

All secrets and tunables live in a .env file (see .env.example).
Import `settings` from this module anywhere in the project.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env from project root (safe to call multiple times)
load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")


def _env(key: str, default: str | None = None, required: bool = False) -> str:
    """Read an env var, raising immediately if required and missing."""
    value = os.getenv(key, default)
    if required and not value:
        raise EnvironmentError(f"Missing required environment variable: {key}")
    return value or ""


@dataclass(frozen=True)
class Settings:
    """Immutable application-wide configuration."""

    # ── Telegram ─────────────────────────────────────────────────────────
    telegram_bot_token: str = field(
        default_factory=lambda: _env("TELEGRAM_BOT_TOKEN", required=True)
    )
    telegram_admin_chat_id: str = field(
        default_factory=lambda: _env("TELEGRAM_ADMIN_CHAT_ID", required=True)
    )

    # ── Whisper (local via faster-whisper) ────────────────────────────────
    whisper_model_size: str = field(
        default_factory=lambda: _env("WHISPER_MODEL_SIZE", "base")
    )

    # ── Instagram ────────────────────────────────────────────────────────
    instagram_access_token: str = field(
        default_factory=lambda: _env("INSTAGRAM_ACCESS_TOKEN")
    )
    instagram_business_id: str = field(
        default_factory=lambda: _env("INSTAGRAM_BUSINESS_ID")
    )

    # ── YouTube ──────────────────────────────────────────────────────────
    youtube_client_id: str = field(
        default_factory=lambda: _env("YOUTUBE_CLIENT_ID")
    )
    youtube_client_secret: str = field(
        default_factory=lambda: _env("YOUTUBE_CLIENT_SECRET")
    )
    youtube_refresh_token: str = field(
        default_factory=lambda: _env("YOUTUBE_REFRESH_TOKEN")
    )

    # ── Tunables ─────────────────────────────────────────────────────────
    # Duration (seconds) of each candidate clip
    clip_segment_duration: int = field(
        default_factory=lambda: int(_env("CLIP_SEGMENT_DURATION", "12"))
    )
    # How many top clips to present for approval
    top_n_clips: int = field(
        default_factory=lambda: int(_env("TOP_N_CLIPS", "3"))
    )
    # Seconds between queue-processor polls
    queue_poll_interval: int = field(
        default_factory=lambda: int(_env("QUEUE_POLL_INTERVAL", "60"))
    )
    # Max audio file size in MB (reject larger uploads)
    max_audio_mb: int = field(
        default_factory=lambda: int(_env("MAX_AUDIO_MB", "40"))
    )
    # Max concurrent processing jobs (semaphore limit)
    max_concurrent_jobs: int = field(
        default_factory=lambda: int(_env("MAX_CONCURRENT_JOBS", "2"))
    )
    # Max retries before marking a queue item as permanently failed
    max_retry_count: int = field(
        default_factory=lambda: int(_env("MAX_RETRY_COUNT", "3"))
    )

    # ── Paths ────────────────────────────────────────────────────────────
    base_dir: Path = field(
        default_factory=lambda: Path(__file__).resolve().parent
    )

    @property
    def upload_dir(self) -> Path:
        """Directory for incoming audio uploads."""
        d = self.base_dir / "uploads"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def clips_dir(self) -> Path:
        """Directory for generated clips."""
        d = self.base_dir / "clips"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def db_path(self) -> Path:
        """Path to the SQLite database file."""
        return self.base_dir / "content_queue.db"


# ── Singleton instance ──────────────────────────────────────────────────────
# Instantiated at import time so every module shares the same config.
settings = Settings()
