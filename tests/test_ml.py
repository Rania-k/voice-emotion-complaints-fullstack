import importlib.util
import os

import numpy as np
import pytest

from app.ml import features as F
from app.ml.emotion import AudioTooShortError, EmotionRecognizer, priority_for

MODEL_DIR = os.path.join(os.path.dirname(__file__), "..", "model")


def test_feature_vector_matches_model_input(wav_file):
    y = F.load_audio(wav_file)          # 48 kHz file is resampled to 22,050 Hz
    chunks = F.chunk_audio(y)
    assert len(chunks) == 1             # 3 s -> one full 2.5 s chunk
    raw = np.hstack([F.zcr(chunks[0]), F.rms(chunks[0]), F.mfcc(chunks[0]).ravel()])
    assert raw.size == F.N_FEATURES     # exact fit: nothing padded or truncated


@pytest.mark.parametrize("emo,prio", [("angry", "high"), ("fear", "high"), ("sad", "high"),
                                      ("neutral", "medium"), ("happy", "low"), (None, "low")])
def test_priority_rules(emo, prio):
    assert priority_for(emo) == prio


needs_tf = pytest.mark.skipif(importlib.util.find_spec("tensorflow") is None
                              or not os.path.exists(os.path.join(MODEL_DIR, "emotion_cnn.keras")),
                              reason="TensorFlow or model weights not installed")


@needs_tf
def test_real_model_outputs_probabilities(wav_file):
    res = EmotionRecognizer(MODEL_DIR).predict_file(wav_file)
    assert set(res.detected_emos) == {"angry", "fear", "happy", "neutral", "sad"}
    assert abs(sum(res.detected_emos.values()) - 1) < 1e-2
    assert res.primary_emo == max(res.detected_emos, key=res.detected_emos.get)


@needs_tf
def test_too_short_audio(tmp_path):
    import soundfile as sf
    p = tmp_path / "short.wav"
    sf.write(p, np.zeros(22050, dtype=np.float32), 22050)
    with pytest.raises(AudioTooShortError):
        EmotionRecognizer(MODEL_DIR).predict_file(str(p))
