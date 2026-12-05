"""Speech emotion recognition service.

Loads the 1D-CNN once (lazily, on first use), then scores a recording by
averaging the softmax output over all 2.5 s chunks.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from app.ml import features as F

log = logging.getLogger(__name__)

# Severity rules used for triage. Kept here so they are easy to audit and test.
HIGH_PRIORITY_EMOTIONS = {"angry", "fear", "sad"}


def priority_for(emotion: str | None) -> str:
    emotion = (emotion or "").lower()
    if emotion in HIGH_PRIORITY_EMOTIONS:
        return "high"
    if emotion == "neutral":
        return "medium"
    return "low"


@dataclass
class EmotionResult:
    primary_emo: str
    detected_emos: dict[str, float]   # label -> probability in [0, 1]
    mean_rms: float
    mean_zcr: float
    n_chunks: int
    denoised: bool
    seconds: float
    mfcc_mean: list[float] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        return self.detected_emos[self.primary_emo]


class AudioTooShortError(ValueError):
    pass


class EmotionRecognizer:
    MODEL_FILE = "emotion_cnn.keras"

    def __init__(self, model_dir: str):
        self.model_dir = model_dir
        self._lock = threading.Lock()
        self._model = self._labels = None
        self._mean = self._scale = None

    @property
    def available(self) -> bool:
        return all(os.path.exists(os.path.join(self.model_dir, f))
                   for f in (self.MODEL_FILE, "scaler.json", "labels.json"))

    def _load(self) -> None:
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            import json
            os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
            from tensorflow import keras

            path = os.path.join(self.model_dir, self.MODEL_FILE)
            log.info("Loading emotion model from %s", path)
            model = keras.models.load_model(path, compile=False)
            # StandardScaler stored as plain JSON (mean/scale) instead of a pickle:
            # no scikit-learn version lock-in and no unpickling of untrusted files.
            with open(os.path.join(self.model_dir, "scaler.json")) as fh:
                sc = json.load(fh)
            self._mean = np.asarray(sc["mean"], dtype=np.float32)
            self._scale = np.asarray(sc["scale"], dtype=np.float32)
            with open(os.path.join(self.model_dir, "labels.json")) as fh:
                self._labels = json.load(fh)["labels"]
            self._model = model  # assigned last: other threads check this attribute

    def predict_file(self, path: str) -> EmotionResult:
        self._load()
        t0 = time.perf_counter()
        y = F.load_audio(path)
        chunks = F.chunk_audio(y)
        if not chunks:
            raise AudioTooShortError("Recording is shorter than 2.5 seconds.")

        denoised = False
        X, rms_means, zcr_means, mfcc_means = [], [], [], []
        for c in chunks:
            if F.is_noisy(c):
                c = F.reduce_noise(c)
                denoised = True
            X.append(F.extract_features(c))
            rms_means.append(float(np.mean(F.rms(c))))
            zcr_means.append(float(np.mean(F.zcr(c))))
            mfcc_means.append(F.mfcc(c).mean(axis=0))

        X = ((np.vstack(X) - self._mean) / self._scale)[..., np.newaxis]   # (n_chunks, 2376, 1)
        probs = self._model.predict(X, verbose=0).mean(axis=0)       # one batched call

        detected = {label: round(float(p), 4) for label, p in
                    sorted(zip(self._labels, probs, strict=True), key=lambda kv: kv[1], reverse=True)}
        return EmotionResult(
            primary_emo=next(iter(detected)),
            detected_emos=detected,
            mean_rms=float(np.mean(rms_means)),
            mean_zcr=float(np.mean(zcr_means)),
            n_chunks=len(chunks),
            denoised=denoised,
            seconds=time.perf_counter() - t0,
            mfcc_mean=[round(float(v), 4) for v in np.mean(mfcc_means, axis=0)],
        )


_recognizer: EmotionRecognizer | None = None


def get_recognizer(model_dir: str) -> EmotionRecognizer:
    global _recognizer
    if _recognizer is None or _recognizer.model_dir != model_dir:
        _recognizer = EmotionRecognizer(model_dir)
    return _recognizer
