"""
audio/scorer.py — rank audio segments by clip-worthiness.

Uses a weighted composite of energy, energy-delta (sudden transitions),
onset density, and spectral brightness to find the most engaging
12-second windows in a song.  Energy-delta specifically detects drops,
hooks, and vocal entrances — the moments that drive viral clips.
"""

from __future__ import annotations

from dataclasses import dataclass

import librosa
import numpy as np

from config import settings
from utils.logger import get_logger

from .analyzer import AudioFeatures

logger = get_logger(__name__)


@dataclass
class ScoredSegment:
    """A candidate clip window with its composite score."""
    start: float   # Start time in seconds
    end: float     # End time in seconds
    score: float   # Composite quality score (0–1 normalised)


def score_segments(
    features: AudioFeatures,
    segment_duration: int | None = None,
    top_n: int | None = None,
) -> list[ScoredSegment]:
    """
    Slide a fixed-duration window across the audio features and score
    each position.  Returns the top-N non-overlapping segments, sorted
    by score descending.

    Scoring formula (per window):
        composite = 0.30 × mean(rms)
                  + 0.25 × mean(onset_strength)
                  + 0.25 × mean(spectral_centroid)
                  + 0.20 × mean(energy_delta)

    Energy-delta = |energy[t] - energy[t-1]|, which spikes at drops,
    vocal entrances, and dynamic transitions — the moments that hook
    listeners in short-form content.
    """
    seg_dur = segment_duration or settings.clip_segment_duration  # default 12s
    n = top_n or settings.top_n_clips                             # default 3

    # Convert segment duration from seconds to frames
    # librosa uses hop_length=512 by default
    hop_length = 512
    frames_per_second = features.sample_rate / hop_length
    window_frames = int(seg_dur * frames_per_second)

    if window_frames >= features.n_frames:
        # Song shorter than one segment — return the whole thing
        logger.warning(
            "Song (%.1fs) shorter than segment duration (%ds), using full track",
            features.duration,
            seg_dur,
        )
        return [ScoredSegment(start=0.0, end=features.duration, score=1.0)]

    # ── Normalise each feature to [0, 1] ─────────────────────────────────
    rms_norm = _min_max_normalise(features.rms)
    onset_norm = _min_max_normalise(features.onset_strength)
    centroid_norm = _min_max_normalise(features.spectral_centroid)

    # Energy delta — |energy[t] - energy[t-1]| detects sudden transitions
    # (drops, hooks, vocal entrances). Pad with 0 at start to keep shape.
    energy_delta = np.abs(np.diff(features.rms, prepend=features.rms[0]))
    delta_norm = _min_max_normalise(energy_delta)

    # ── Sliding window scoring ───────────────────────────────────────────
    candidates: list[ScoredSegment] = []
    step = max(1, window_frames // 4)  # 75 % overlap for fine granularity

    for start_frame in range(0, features.n_frames - window_frames, step):
        end_frame = start_frame + window_frames

        energy = float(np.mean(rms_norm[start_frame:end_frame]))
        onset = float(np.mean(onset_norm[start_frame:end_frame]))
        brightness = float(np.mean(centroid_norm[start_frame:end_frame]))
        delta = float(np.mean(delta_norm[start_frame:end_frame]))

        # Weighted composite — energy delta catches "hook" moments
        composite = (
            0.30 * energy
            + 0.25 * onset
            + 0.25 * brightness
            + 0.20 * delta
        )

        start_sec = librosa.frames_to_time(start_frame, sr=features.sample_rate)
        end_sec = librosa.frames_to_time(end_frame, sr=features.sample_rate)

        candidates.append(ScoredSegment(
            start=round(start_sec, 2),
            end=round(end_sec, 2),
            score=round(composite, 4),
        ))

    # ── Pick top-N non-overlapping segments ──────────────────────────────
    candidates.sort(key=lambda s: s.score, reverse=True)
    selected = _select_non_overlapping(candidates, n)

    logger.info(
        "Scored %d windows → selected top %d segments (best=%.4f)",
        len(candidates),
        len(selected),
        selected[0].score if selected else 0,
    )
    return selected


def _min_max_normalise(arr: np.ndarray) -> np.ndarray:
    """Scale array to [0, 1]. Returns zeros if constant."""
    lo, hi = arr.min(), arr.max()
    if hi - lo < 1e-9:
        return np.zeros_like(arr)
    return (arr - lo) / (hi - lo)


def _select_non_overlapping(
    candidates: list[ScoredSegment],
    n: int,
) -> list[ScoredSegment]:
    """
    Greedily pick the top-N candidates that don't overlap.
    Candidates must already be sorted by score descending.
    """
    selected: list[ScoredSegment] = []

    for seg in candidates:
        if len(selected) >= n:
            break
        # Check for overlap with any already-selected segment
        overlaps = any(
            seg.start < s.end and seg.end > s.start
            for s in selected
        )
        if not overlaps:
            selected.append(seg)

    return selected
