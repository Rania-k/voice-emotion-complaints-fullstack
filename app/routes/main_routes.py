"""Page routes: landing, auth, student area and Student Affairs (admin) area."""
import logging
import os
from datetime import datetime, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy import func
from sqlalchemy.orm import joinedload
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db
from app.ml.report import generate_report
from app.models import (
    CaseHistory,
    CaseReport,
    Complaint,
    Department,
    DetectionResults,
    Notification,
    PriorityAlert,
    StudentProfile,
    User,
)
from app.models.cases_management import COMPLAINT_STATUSES
from app.routes.auth import login_required

log = logging.getLogger(__name__)
main = Blueprint("main", __name__)

ADMIN_SETTABLE_STATUSES = [s for s in COMPLAINT_STATUSES if s != "withdrawn"]
GENDERS = {"Male", "Female", "Other"}


def _get_or_create_department(name: str) -> Department:
    name = (name or "").strip()
    dept = Department.query.filter_by(dept_name=name).first()
    if dept is None:
        dept = Department(dept_name=name)
        db.session.add(dept)
        db.session.flush()
    return dept


# =====================
# Home Page
# =====================
@main.route("/")
def home():
    return render_template("index.html")


# =====================
# Auth
# =====================
@main.route("/admin")
def admin_login():
    return render_template("admin/login_admin.html")


@main.route("/login", methods=["GET", "POST"])
def login():
    error_message = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter(func.lower(User.email) == email).first()
        if user and user.is_active and check_password_hash(user.password_hash, password):
            session.clear()  # avoid session fixation
            session["user_id"] = user.user_id
            session["user_role"] = user.role
            user.last_login = datetime.utcnow()
            db.session.commit()
            flash("Logged in successfully.", "success")
            return redirect(url_for("main.admin_dashboard" if user.role == "admin" else "main.user_dashboard"))
        error_message = "Invalid email or password"
    return render_template("login.html", error_message=error_message)


@main.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = request.form
        full_name = f.get("fullName", "").strip()
        student_id = f.get("studentId", "").strip()
        email = f.get("email", "").strip().lower()
        school = f.get("school", "").strip()
        year = f.get("year", "").strip()
        password = f.get("password", "")
        gender = f.get("gender") if f.get("gender") in GENDERS else None
        phone = f.get("phone")

        error = None
        if not all([full_name, student_id, email, school, password]):
            error = "Please fill in all required fields."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != f.get("confirmPassword"):
            error = "Passwords do not match."
        elif User.query.filter(func.lower(User.email) == email).first():
            error = "This email is already registered."
        elif StudentProfile.query.filter_by(id_number=student_id).first():
            error = "This student ID is already used. Please use a different one."
        if error:
            return render_template("user/register.html", error_message=error)

        department = _get_or_create_department(school)
        user = User(email=email, password_hash=generate_password_hash(password), role="student")
        db.session.add(user)
        db.session.flush()
        db.session.add(StudentProfile(user_id=user.user_id, full_name=full_name, id_number=student_id,
                                      academic_year=year, dept_id=department.dept_id,
                                      gender=gender, phone=phone))
        db.session.commit()  # user, profile and department in one transaction

        flash("Registration successful. You can now log in.", "success")
        return redirect(url_for("main.login"))

    return render_template("user/register.html")


@main.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("main.login"))


# =====================
# Student area
# =====================
@main.route("/dashboard", endpoint="user_dashboard")
@login_required(role="student")
def user_dashboard():
    user_id = session["user_id"]
    user = db.session.get(User, user_id)
    user_name = user.profile.full_name if user and user.profile else "Student"

    emotion_counts = (
        db.session.query(DetectionResults.primary_emo, func.count(DetectionResults.primary_emo))
        .join(Complaint, DetectionResults.detect_id == Complaint.detect_id)
        .filter(DetectionResults.user_id == user_id, Complaint.complaint_status != "withdrawn")
        .group_by(DetectionResults.primary_emo)
        .all()
    )
    emotions = {"happy": 0, "sad": 0, "angry": 0, "fear": 0, "neutral": 0}
    total = sum(c for _, c in emotion_counts)
    for emo, count in emotion_counts:
        if emo in emotions and total:
            emotions[emo] = count / total
    return render_template("user/dashboard.html", emotions=emotions, user_name=user_name)


@main.route("/profile", methods=["GET", "POST"])
@login_required(role="student")
def profile():
    user = db.get_or_404(User, session["user_id"])
    profile = user.profile
    if request.method == "POST":
        new_id = request.form.get("id_number", "").strip()
        clash = StudentProfile.query.filter(StudentProfile.id_number == new_id,
                                            StudentProfile.user_id != user.user_id).first()
        if not new_id or clash:
            flash("That student ID is missing or already used.", "danger")
            return redirect(url_for("main.profile"))
        profile.full_name = request.form.get("full_name", profile.full_name)
        profile.id_number = new_id
        profile.academic_year = request.form.get("academic_year")
        profile.phone = request.form.get("phone")
        gender = request.form.get("gender")
        profile.gender = gender if gender in GENDERS else profile.gender
        school = request.form.get("school")
        if school:
            profile.dept_id = _get_or_create_department(school).dept_id
        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("main.profile"))
    return render_template("user/profile.html", profile=profile)


@main.route("/complaintstatus")
@login_required(role="student")
def complaint_status():
    complaints = (Complaint.query.filter_by(user_id=session["user_id"])
                  .filter(Complaint.complaint_status != "withdrawn")
                  .order_by(Complaint.submit_date.desc()).all())
    complaint_list = [{
        "id": c.complaint_id,
        "date": c.submit_date.strftime("%Y-%m-%d") if c.submit_date else "N/A",
        "status": c.complaint_status.lower(),
        "actions": c.actions or "",
    } for c in complaints]
    return render_template("user/complaintstatus.html", complaints=complaint_list)


@main.route("/withdraw_complaint/<int:complaint_id>", methods=["DELETE"])
@login_required(role="student")
def withdraw_complaint(complaint_id):
    user_id = session["user_id"]
    complaint = Complaint.query.filter_by(complaint_id=complaint_id, user_id=user_id).first()
    if not complaint:
        return jsonify({"error": "Complaint not found"}), 404
    if complaint.complaint_status in ("resolved", "closed", "withdrawn"):
        return jsonify({"error": "This complaint can no longer be withdrawn"}), 400

    db.session.add(CaseHistory(complaint_id=complaint.complaint_id, changed_by=user_id,
                               field_changed="complaint_status", old_value=complaint.complaint_status,
                               new_value="withdrawn", notes="Student withdrew the complaint."))
    complaint.complaint_status = "withdrawn"
    db.session.commit()
    return jsonify({"message": "Complaint withdrawn successfully"}), 200


@main.route("/chatbot")
@login_required(role="student")
def chatbot():
    return render_template("user/chatbot.html")


# =====================
# Chatbot Message Handler (Updated)
# =====================
@main.route('/chatbot/message', methods=['POST'])
@login_required(role="student")
def chatbot_message():
    if not request.is_json:
        return jsonify({"error": "Invalid content type"}), 400

    data = request.get_json()
    user_message = data.get("message", "").strip().lower()

    if not user_message:
        return jsonify({"error": "Empty message"}), 400

    # Common triggers
    greetings = ['hi', 'hello', 'hey', 'good morning', 'good afternoon', 'salam', 'hai' , 'good evening', 'assalamualaikum']
    submissions = ['i submitted', 'i recorded', 'i sent', 'i just recorded', 'i just submitted', 'done recording']
    status_inquiry = ['status', 'check my complaint', 'update', 'progress', 'complaint update', 'case status', 'resolved']
    help_requests = ['help', 'how', 'what to do', 'guide', 'instructions', 'steps', 'can you help', 'support', 'how to submit', 'how to record','step by step']
    gratitude = ['thank you', 'thanks', 'appreciate', 'grateful', 'thank u', 'many thanks']
    frustration = ['no reply', 'why late', 'waiting', 'ignored', 'not solved', 'not responded', 'no response', 'no action', 'too long', 'still waiting', 'no update', 'no action taken', 'no response yet']

    def matches_any(phrases):
        return any(phrase in user_message for phrase in phrases)

    # Rule-based responses
    if matches_any(greetings):
        reply = (
            "👋 **Hi there!** I'm here to support your emotional wellbeing and help you raise voice complaints to Student Affairs (SA).\n\n"
            "**Quick guide to start:**\n"
            "🎤 Tap the **microphone** to record your message (max 3 minutes).\n"
            "📤 It'll be automatically submitted once you stop recording.\n\n"
            "Need help? Just type *'how'* or *'guide'*."
        )

    elif matches_any(submissions):
        reply = (
            "✅ **Awesome! Your voice recording has been received.**\n\n"
            "📌 Our Student Affairs (SA) team will review it shortly.\n"
            "🕒 You can track the progress under the **Complaint Status** tab.\n\n"
            "Thanks for trusting us with your concern 💙"
        )

    elif matches_any(status_inquiry):
        reply = (
            "📍 **To check your complaint status:**\n"
            "1. Go to the **Complaint Status** tab on the sidebar.\n"
            "2. Find your complaint ID to see updates like *In Progress*, *Resolved*, or *Closed*.\n\n"
            "Let me know if you can't find it, I'm here to guide you!"
        )

    elif matches_any(help_requests):
        reply = (
            "🧭 **Need help? Here's how to submit a voice complaint:**\n\n"
            "🔴 Tap the **mic** button.\n"
            "🎙️ Record your voice clearly (max 3 minutes).\n"
            "📤 When you stop, it’s auto-submitted to SA.\n\n"
            "💬 You can also type here if you’d rather chat instead of speak."
        )

    elif matches_any(gratitude):
        reply = (
            "🤗 **You're most welcome!**\n\n"
            "I'm always here if you need help, want to talk, or have something to share.\n"
            "Wishing you peace and support ahead 💙"
        )

    elif matches_any(frustration):
        reply = (
            "😟 I'm really sorry you're feeling that way.\n\n"
            "Please know that your concern matters. The SA team reviews each complaint carefully.\n"
            "⏳ Sometimes there may be a short delay, but rest assured it is being looked into.\n"
            "You can check updates under the **Complaint Status** tab.\n\n"
            "If it’s urgent, please reach out to SA directly at +6011111111 .\n"
        )

    else:
        reply = (
            "🤖 I'm here to support you with submitting complaints and emotional wellbeing.\n\n"
            "Try saying:\n"
            "- *Hi* or *Hello*\n"
            "- *I submitted my voice complaint*\n"
            "- *How do I check my case status?*\n"
            "- *Help me record a message*\n\n"
            "Or just type what's on your mind — I'm listening."
        )

    return jsonify({"reply": reply})





# =====================
# admin dashboard
# =====================
@main.route('/admin/dashboard')
@login_required(role="admin")
def admin_dashboard():
    # Total complaints (excluding withdrawn and closed)
    total_complaints = db.session.query(func.count(Complaint.complaint_id))\
        .filter(Complaint.complaint_status.notin_(['withdrawn', 'closed'])).scalar()

    # Pending complaints (open or in_progress)
    pending_complaints = db.session.query(func.count(Complaint.complaint_id))\
        .filter(Complaint.complaint_status.in_(['open', 'in_progress'])).scalar()

    # Resolved complaints
    resolved_complaints = db.session.query(func.count(Complaint.complaint_id))\
        .filter(Complaint.complaint_status == 'resolved').scalar()

    # Emotion Distribution (exclude withdrawn complaints)
    emotion_counts = db.session.query(
        DetectionResults.primary_emo,
        func.count(DetectionResults.primary_emo)
    ).join(Complaint, Complaint.detect_id == DetectionResults.detect_id)\
     .filter(Complaint.complaint_status != 'withdrawn')\
     .group_by(DetectionResults.primary_emo).all()

    total_detects = sum([count for _, count in emotion_counts])

    emotions = [{
        'name': emo,
        'count': count,
        'percentage': round((count / total_detects) * 100, 2) if total_detects else 0
    } for emo, count in emotion_counts]

    return render_template('admin/dashboard_admin.html',
                           total_complaints=total_complaints,
                           pending_complaints=pending_complaints,
                           resolved_complaints=resolved_complaints,
                           emotions=emotions)


# =====================
# Admin Complaints
# =====================
@main.route('/admin/complaints')
@login_required(role="admin")
def admin_complaints():
    # Fetch only complaints that are NOT withdrawn
    complaints = db.session.query(Complaint).join(
        DetectionResults, Complaint.detect_id == DetectionResults.detect_id
    ).join(
        User, Complaint.user_id == User.user_id
    ).join(
        StudentProfile, StudentProfile.user_id == User.user_id
    ).filter(
        Complaint.complaint_status != 'withdrawn'
    ).add_columns(
        DetectionResults.primary_emo.label('emotion'),
        StudentProfile.full_name.label('user')
    ).all()

    # Build structured list with relevant fields
    complaint_list = []
    for c, emotion, user in complaints:
        complaint_list.append({
            "complaint_id": c.complaint_id,
            "complaint_status": c.complaint_status,
            "priority_level": c.priority_level,
            "submit_date": c.submit_date,
            "emotion": emotion,
            "user": user
        })

    # Sort: closed complaints last, then by submit_date descending
    sorted_complaints = sorted(
        complaint_list,
        key=lambda c: (c["complaint_status"] == "closed", -c["submit_date"].timestamp())
    )

    return render_template('admin/complaint.html', complaints=sorted_complaints)

# =====================
# Admin Alerts
# =====================
@main.route('/admin/alerts')
@login_required(role="admin")
def admin_alerts():
    # Define time threshold for 'read' alerts: 24 hours ago
    time_threshold = datetime.utcnow() - timedelta(hours=24)

    # Eager load detection and complaint, filter out old read alerts
    alerts = PriorityAlert.query.options(
        joinedload(PriorityAlert.detection).joinedload(DetectionResults.complaint)
    ).filter(
        (PriorityAlert.alert_status == 'active') |
         ((PriorityAlert.alert_status == 'read') & (PriorityAlert.alert_timestamp >= time_threshold))
    ).order_by(
        PriorityAlert.alert_status.desc(),  # 'read' after 'active'
        PriorityAlert.alert_timestamp.desc()
    ).all()

    # Prepare alert data, excluding withdrawn complaints
    alert_data = []
    for alert in alerts:
        detection = alert.detection
        complaint = detection.complaint if detection else None

        # Skip if complaint is withdrawn
        if complaint and complaint.complaint_status == 'withdrawn':
            continue

        alert_data.append({
            "alert": alert,
            "detection": detection,
            "complaint": complaint,
        })

    # Optional: sort to prioritize active alerts
    alert_data = sorted(alert_data, key=lambda x: x["alert"].alert_status != 'active')

    return render_template('admin/alert_admin.html', alert_data=alert_data)


# ===========================
# Admin: alert / reply / status / report
# ===========================
@main.route("/update_alert_status/<int:alert_id>", methods=["POST"])
@login_required(role="admin")  # security fix: was open to anyone
def update_alert_status(alert_id):
    alert = db.get_or_404(PriorityAlert, alert_id)
    if alert.alert_status != "active":
        return jsonify({"success": False, "message": "Alert is already marked as read."}), 400
    if (request.get_json(silent=True) or {}).get("status") != "read":
        return jsonify({"success": False, "message": "Invalid status."}), 400
    alert.alert_status = "read"
    db.session.commit()
    return jsonify({"success": True, "message": "Alert status updated."})


@main.route("/send_reply/<int:complaint_id>", methods=["POST"])
@login_required(role="admin")
def send_reply(complaint_id):
    reply_text = ((request.get_json(silent=True) or {}).get("reply") or "").strip()
    if not reply_text:
        return jsonify({"error": "Reply text cannot be empty"}), 400
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        return jsonify({"error": "Complaint not found"}), 404
    complaint.actions = reply_text
    db.session.add(Notification(user_id=complaint.user_id, complaint_id=complaint_id,
                                message="Student Affairs replied to your complaint."))
    db.session.commit()
    return jsonify({"message": "Reply saved"})


@main.route("/admin/update_status/<int:complaint_id>", methods=["POST"])
@login_required(role="admin")
def update_complaint_status(complaint_id):
    data = request.get_json(silent=True) or {}
    new_status = data.get("status")
    if new_status not in ADMIN_SETTABLE_STATUSES:  # was unvalidated -> DB error / 500
        return jsonify({"error": f"Status must be one of {ADMIN_SETTABLE_STATUSES}"}), 400
    complaint = db.session.get(Complaint, complaint_id)
    if not complaint:
        return jsonify({"error": "Complaint not found"}), 404
    if complaint.complaint_status in ("closed", "withdrawn"):
        return jsonify({"error": f"Cannot update a {complaint.complaint_status} complaint"}), 403

    old_status = complaint.complaint_status
    complaint.complaint_status = new_status
    complaint.resolved_at = datetime.utcnow() if new_status == "resolved" else None
    db.session.add(CaseHistory(complaint_id=complaint_id, changed_by=session["user_id"],
                               field_changed="complaint_status", old_value=old_status,
                               new_value=new_status, notes=data.get("notes", "")))
    db.session.add(Notification(user_id=complaint.user_id, complaint_id=complaint_id,
                                message=f"Your complaint status has been updated to '{new_status}'."))
    db.session.commit()
    return jsonify({"message": "Status updated successfully"}), 200


@main.route("/admin/report/<int:complaint_id>")
@login_required(role="admin")  # security fix: reports with student PII were public
def download_report(complaint_id):
    from app.routes.model_routes import report_path_for
    complaint = db.get_or_404(Complaint, complaint_id)
    path = report_path_for(complaint_id)
    if not os.path.exists(path):
        # Rebuild from the database (no transcript: the raw audio is not kept).
        student = StudentProfile.query.filter_by(user_id=complaint.user_id).first()
        detection = db.session.get(DetectionResults, complaint.detect_id)
        if not student or not detection:
            abort(404, description="Case data not found")
        generate_report(student=student, complaint=complaint, detection=detection, report_path=path,
                        logo_path=os.path.join(current_app.static_folder, "images", "logo.png"))
        if not CaseReport.query.filter_by(complaint_id=complaint_id).first():
            db.session.add(CaseReport(complaint_id=complaint_id, pdf_generated=True))
            db.session.commit()
    as_attachment = request.args.get("download", "true") == "true"
    return send_file(path, as_attachment=as_attachment, mimetype="application/pdf",
                     download_name=f"complaint_{complaint_id}_report.pdf")
