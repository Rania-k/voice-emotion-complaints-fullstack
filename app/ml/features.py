"""Audio -> feature vector, exactly as the CNN was trained.

The model expects 2.5 s of audio at 22,050 Hz, described frame by frame
(frame 2048, hop 512 -> 108 frames) as:

    [ZCR (108) | RMS energy (108) | 20 MFCCs x 108 frames (2160)]  = 2376 values

Bug fixed vs. the original FYP code: audio was loaded at its native sample
rate (`sr=None`). Browser recordings are 48 kHz, which gives 5170 values per
chunk; the old code then silently truncated them to 2376, so the model saw
features that did not match training. We now always resample to 22,050 Hz.
"""
from __future__ import annotations

import numpy as np

SAMPLE_RATE = 22_050
CHUNK_SECONDS = 2.5
FRAME_LENGTH = 2048
HOP_LENGTH = 512
N_FEATURES = 2376


def _librosa():
    import librosa  # imported lazily: heavy import
    return librosa


def load_audio(path: str) -> np.ndarray:
    y, _ = _librosa().load(path, sr=SAMPLE_RATE, mono=True)
    return y


def is_noisy(y: np.ndarray, flatness_threshold: float = 0.05, rms_threshold: float = 0.01) -> bool:
    lb = _librosa()
    flat = float(np.mean(lb.feature.spectral_flatness(y=y)))
    rms = float(np.mean(lb.feature.rms(y=y)))
    return flat > flatness_threshold and rms < rms_threshold


def reduce_noise(y: np.ndarray, sr: int = SAMPLE_RATE) -> np.ndarray:
    import noisereduce as nr
    noise_clip = y[: int(sr * 0.5)]
    return nr.reduce_noise(y=y, sr=sr, y_noise=noise_clip, prop_decrease=1.0)


def zcr(y: np.ndarray) -> np.ndarray:
    return _librosa().feature.zero_crossing_rate(y, frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH)[0]


def rms(y: np.ndarray) -> np.ndarray:
    return _librosa().feature.rms(y=y, frame_length=FRAME_LENGTH, hop_length=HOP_LENGTH)[0]


def mfcc(y: np.ndarray, sr: int = SAMPLE_RATE) -> np.ndarray:
    """20 MFCCs, shape (frames, 20)."""
    return _librosa().feature.mfcc(y=y, sr=sr, n_fft=FRAME_LENGTH, hop_length=HOP_LENGTH).T


def extract_features(y: np.ndarray, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Return the fixed-length 2376-value vector for one chunk."""
    vec = np.hstack([zcr(y), rms(y), mfcc(y, sr).ravel()])
    if vec.size < N_FEATURES:  # only happens for chunks shorter than 2.5 s
        vec = np.pad(vec, (0, N_FEATURES - vec.size))
    return vec[:N_FEATURES]


def chunk_audio(y: np.ndarray, sr: int = SAMPLE_RATE, seconds: float = CHUNK_SECONDS) -> list[np.ndarray]:
    """Split into non-overlapping 2.5 s chunks (a trailing partial chunk is dropped)."""
    n = int(sr * seconds)
    return [y[i:i + n] for i in range(0, len(y) - n + 1, n)]
