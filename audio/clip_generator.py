"""
audio/clip_generator.py — cut clips and burn in subtitles.

Pipeline per clip:
  1. FFmpeg: extract audio segment
  2. faster-whisper: transcribe the segment locally
  3. Convert transcript → SRT → ASS subtitle file
  4. FFmpeg: generate waveform visualisation video with burned-in subs
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ClipResult:
    """Output of the clip generation pipeline."""
    clip_path: Path       # Path to final .mp4 clip
    subtitle_path: Path   # Path to .srt subtitle file
    duration: float       # Clip duration in seconds
    transcript: str       # Plain-text transcript


# ── Public API ───────────────────────────────────────────────────────────────

async def generate_clip(
    audio_path: str | Path,
    start: float,
    end: float,
    output_dir: str | Path | None = None,
) -> ClipResult:
    """
    Full clip pipeline: cut → transcribe → subtitle → render video.

    Parameters
    ----------
    audio_path : path to the full audio file
    start, end : segment boundaries in seconds
    output_dir : where to write outputs (defaults to settings.clips_dir)
    """
    audio_path = Path(audio_path)
    out_dir = Path(output_dir) if output_dir else settings.clips_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    duration = round(end - start, 2)
    stem = f"{audio_path.stem}_{start:.0f}s_{end:.0f}s"

    logger.info("Generating clip: %s (%.1f–%.1fs)", audio_path.name, start, end)

    # Step 1 — Extract audio segment
    segment_audio = out_dir / f"{stem}.wav"
    await _ffmpeg_extract_segment(audio_path, segment_audio, start, duration)

    # Step 2 — Transcribe with faster-whisper (local)
    transcript, word_segments = await _transcribe(segment_audio)

    # Step 3 — Write SRT subtitle file
    srt_path = out_dir / f"{stem}.srt"
    _write_srt(word_segments, srt_path)

    # Step 4 — Convert SRT → ASS for styled burn-in
    ass_path = out_dir / f"{stem}.ass"
    await _srt_to_ass(srt_path, ass_path)

    # Step 5 — Render video with waveform + burned-in subtitles
    video_path = out_dir / f"{stem}.mp4"
    await _render_video(segment_audio, ass_path, video_path, duration)

    logger.info("Clip ready: %s", video_path)

    return ClipResult(
        clip_path=video_path,
        subtitle_path=srt_path,
        duration=duration,
        transcript=transcript,
    )


# ── Internal helpers ─────────────────────────────────────────────────────────

async def _ffmpeg_extract_segment(
    input_path: Path,
    output_path: Path,
    start: float,
    duration: float,
) -> None:
    """Cut a segment from the source audio using FFmpeg."""
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start),
        "-t", str(duration),
        "-i", str(input_path),
        "-acodec", "pcm_s16le",
        "-ar", "16000",           # 16 kHz mono for Whisper compatibility
        "-ac", "1",
        str(output_path),
    ]
    await _run_subprocess(cmd, "FFmpeg segment extraction")


async def _transcribe(audio_path: Path) -> tuple[str, list[dict]]:
    """
    Transcribe audio using faster-whisper (CTranslate2).

    Returns (full_text, word_segments) where word_segments is a list of
    dicts: [{"word": "...", "start": 0.0, "end": 0.5}, ...]
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _transcribe_sync, audio_path)


def _transcribe_sync(audio_path: Path) -> tuple[str, list[dict]]:
    """Synchronous transcription (runs in thread executor)."""
    from faster_whisper import WhisperModel

    # Load model — "base" is a good speed/quality trade-off.
    # Models are cached after first download.
    model = WhisperModel(
        settings.whisper_model_size,
        device="cpu",
        compute_type="int8",
    )

    segments_iter, info = model.transcribe(
        str(audio_path),
        beam_size=5,
        word_timestamps=True,
    )

    full_text_parts: list[str] = []
    word_segments: list[dict] = []

    for segment in segments_iter:
        full_text_parts.append(segment.text.strip())
        if segment.words:
            for w in segment.words:
                word_segments.append({
                    "word": w.word.strip(),
                    "start": round(w.start, 3),
                    "end": round(w.end, 3),
                })

    full_text = " ".join(full_text_parts)
    logger.info(
        "Transcription complete — %d words, language=%s (prob=%.2f)",
        len(word_segments),
        info.language,
        info.language_probability,
    )
    return full_text, word_segments


def _write_srt(word_segments: list[dict], output_path: Path) -> None:
    """
    Write word-level timestamps as an SRT subtitle file.

    Groups words into short subtitle lines (~5 words each) for readability.
    """
    lines: list[str] = []
    group_size = 5
    idx = 1

    for i in range(0, len(word_segments), group_size):
        group = word_segments[i : i + group_size]
        if not group:
            continue

        start_ts = _format_srt_time(group[0]["start"])
        end_ts = _format_srt_time(group[-1]["end"])
        text = " ".join(w["word"] for w in group)

        lines.append(f"{idx}")
        lines.append(f"{start_ts} --> {end_ts}")
        lines.append(text)
        lines.append("")  # blank line separator
        idx += 1

    output_path.write_text("\n".join(lines), encoding="utf-8")
    logger.debug("SRT written: %s (%d cues)", output_path.name, idx - 1)


def _format_srt_time(seconds: float) -> str:
    """Convert seconds to SRT timestamp format: HH:MM:SS,mmm"""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


async def _srt_to_ass(srt_path: Path, ass_path: Path) -> None:
    """Convert SRT → ASS using FFmpeg for styled subtitle burn-in."""
    cmd = [
        "ffmpeg", "-y",
        "-i", str(srt_path),
        str(ass_path),
    ]
    await _run_subprocess(cmd, "SRT → ASS conversion")


async def _render_video(
    audio_path: Path,
    ass_path: Path,
    output_path: Path,
    duration: float,
) -> None:
    """
    Render a vertical (9:16) video with:
      - Dark background
      - Audio waveform visualisation
      - Burned-in styled subtitles

    Output is optimised for Instagram Reels / YouTube Shorts (1080×1920).
    """
    # Build the FFmpeg filtergraph:
    #   1. showwaves — oscilloscope-style waveform
    #   2. subtitles — burn in ASS file
    # Using the escaped ASS path for the subtitle filter
    ass_escaped = str(ass_path).replace("\\", "/").replace(":", "\\:")

    filter_complex = (
        f"[0:a]showwaves=s=1080x400:mode=cline:rate=30:colors=0x00DDFF[wave];"
        f"color=c=0x0a0a0a:s=1080x1920:d={duration}[bg];"
        f"[bg][wave]overlay=(W-w)/2:(H-h)/2[v];"
        f"[v]subtitles='{ass_escaped}':force_style="
        f"'Fontname=Arial,Fontsize=22,PrimaryColour=&H00FFFFFF,"
        f"OutlineColour=&H00000000,Outline=2,Shadow=1,"
        f"Alignment=2,MarginV=120'[out]"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", str(audio_path),
        "-filter_complex", filter_complex,
        "-map", "[out]",
        "-map", "0:a",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23",
        "-c:a", "aac",
        "-b:a", "192k",
        "-r", "30",
        "-pix_fmt", "yuv420p",
        "-shortest",
        str(output_path),
    ]
    await _run_subprocess(cmd, "Video rendering")


async def _run_subprocess(cmd: list[str], label: str) -> None:
    """Run a subprocess asynchronously with error handling."""
    logger.debug("%s command: %s", label, " ".join(cmd))

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()

    if proc.returncode != 0:
        error_msg = stderr.decode(errors="replace").strip()
        logger.error("%s failed (rc=%d): %s", label, proc.returncode, error_msg)
        raise RuntimeError(f"{label} failed: {error_msg}")

    logger.debug("%s succeeded", label)
