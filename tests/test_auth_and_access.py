from tests.conftest import PASSWORD, login, make_user


def test_register_then_login(client, app):
    r = client.post("/register", data={
        "fullName": "Bob Test", "studentId": "S123", "email": "Bob@Uni.test", "school": "Business",
        "year": "Year 2", "password": PASSWORD, "confirmPassword": PASSWORD, "gender": "Male"})
    assert r.status_code == 302
    r = client.post("/login", data={"email": "bob@uni.test", "password": PASSWORD})
    assert r.status_code == 302 and r.headers["Location"].endswith("/dashboard")


def test_register_rejects_duplicate_student_id(client, student):
    r = client.post("/register", data={
        "fullName": "X", "studentId": "alice@uni.test", "email": "x@uni.test", "school": "B",
        "year": "1", "password": PASSWORD, "confirmPassword": PASSWORD})
    assert b"already used" in r.data


def test_wrong_password(client, student):
    r = client.post("/login", data={"email": "alice@uni.test", "password": "nope"})
    assert b"Invalid email or password" in r.data


def test_student_cannot_open_admin_pages(client, student):
    login(client, "alice@uni.test")
    assert client.get("/admin/dashboard").status_code == 302
    assert client.post("/admin/update_status/1", json={"status": "resolved"}).status_code == 403


def test_anonymous_cannot_download_reports_or_touch_alerts(client):
    # Both endpoints were unauthenticated in the original project.
    assert client.get("/admin/report/1").status_code == 302
    assert client.post("/update_alert_status/1", json={"status": "read"}).status_code == 401


def test_admin_pages_render(client, admin):
    login(client, "sa@uni.test")
    for url in ("/admin/dashboard", "/admin/complaints", "/admin/alerts"):
        assert client.get(url).status_code == 200, url


def test_student_pages_render(client, student):
    login(client, "alice@uni.test")
    for url in ("/dashboard", "/profile", "/chatbot", "/complaintstatus"):
        assert client.get(url).status_code == 200, url


def test_chatbot_rules(client, student):
    login(client, "alice@uni.test")
    r = client.post("/chatbot/message", json={"message": "how do I check my status?"})
    assert "Complaint Status" in r.get_json()["reply"]


def test_inactive_user_cannot_login(client, app):
    from app.extensions import db
    u = make_user("gone@uni.test")
    u.is_active = False
    db.session.commit()
    r = login(client, "gone@uni.test")
    assert b"Invalid email or password" in r.data
