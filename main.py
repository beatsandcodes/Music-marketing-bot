"""
main.py — application entry point.

Starts two concurrent tasks:
  1. Telegram bot (long-polling)
  2. Background queue processor (auto-posts approved clips)
"""

from __future__ import annotations

import asyncio
import sys

from telegram.ext import Application

from bot.handlers import setup_handlers
from config import settings
from job_queue.manager import init_db, run_queue_processor
from utils.logger import get_logger

logger = get_logger(__name__)


async def main() -> None:
    """Initialise everything and run bot + queue processor concurrently."""

    logger.info("=" * 60)
    logger.info("Music Marketing Bot starting up")
    logger.info("Clip duration : %ds", settings.clip_segment_duration)
    logger.info("Top-N clips   : %d", settings.top_n_clips)
    logger.info("Queue poll    : %ds", settings.queue_poll_interval)
    logger.info("Whisper model : %s", settings.whisper_model_size)
    logger.info("=" * 60)

    # Initialise the SQLite queue database
    await init_db()

    # Concurrency limiter — prevents CPU/memory overload when
    # multiple users send songs simultaneously
    processing_semaphore = asyncio.Semaphore(settings.max_concurrent_jobs)
    logger.info("Concurrency   : max %d parallel jobs", settings.max_concurrent_jobs)

    # Build the Telegram application
    app = Application.builder().token(settings.telegram_bot_token).build()

    # Inject the semaphore into bot_data so handlers can access it
    app.bot_data["processing_semaphore"] = processing_semaphore
    setup_handlers(app)

    # Start the bot (initialize + start polling without blocking)
    await app.initialize()
    await app.start()
    await app.updater.start_polling(drop_pending_updates=True)

    logger.info("Bot is live — listening for messages")

    # Run the queue processor as a background task
    queue_task = asyncio.create_task(run_queue_processor())

    try:
        # Keep running until interrupted
        await asyncio.Event().wait()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Shutdown signal received")
    finally:
        # Graceful shutdown
        queue_task.cancel()
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        logger.info("Bot stopped cleanly")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
