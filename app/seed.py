"""Synthetic demo data. All names, IDs and emails are fake; no audio is involved."""
import random
from datetime import datetime, timedelta

from werkzeug.security import generate_password_hash

from app.extensions import db
from app.ml.emotion import priority_for
from app.models import (
    AudioRec,
    CaseHistory,
    Complaint,
    Department,
    DetectionResults,
    FeatureVectors,
    MLModel,
    Notification,
    PreprocessingResults,
    PriorityAlert,
    StudentProfile,
    User,
)

LABELS = ["angry", "fear", "happy", "neutral", "sad"]
FIRST = ["Aisha", "Omar", "Lina", "Yusuf", "Mei", "Arjun", "Sara", "Karim", "Nadia", "Tariq",
         "Hana", "Ravi", "Zara", "Imran", "Leila", "Daniel"]
LAST = ["Rahman", "Haddad", "Tan", "Ibrahim", "Khan", "Lim", "Mensah", "Benali", "Okafor", "Singh"]
DEPTS = ["Computing & Informatics", "Business", "Social Sciences", "Education"]
DEMO_PASSWORD = "demo-password-123"
# Mean hours to resolve, by priority: makes the demo data show triage working.
RESOLVE_HOURS = {"high": 20, "medium": 60, "low": 110}


def _probs(rng: random.Random, primary: str) -> dict:
    raw = {lab: rng.random() * 0.3 for lab in LABELS}
    raw[primary] = 0.55 + rng.random() * 0.4
    tot = sum(raw.values())
    return {k: round(v / tot, 4) for k, v in sorted(raw.items(), key=lambda kv: -kv[1])}


def seed_demo_data(n_students: int = 12, n_complaints: int = 40, seed: int = 7) -> dict:
    rng = random.Random(seed)
    now = datetime.utcnow()

    if not User.query.filter_by(email="admin@demo.local").first():
        db.session.add(User(email="admin@demo.local", role="admin",
                            password_hash=generate_password_hash(DEMO_PASSWORD)))

    depts = []
    for name in DEPTS:
        d = Department.query.filter_by(dept_name=name).first() or Department(dept_name=name)
        db.session.add(d)
        depts.append(d)
    db.session.flush()

    model = MLModel.query.filter_by(model_name="emotion_cnn_1d").first() or MLModel(
        model_name="emotion_cnn_1d", model_type="Conv1D (Keras)", version="1.0",
        storage_path="model/emotion_cnn.keras", activated_at=now)
    db.session.add(model)

    students = []
    for i in range(n_students):
        email = f"student{i + 1}@demo.local"
        u = User.query.filter_by(email=email).first()
        if u is None:
            u = User(email=email, role="student", password_hash=generate_password_hash(DEMO_PASSWORD),
                     reg_date=now - timedelta(days=rng.randint(30, 200)))
            db.session.add(u)
            db.session.flush()
            db.session.add(StudentProfile(
                user_id=u.user_id, full_name=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
                id_number=f"DEMO{1000 + i}", gender=rng.choice(["Male", "Female"]),
                academic_year=f"Year {rng.randint(1, 4)}", dept_id=rng.choice(depts).dept_id,
                phone=None))
        students.append(u)
    db.session.flush()

    weights = [0.18, 0.14, 0.2, 0.3, 0.18]
    for _ in range(n_complaints):
        u = rng.choice(students)
        when = now - timedelta(days=rng.randint(0, 120), hours=rng.randint(0, 23))
        emo = rng.choices(LABELS, weights)[0]
        rec = AudioRec(user_id=u.user_id, processing_status="completed", upload_time=when,
                       transcription_status="skipped")
        db.session.add(rec)
        db.session.flush()
        db.session.add(PreprocessingResults(rec_id=rec.rec_id, noise_red=rng.random() < 0.3,
                                            sampling_rate=22050, features_extracted=True,
                                            prepro_time=round(rng.uniform(0.4, 2.5), 3)))
        db.session.add(FeatureVectors(rec_id=rec.rec_id, mfcc=[round(rng.gauss(0, 20), 3) for _ in range(20)],
                                      rmse=round(rng.uniform(0.01, 0.2), 4), zcr=round(rng.uniform(0.03, 0.2), 4)))
        prio = priority_for(emo)
        det = DetectionResults(rec_id=rec.rec_id, user_id=u.user_id, primary_emo=emo,
                               detected_emos=_probs(rng, emo), severity_level=prio, model_id=model.model_id)
        db.session.add(det)
        db.session.flush()
        status = rng.choices(["open", "in_progress", "resolved", "closed", "withdrawn"],
                             [0.3, 0.25, 0.25, 0.12, 0.08])[0]
        c = Complaint(detect_id=det.detect_id, user_id=u.user_id, priority_level=prio,
                      submit_date=when, complaint_status=status,
                      resolved_at=(when + timedelta(hours=1 + rng.expovariate(1 / RESOLVE_HOURS[prio]))
                                   if status == "resolved" else None),
                      actions="We have contacted your faculty advisor." if status in ("resolved", "closed") else None)
        db.session.add(c)
        db.session.flush()
        if prio == "high":
            db.session.add(PriorityAlert(detect_id=det.detect_id, alert_timestamp=when,
                                         alert_status="active" if status == "open" else "read"))
        if status != "open":
            db.session.add(CaseHistory(complaint_id=c.complaint_id, field_changed="complaint_status",
                                       old_value="open", new_value=status,
                                       change_timestamp=min(when + timedelta(hours=6), now)))
        db.session.add(Notification(user_id=u.user_id, complaint_id=c.complaint_id, sent_at=when,
                                    message=f"Your voice complaint #{c.complaint_id} was received."))
    db.session.commit()
    return {"students": len(students), "complaints": n_complaints}
