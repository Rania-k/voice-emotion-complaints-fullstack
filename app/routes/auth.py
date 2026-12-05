"""Session-based auth helpers shared by all blueprints."""
from functools import wraps

from flask import flash, jsonify, redirect, request, session, url_for


def _wants_json() -> bool:
    return request.is_json or request.path.startswith("/api/") or request.method in ("DELETE",)


def login_required(role: str | None = None):
    """Require a logged-in user, optionally with a given role ('student' or 'admin')."""
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                if _wants_json():
                    return jsonify({"error": "Unauthorized. Please log in."}), 401
                flash("Please log in first.", "warning")
                return redirect(url_for("main.login"))
            if role and session.get("user_role") != role:
                if _wants_json():
                    return jsonify({"error": "Forbidden."}), 403
                flash("Unauthorized access.", "danger")
                return redirect(url_for("main.login"))
            return view(*args, **kwargs)
        return wrapper
    return decorator
