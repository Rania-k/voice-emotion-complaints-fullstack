"""Local development entry point: `python run.py`.

For anything beyond local development use `flask db upgrade` + gunicorn
(see the Dockerfile).
"""
from app import create_app
from app.extensions import db

app = create_app()

if __name__ == "__main__":
    with app.app_context():
        db.create_all()  # convenience for first local run; use migrations in production
    app.run(host="127.0.0.1", port=5000, debug=app.config.get("DEBUG", False))
