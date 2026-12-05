"""Emotion-aware student complaint system: Flask application factory."""
import logging
import os

import click
from flask import Flask
from werkzeug.security import generate_password_hash

from app.config import CONFIGS
from app.extensions import db, migrate


def create_app(config_name: str | None = None, **overrides) -> Flask:
    config_name = config_name or os.getenv("APP_ENV", "development")
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(CONFIGS[config_name])
    app.config.update(overrides)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY is not set. Copy .env.example to .env and fill it in.")

    logging.basicConfig(level=logging.INFO)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["REPORT_FOLDER"], exist_ok=True)

    db.init_app(app)
    from app import models  # noqa: F401  (register tables with SQLAlchemy)
    migrate.init_app(app, db, directory=os.path.join(os.path.dirname(app.root_path), "migrations"))

    from app.routes.main_routes import main
    from app.routes.model_routes import api_bp
    app.register_blueprint(main)
    app.register_blueprint(api_bp)

    _register_cli(app)
    return app


def _register_cli(app: Flask) -> None:
    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(email: str, password: str) -> None:
        """Create a Student Affairs admin account."""
        from app.models import User
        if User.query.filter_by(email=email).first():
            click.echo("An account with this email already exists.")
            return
        db.session.add(User(email=email, password_hash=generate_password_hash(password),
                            role="admin", is_active=True))
        db.session.commit()
        click.echo(f"Admin {email} created.")

    @app.cli.command("seed-demo")
    def seed_demo() -> None:
        """Fill the database with synthetic demo data (fake students, no real audio)."""
        from app.seed import seed_demo_data
        counts = seed_demo_data()
        click.echo(f"Seeded: {counts}")
