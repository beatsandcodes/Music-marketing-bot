"""
bot/handlers.py — Telegram command and callback handlers.

Orchestrates the full pipeline:
  1. User sends audio file → download → analyse → score → generate clips
  2. Bot sends each clip back with approval inline buttons
  3. User taps a button → clip enters the content queue with target platforms
"""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

from telegram import Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from audio.analyzer import analyze_audio
from audio.clip_generator import generate_clip
from audio.scorer import score_segments
from ai.caption_generator import generate_captions  # NEW
from config import settings
from job_queue.manager import enqueue, get_queue_stats
from utils.logger import get_logger

from .keyboards import build_approval_keyboard

logger = get_logger(__name__)

# ── Temporary in-memory store for clip metadata (clip_id → info dict) ────────
_clip_store: dict[str, dict] = {}


# ── Command handlers ────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start — welcome message with usage instructions."""
    text = (
        "🎵 *Music Marketing Bot*\n\n"
        "Send me an audio file (MP3, WAV, OGG) and I'll:\n"
        "1️⃣ Analyse the track for the best moments\n"
        "2️⃣ Generate short-form clips with subtitles\n"
        "3️⃣ Generate captions for social media\n"
        "4️⃣ Let you approve/reject each clip\n"
        "5️⃣ Auto-post approved clips to Instagram & YouTube\n\n"
        "Commands:\n"
        "/start  — this message\n"
        "/status — queue & posting stats"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /status — show queue length and posting stats."""
    stats = await get_queue_stats()

    pending = stats.get("pending", 0)
    posted = stats.get("posted", 0)
    failed = stats.get("failed", 0)

    text = (
        "📊 *Queue Status*\n\n"
        f"⏳ Pending: {pending}\n"
        f"✅ Posted:  {posted}\n"
        f"❌ Failed:  {failed}"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


# ── Audio file handler ──────────────────────────────────────────────────────

async def handle_audio(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Handle incoming audio/document uploads.

    Full pipeline: download → analyse → score → generate clips → captions → send for approval.
    """
    message = update.message

    if message.audio:
        file_obj = message.audio
        original_name = message.audio.file_name or "audio.mp3"
    elif message.voice:
        file_obj = message.voice
        original_name = "voice.ogg"
    elif message.document and message.document.mime_type and \
         message.document.mime_type.startswith("audio/"):
        file_obj = message.document
        original_name = message.document.file_name or "audio.mp3"
    else:
        return

    file_size_mb = (file_obj.file_size or 0) / (1024 * 1024)
    if file_size_mb > settings.max_audio_mb:
        await message.reply_text(
            f"⚠️ File too large ({file_size_mb:.1f} MB). "
            f"Max allowed: {settings.max_audio_mb} MB."
        )
        return

    semaphore: asyncio.Semaphore = ctx.bot_data["processing_semaphore"]

    if semaphore.locked():
        await message.reply_text(
            "⏳ Server is busy processing other tracks. "
            "Your request is queued — please wait..."
        )

    await message.reply_text("🎧 Received! Analysing your track...")

    async with semaphore:
        try:
            tg_file = await file_obj.get_file()
            ext = Path(original_name).suffix or ".mp3"
            local_path = settings.upload_dir / f"{uuid.uuid4().hex}{ext}"

            await tg_file.download_to_drive(str(local_path))

            logger.info("Downloaded audio: %s → %s", original_name, local_path)

            await message.reply_text("🔍 Extracting audio features...")
            features = await analyze_audio(local_path)

            await message.reply_text(
                f"📐 Scoring {features.duration:.0f}s track "
                f"(tempo: {features.tempo:.0f} BPM)..."
            )

            segments = score_segments(features)

            if not segments:
                await message.reply_text("⚠️ Couldn't find good clip candidates.")
                return

            await message.reply_text(
                f"🎬 Generating {len(segments)} clip(s) with subtitles...\n"
                "This may take a minute."
            )

            for i, seg in enumerate(segments, 1):

                clip_result = await generate_clip(
                    audio_path=local_path,
                    start=seg.start,
                    end=seg.end,
                )

                # ── Generate AI captions ───────────────────────────────
                captions = await generate_captions(clip_result.transcript)

                clip_id = uuid.uuid4().hex[:10]

                _clip_store[clip_id] = {
                    "clip_path": str(clip_result.clip_path),
                    "srt_path": str(clip_result.subtitle_path),
                    "transcript": clip_result.transcript,
                    "score": seg.score,
                    "captions": captions,
                }

                caption = (
                    f"🎵 *Clip {i}/{len(segments)}*\n"
                    f"⏱ {seg.start:.1f}s – {seg.end:.1f}s\n"
                    f"📊 Score: {seg.score:.4f}\n\n"
                    f"*Instagram Caption:*\n"
                    f"{captions.instagram_caption}\n\n"
                    f"*YouTube Title:*\n"
                    f"{captions.youtube_title}\n\n"
                    f"_{clip_result.transcript[:120]}_"
                )

                with open(clip_result.clip_path, "rb") as video_file:
                    await message.reply_video(
                        video=video_file,
                        caption=caption,
                        parse_mode="Markdown",
                        reply_markup=build_approval_keyboard(clip_id),
                    )

            await message.reply_text(
                "✅ All clips sent! Captions generated automatically.\n"
                "Tap buttons to approve or reject."
            )

        except Exception as e:
            logger.error("Pipeline error: %s", e, exc_info=True)
            await message.reply_text(f"❗ Error processing audio: {e}")


# ── Callback query handler ─────────────────────────────────────────────────

async def handle_callback(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:

    query = update.callback_query
    await query.answer()

    data = query.data

    if ":" not in data:
        return

    action, clip_id = data.split(":", 1)

    clip_info = _clip_store.get(clip_id)

    if not clip_info:
        await query.edit_message_caption(
            "⚠️ Clip data expired. Please resend the audio."
        )
        return

    if action == "reject":
        await query.edit_message_caption("❌ Clip rejected.")
        _clip_store.pop(clip_id, None)
        return

    platform_map = {
        "approve_all": ["instagram", "youtube"],
        "approve_ig": ["instagram"],
        "approve_yt": ["youtube"],
    }

    platforms = platform_map.get(action, [])

    if not platforms:
        return

    item_id = await enqueue(
        clip_path=clip_info["clip_path"],
        platforms=platforms,
        srt_path=clip_info.get("srt_path"),
        transcript=clip_info.get("transcript", ""),
        captions=clip_info.get("captions"),  # NEW
    )

    platform_labels = " + ".join(p.title() for p in platforms)

    await query.edit_message_caption(
        f"✅ Approved for *{platform_labels}*\n"
        f"📤 Queued as `{item_id}`",
        parse_mode="Markdown",
    )

    _clip_store.pop(clip_id, None)


# ── Application setup ─────────────────────────────────────────────────────

def setup_handlers(app: Application) -> None:

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("status", cmd_status))

    app.add_handler(
        MessageHandler(
            filters.AUDIO | filters.VOICE | filters.Document.AUDIO,
            handle_audio,
        )
    )

    app.add_handler(CallbackQueryHandler(handle_callback))

    logger.info("Telegram handlers registered")