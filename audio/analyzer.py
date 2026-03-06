"""
audio/analyzer.py — extract audio features using Librosa.

Produces per-frame feature arrays (RMS energy, spectral centroid,
onset strength) plus song-level metadata.  These features feed
into the segment scorer to find the most clip-worthy moments.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np

from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class AudioFeatures:
    """Container for extracted audio features."""

    # Per-frame feature arrays (shape: [n_frames])
    rms: np.ndarray              # Root-mean-square energy
    spectral_centroid: np.ndarray  # Brightness / tonal quality
    onset_strength: np.ndarray    # Percussive onset intensity

    # Song-level metadata
    duration: float   # Total duration in seconds
    sample_rate: int  # Audio sample rate (Hz)
    tempo: float      # Estimated BPM
    n_frames: int     # Number of analysis frames


async def analyze_audio(file_path: str | Path) -> AudioFeatures:
    """
    Analyse an audio file and return extracted features.

    Runs the CPU-heavy Librosa work in a thread-pool executor
    so the event loop stays responsive.
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Audio file not found: {path}")

    logger.info("Starting audio analysis: %s", path.name)

    # Offload blocking librosa calls to a thread
    loop = asyncio.get_running_loop()
    features = await loop.run_in_executor(None, _extract_features, str(path))

    logger.info(
        "Analysis complete — duration=%.1fs, tempo=%.0f BPM, frames=%d",
        features.duration,
        features.tempo,
        features.n_frames,
    )
    return features


def _extract_features(file_path: str) -> AudioFeatures:
    """Synchronous feature extraction (runs in executor)."""

    # Load audio at native sample rate, mono-mix
    y, sr = librosa.load(file_path, sr=None, mono=True)
    duration = librosa.get_duration(y=y, sr=sr)

    # ── Per-frame features ───────────────────────────────────────────────
    # RMS energy — measures loudness over short windows
    rms = librosa.feature.rms(y=y)[0]

    # Spectral centroid — higher values = brighter / more energetic sound
    centroid = librosa.feature.spectral_centroid(y=y, sr=sr)[0]

    # Onset strength — spikes at percussive hits, vocal attacks, drops
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)

    # ── Song-level metadata ──────────────────────────────────────────────
    tempo_array = librosa.beat.tempo(y=y, sr=sr)
    tempo = float(tempo_array[0]) if tempo_array.size > 0 else 120.0

    # Ensure all frame arrays have the same length (use the shortest)
    min_frames = min(len(rms), len(centroid), len(onset_env))
    rms = rms[:min_frames]
    centroid = centroid[:min_frames]
    onset_env = onset_env[:min_frames]

    return AudioFeatures(
        rms=rms,
        spectral_centroid=centroid,
        onset_strength=onset_env,
        duration=duration,
        sample_rate=sr,
        tempo=tempo,
        n_frames=min_frames,
    )
