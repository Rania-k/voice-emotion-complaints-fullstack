"""Application configuration.

All secrets come from environment variables (see `.env.example`).
Nothing sensitive is hard-coded in the repository.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent


def _database_url() -> str:
    """Prefer DATABASE_URL; fall back to the individual DB_* variables."""
    url = os.getenv("DATABASE_URL")
    if url:
        # Heroku/Render style URLs use the deprecated 'postgres://' scheme.
        return url.replace("postgres://", "postgresql://", 1)
    user = os.getenv("DB_USER", "postgres")
    password = os.getenv("DB_PASSWORD", "postgres")
    host = os.getenv("DB_HOST", "localhost")
    port = os.getenv("DB_PORT", "5432")
    name = os.getenv("DB_NAME", "emotion_complaints")
    return f"postgresql://{user}:{password}@{host}:{port}/{name}"


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY")  # required in production, checked in create_app
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB upload limit (enforced by Flask)

    UPLOAD_FOLDER = os.getenv("UPLOAD_FOLDER", str(BASE_DIR / "instance" / "uploads"))
    REPORT_FOLDER = os.getenv("REPORT_FOLDER", str(BASE_DIR / "instance" / "reports"))

    MODEL_DIR = os.getenv("MODEL_DIR", str(BASE_DIR / "model"))
    FFMPEG_PATH = os.getenv("FFMPEG_PATH", "ffmpeg")
    # Speech-to-text for the PDF report uses Google's free Web Speech endpoint.
    # Off by default: it sends audio to a third party.
    ENABLE_TRANSCRIPTION = os.getenv("ENABLE_TRANSCRIPTION", "0") == "1"
    # Keep raw voice recordings after analysis? Off by default (privacy).
    KEEP_RECORDINGS = os.getenv("KEEP_RECORDINGS", "0") == "1"

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class DevelopmentConfig(Config):
    DEBUG = True
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-only-not-secret")


class TestingConfig(Config):
    TESTING = True
    SECRET_KEY = "test-secret"
    SQLALCHEMY_DATABASE_URI = os.getenv("TEST_DATABASE_URL", "sqlite:///:memory:")


class ProductionConfig(Config):
    # Set SESSION_COOKIE_SECURE=0 only when serving over plain http (e.g. local docker compose).
    SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "1") == "1"


CONFIGS = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
