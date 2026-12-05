import io
import os

import pytest

import app.routes.model_routes as mr
from app.models import (
    AudioRec,
    CaseHistory,
    Complaint,
    DetectionResults,
    FeatureVectors,
    Notification,
    PreprocessingResults,
    PriorityAlert,
)
from tests.conftest import FakeRecognizer, login, make_user


@pytest.fixture()
def fake_model(monkeypatch):
    holder = {"rec": FakeRecognizer("sad")}
    monkeypatch.setattr(mr, "get_recognizer", lambda _dir: holder["rec"])
    return holder


def upload(client, wav_file, **extra):
    with open(wav_file, "rb") as fh:
        data = {"file": (io.BytesIO(fh.read()), "clip.wav"), **extra}
    return client.post("/api/predict", data=data, content_type="multipart/form-data")


def test_predict_requires_login(client, wav_file, fake_model):
    assert upload(client, wav_file).status_code == 401


def test_full_complaint_pipeline(client, app, student, wav_file, fake_model):
    login(client, "alice@uni.test")
    r = upload(client, wav_file)
    body = r.get_json()
    assert r.status_code == 200, body
    assert body["emotion"] == "sad" and body["priority"] == "high"

    c = Complaint.query.one()
    assert c.user_id == student.user_id and c.complaint_status == "open"
    assert DetectionResults.query.one().severity_level == "high"
    assert PreprocessingResults.query.count() == 1 and FeatureVectors.query.count() == 1
    assert PriorityAlert.query.count() == 1
    assert Notification.query.count() == 1
    assert AudioRec.query.one().processing_status == "completed"
    assert os.path.exists(os.path.join(app.config["REPORT_FOLDER"], f"report_{c.complaint_id}.pdf"))
    assert os.listdir(app.config["UPLOAD_FOLDER"]) == []  # raw voice deleted after analysis


def test_user_id_in_form_is_ignored(client, student, wav_file, fake_model):
    victim = make_user("victim@uni.test")
    login(client, "alice@uni.test")
    upload(client, wav_file, user_id=str(victim.user_id))
    assert Complaint.query.one().user_id == student.user_id


def test_low_priority_does_not_raise_alert(client, student, wav_file, fake_model):
    fake_model["rec"] = FakeRecognizer("happy")
    login(client, "alice@uni.test")
    assert upload(client, wav_file).get_json()["priority"] == "low"
    assert PriorityAlert.query.count() == 0


def test_rejects_bad_extension(client, student, fake_model):
    login(client, "alice@uni.test")
    r = client.post("/api/predict", data={"file": (io.BytesIO(b"x"), "evil.exe")},
                    content_type="multipart/form-data")
    assert r.status_code == 400


def test_admin_workflow(client, student, admin, wav_file, fake_model):
    login(client, "alice@uni.test")
    cid = upload(client, wav_file).get_json()["complaint_id"]
    client.get("/logout")

    login(client, "sa@uni.test")
    assert client.post(f"/admin/update_status/{cid}", json={"status": "bogus"}).status_code == 400
    assert client.post(f"/admin/update_status/{cid}", json={"status": "in_progress"}).status_code == 200
    assert client.post(f"/send_reply/{cid}", json={"reply": "We will call you."}).status_code == 200
    r = client.get(f"/admin/report/{cid}?download=false")
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
    alert = PriorityAlert.query.one()
    assert client.post(f"/update_alert_status/{alert.alert_id}", json={"status": "read"}).status_code == 200
    assert CaseHistory.query.count() == 1
    assert Complaint.query.one().actions == "We will call you."


def test_student_can_withdraw_only_own_complaint(client, student, wav_file, fake_model):
    login(client, "alice@uni.test")
    cid = upload(client, wav_file).get_json()["complaint_id"]
    client.get("/logout")
    make_user("mallory@uni.test")
    login(client, "mallory@uni.test")
    assert client.delete(f"/withdraw_complaint/{cid}").status_code == 404
    client.get("/logout")
    login(client, "alice@uni.test")
    assert client.delete(f"/withdraw_complaint/{cid}").status_code == 200
    assert Complaint.query.one().complaint_status == "withdrawn"


def test_seed_demo_data(app):
    from app.seed import seed_demo_data
    assert seed_demo_data(n_students=3, n_complaints=10)["complaints"] == 10
    assert Complaint.query.count() == 10
