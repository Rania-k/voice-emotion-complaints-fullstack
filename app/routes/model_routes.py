"""/api/predict: voice complaint -> emotion -> triaged case."""
import logging
import os
import uuid
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request, session

from app.extensions import db
from app.ml.audio import convert_to_wav
from app.ml.emotion import AudioTooShortError, get_recognizer, priority_for
from app.ml.report import generate_report, transcribe
from app.models import (
    AudioRec,
    CaseReport,
    Complaint,
    DetectionResults,
    FeatureVectors,
    MLModel,
    Notification,
    PreprocessingResults,
    PriorityAlert,
    StudentProfile,
)
from app.routes.auth import login_required

log = logging.getLogger(__name__)
api_bp = Blueprint("model_api", __name__, url_prefix="/api")

ALLOWED_EXTENSIONS = {"wav", "webm", "ogg", "mp4", "mpeg", "mp3", "m4a"}
MODEL_NAME, MODEL_VERSION = "emotion_cnn_1d", "1.0"


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _active_model() -> MLModel:
    m = MLModel.query.filter_by(model_name=MODEL_NAME, version=MODEL_VERSION).first()
    if m is None:
        m = MLModel(model_name=MODEL_NAME, model_type="Conv1D (Keras)", version=MODEL_VERSION,
                    storage_path=current_app.config["MODEL_DIR"], activated_at=datetime.utcnow())
        db.session.add(m)
        db.session.flush()
    return m


def report_path_for(complaint_id: int) -> str:
    return os.path.join(current_app.config["REPORT_FOLDER"], f"report_{complaint_id}.pdf")


@api_bp.route("/health")
def health():
    rec = get_recognizer(current_app.config["MODEL_DIR"])
    return jsonify({"status": "ok", "model_available": rec.available})


@api_bp.route("/predict", methods=["POST"])
@login_required(role="student")
def predict():
    # Security fix: the original trusted a `user_id` form field, so anyone could
    # file complaints as any student. The user now comes from the session only.
    user_id = session["user_id"]

    file = request.files.get("file")
    if file is None or file.filename == "":
        return jsonify({"status": "error", "error": "No file uploaded"}), 400
    if not allowed_file(file.filename):
        return jsonify({"status": "error", "error": "Invalid file type",
                        "allowed_types": sorted(ALLOWED_EXTENSIONS)}), 400

    student = StudentProfile.query.filter_by(user_id=user_id).first()
    if student is None:
        return jsonify({"status": "error", "error": "Student profile not found"}), 400

    recognizer = get_recognizer(current_app.config["MODEL_DIR"])
    if not recognizer.available:
        return jsonify({"status": "error",
                        "error": "Emotion model not installed. Run scripts/download_model.py."}), 503

    upload_dir = current_app.config["UPLOAD_FOLDER"]
    stem = f"user_{user_id}_{uuid.uuid4().hex}"
    ext = file.filename.rsplit(".", 1)[1].lower()
    raw_path = os.path.join(upload_dir, f"{stem}.{ext}")
    wav_path = os.path.join(upload_dir, f"{stem}.wav")
    file.save(raw_path)

    audio_rec = AudioRec(user_id=user_id, processing_status="pending", upload_time=datetime.utcnow())
    db.session.add(audio_rec)
    db.session.commit()

    try:
        if ext != "wav":
            if not convert_to_wav(raw_path, wav_path, current_app.config["FFMPEG_PATH"]):
                raise RuntimeError("Audio conversion failed (is ffmpeg installed?)")
        else:
            wav_path = raw_path

        result = recognizer.predict_file(wav_path)
        priority = priority_for(result.primary_emo)
        model_row = _active_model()

        db.session.add(PreprocessingResults(
            rec_id=audio_rec.rec_id, noise_red=result.denoised, sampling_rate=22050,
            features_extracted=True, prepro_time=round(result.seconds, 3)))
        db.session.add(FeatureVectors(
            rec_id=audio_rec.rec_id, mfcc=result.mfcc_mean,
            rmse=result.mean_rms, zcr=result.mean_zcr))

        detection = DetectionResults(
            rec_id=audio_rec.rec_id, user_id=user_id, primary_emo=result.primary_emo,
            detected_emos=result.detected_emos, severity_level=priority, model_id=model_row.model_id)
        db.session.add(detection)
        db.session.flush()

        complaint = Complaint(detect_id=detection.detect_id, user_id=user_id,
                              priority_level=priority, complaint_status="open")
        db.session.add(complaint)
        db.session.flush()

        # Bug fixed: the original raised a "high-priority" alert for every complaint.
        if priority == "high":
            db.session.add(PriorityAlert(detect_id=detection.detect_id, alert_status="active"))
        db.session.add(Notification(
            user_id=user_id, complaint_id=complaint.complaint_id,
            message=f"Your voice complaint #{complaint.complaint_id} was received "
                    f"and queued as {priority} priority."))

        transcript = transcribe(wav_path) if current_app.config["ENABLE_TRANSCRIPTION"] else None
        generate_report(student=student, complaint=complaint, detection=detection,
                        report_path=report_path_for(complaint.complaint_id), transcript=transcript,
                        logo_path=os.path.join(current_app.static_folder, "images", "logo.png"))
        db.session.add(CaseReport(complaint_id=complaint.complaint_id, content=transcript,
                                  pdf_generated=True))

        audio_rec.processing_status = "completed"
        audio_rec.transcription_status = "completed" if transcript else "skipped"
        db.session.commit()

        return jsonify({
            "status": "success",
            "emotion": result.primary_emo,
            "confidence_scores": result.detected_emos,
            "priority": priority,
            "chunks_analysed": result.n_chunks,
            "recording_id": audio_rec.rec_id,
            "complaint_id": complaint.complaint_id,
        }), 200

    except AudioTooShortError as exc:
        db.session.rollback()
        audio_rec.processing_status = "failed"
        db.session.commit()
        return jsonify({"status": "error", "error": str(exc)}), 422
    except Exception:
        db.session.rollback()
        audio_rec.processing_status = "failed"
        db.session.commit()
        log.exception("Processing failed for recording %s", audio_rec.rec_id)
        return jsonify({"status": "error", "error": "Processing failed"}), 500
    finally:
        # Privacy: raw voice is deleted after analysis unless explicitly kept.
        if not current_app.config["KEEP_RECORDINGS"]:
            for p in {raw_path, wav_path}:
                if os.path.exists(p):
                    os.remove(p)
