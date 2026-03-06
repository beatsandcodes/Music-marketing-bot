"""
queue/manager.py — SQLite-backed async content queue.

Stores approved clips with their target platforms, tracks posting
status, and provides a background processor that auto-posts pending
items on a configurable interval.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# ── SQL schema ───────────────────────────────────────────────────────────────
_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS content_queue (
    id          TEXT PRIMARY KEY,
    clip_path   TEXT NOT NULL,
    srt_path    TEXT,
    transcript  TEXT,
    platforms   TEXT NOT NULL,          -- comma-separated: "instagram,youtube"
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | posted | failed
    retry_count INTEGER NOT NULL DEFAULT 0,       -- incremented on each failure
    created_at  TEXT NOT NULL,
    posted_at   TEXT
);
"""


async def init_db() -> None:
    """Create the queue table if it doesn't exist."""
    async with aiosqlite.connect(str(settings.db_path)) as db:
        await db.execute(_CREATE_TABLE)
        await db.commit()
    logger.info("Queue database initialised: %s", settings.db_path)


async def enqueue(
    clip_path: str | Path,
    platforms: list[str],
    srt_path: str | Path | None = None,
    transcript: str = "",
) -> str:
    """
    Add an approved clip to the posting queue.

    Returns the generated queue item ID.
    """
    item_id = uuid.uuid4().hex[:12]
    now = datetime.now(timezone.utc).isoformat()

    async with aiosqlite.connect(str(settings.db_path)) as db:
        await db.execute(
            """
            INSERT INTO content_queue
                (id, clip_path, srt_path, transcript, platforms, status, created_at)
            VALUES (?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                item_id,
                str(clip_path),
                str(srt_path) if srt_path else None,
                transcript,
                ",".join(platforms),
                now,
            ),
        )
        await db.commit()

    logger.info("Enqueued clip %s → platforms=%s", item_id, platforms)
    return item_id


async def get_pending() -> list[dict]:
    """Fetch all pending items from the queue."""
    async with aiosqlite.connect(str(settings.db_path)) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM content_queue WHERE status = 'pending' ORDER BY created_at"
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def mark_posted(item_id: str) -> None:
    """Mark an item as successfully posted."""
    now = datetime.now(timezone.utc).isoformat()
    async with aiosqlite.connect(str(settings.db_path)) as db:
        await db.execute(
            "UPDATE content_queue SET status = 'posted', posted_at = ? WHERE id = ?",
            (now, item_id),
        )
        await db.commit()
    logger.info("Marked %s as posted", item_id)


async def mark_failed(item_id: str) -> None:
    """Mark an item as permanently failed (exhausted all retries)."""
    async with aiosqlite.connect(str(settings.db_path)) as db:
        await db.execute(
            "UPDATE content_queue SET status = 'failed' WHERE id = ?",
            (item_id,),
        )
        await db.commit()
    logger.warning("Permanently failed: %s", item_id)


async def increment_retry(item_id: str) -> int:
    """
    Increment retry_count for an item and return the new count.
    The item stays in 'pending' status so the processor picks it up again.
    """
    async with aiosqlite.connect(str(settings.db_path)) as db:
        await db.execute(
            "UPDATE content_queue SET retry_count = retry_count + 1 WHERE id = ?",
            (item_id,),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT retry_count FROM content_queue WHERE id = ?",
            (item_id,),
        )
        row = await cursor.fetchone()
        new_count = row[0] if row else 0
    logger.warning("Retry %d for %s", new_count, item_id)
    return new_count


async def get_queue_stats() -> dict:
    """Return counts by status for the /status command."""
    async with aiosqlite.connect(str(settings.db_path)) as db:
        cursor = await db.execute(
            "SELECT status, COUNT(*) FROM content_queue GROUP BY status"
        )
        rows = await cursor.fetchall()
        return {row[0]: row[1] for row in rows}


# ── Background queue processor ───────────────────────────────────────────────

async def run_queue_processor() -> None:
    """
    Long-running background task that polls for pending items
    and posts them to their target platforms.

    Runs forever — designed to be started with asyncio.create_task().
    """
    # Import posting modules here to avoid circular imports
    from posting.instagram import upload_to_instagram
    from posting.youtube import upload_to_youtube

    logger.info("Queue processor started (poll interval: %ds)", settings.queue_poll_interval)

    while True:
        try:
            pending = await get_pending()

            for item in pending:
                platforms = item["platforms"].split(",")
                clip_path = item["clip_path"]
                transcript = item.get("transcript", "")
                item_id = item["id"]

                logger.info("Processing queue item %s → %s", item_id, platforms)
                success = True

                if "instagram" in platforms:
                    try:
                        await upload_to_instagram(
                            video_path=clip_path,
                            caption=transcript[:2200] if transcript else "🎵",
                        )
                    except Exception as e:
                        logger.error("Instagram upload failed for %s: %s", item_id, e)
                        success = False

                if "youtube" in platforms:
                    try:
                        await upload_to_youtube(
                            video_path=clip_path,
                            title=transcript[:100] if transcript else "New Music",
                            description=transcript or "Check out this track!",
                        )
                    except Exception as e:
                        logger.error("YouTube upload failed for %s: %s", item_id, e)
                        success = False

                if success:
                    await mark_posted(item_id)
                else:
                    # Retry logic — increment count, permanently fail if exhausted
                    new_count = await increment_retry(item_id)
                    if new_count >= settings.max_retry_count:
                        await mark_failed(item_id)
                        logger.error(
                            "Item %s permanently failed after %d retries",
                            item_id, new_count,
                        )

        except Exception as e:
            logger.error("Queue processor error: %s", e, exc_info=True)

        await asyncio.sleep(settings.queue_poll_interval)
