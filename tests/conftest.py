import os

import numpy as np
import pytest
import soundfile as sf
from werkzeug.security import generate_password_hash

from app import create_app
from app.extensions import db as _db
from app.ml.emotion import EmotionResult
from app.models import Department, StudentProfile, User

PASSWORD = "correct-horse-battery"


@pytest.fixture()
def app(tmp_path):
    app = create_app("testing", UPLOAD_FOLDER=str(tmp_path / "uploads"),
                     REPORT_FOLDER=str(tmp_path / "reports"))
    with app.app_context():
        _db.create_all()
        yield app
        _db.session.remove()
        _db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def make_user(email, role="student", student_id=None):
    u = User(email=email, role=role, password_hash=generate_password_hash(PASSWORD))
    _db.session.add(u)
    _db.session.flush()
    if role == "student":
        dept = Department.query.first() or Department(dept_name="Computing")
        _db.session.add(dept)
        _db.session.flush()
        _db.session.add(StudentProfile(user_id=u.user_id, full_name=f"Test {email}",
                                       id_number=student_id or email, dept_id=dept.dept_id))
    _db.session.commit()
    return u


def login(client, email):
    return client.post("/login", data={"email": email, "password": PASSWORD})


@pytest.fixture()
def student(app):
    return make_user("alice@uni.test")


@pytest.fixture()
def admin(app):
    return make_user("sa@uni.test", role="admin")


@pytest.fixture()
def wav_file(tmp_path):
    """3 s synthetic 'voice-like' signal at 48 kHz (a browser's usual rate)."""
    sr = 48_000
    t = np.linspace(0, 3.0, int(sr * 3.0), endpoint=False)
    y = 0.3 * np.sin(2 * np.pi * 220 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t))
    y += 0.01 * np.random.default_rng(0).standard_normal(len(t))
    path = tmp_path / "clip.wav"
    sf.write(path, y.astype(np.float32), sr)
    return str(path)


class FakeRecognizer:
    """Stands in for the CNN so web tests run without TensorFlow."""
    available = True

    def __init__(self, emotion="sad"):
        self.emotion = emotion

    def predict_file(self, path):
        assert os.path.exists(path)
        probs = {"angry": 0.05, "fear": 0.05, "happy": 0.05, "neutral": 0.05, "sad": 0.05}
        probs[self.emotion] = 0.8
        return EmotionResult(primary_emo=self.emotion, detected_emos=probs, mean_rms=0.1,
                             mean_zcr=0.05, n_chunks=1, denoised=False, seconds=0.01,
                             mfcc_mean=[0.0] * 20)
