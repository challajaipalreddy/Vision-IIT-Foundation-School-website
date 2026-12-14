"""Application factory, CLI commands, security config, and entry point."""

import os
import click
from flask import Flask, flash, jsonify, redirect, request, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from models import Admin, SiteSettings, db
from seed import DEFAULT_SETTINGS, seed_demo_data, seed_sample_data
from utils import MAX_UPLOAD_BYTES, sanitize_hex_color

csrf = CSRFProtect()


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)

    base_dir = os.path.abspath(os.path.dirname(__file__))
    instance_dir = os.path.join(base_dir, "instance")
    os.makedirs(instance_dir, exist_ok=True)

    secret_key = os.environ.get("SECRET_KEY")
    if not secret_key:
        # Safe fallback for local development; README instructs setting SECRET_KEY in production.
        secret_key = "dev-only-secret-key-set-SECRET_KEY-env-var"

    database_url = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(instance_dir, 'school.db')}"
    )
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    app.config.from_mapping(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        UPLOAD_FOLDER=os.path.join(base_dir, "static", "uploads"),
        MAX_CONTENT_LENGTH=MAX_UPLOAD_BYTES,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Set SESSION_COOKIE_SECURE=1 when serving over HTTPS in production.
        SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
    )

    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)

    # Register blueprints
    from routes.admin import admin_bp
    from routes.admin_fees import admin_fees_bp
    from routes.admin_students import admin_students_bp
    from routes.faculty import faculty_bp
    from routes.public import public_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(admin_students_bp)
    app.register_blueprint(admin_fees_bp)
    app.register_blueprint(faculty_bp)

    with app.app_context():
        _ensure_schema_updates()
        _bootstrap_production_defaults(app)

    @app.context_processor
    def inject_site_settings() -> dict:
        """Make school settings and accent color available to every template."""
        settings = dict(DEFAULT_SETTINGS)
        try:
            settings.update(SiteSettings.get_all_dict())
        except Exception:
            # Before `flask init-db` runs, tables may not exist yet.
            pass
        settings["accent_color"] = sanitize_hex_color(
            settings.get("accent_color", "#1F3A93")
        )
        return {"site_settings": settings}

    @app.errorhandler(413)
    def handle_file_too_large(_error):
        """Show a friendly error when an uploaded file exceeds 5 MB."""
        flash("Uploaded file is too large. Maximum allowed size is 5 MB.", "error")
        return redirect(request.referrer or url_for("public.index"))

    @app.errorhandler(CSRFError)
    def handle_csrf_error(_error):
        """Return clean JSON for AJAX requests or redirect with message on CSRF expiry."""
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return (
                jsonify(
                    {
                        "ok": False,
                        "message": "Session expired. Please refresh the page and try again.",
                    }
                ),
                400,
            )
        flash("Your session expired. Please submit the form again.", "error")
        return redirect(request.referrer or url_for("public.index"))

    @app.cli.command("init-db")
    def init_db_command() -> None:
        """Create database tables and seed initial sample data."""
        db.create_all()
        seed_sample_data(app.config["UPLOAD_FOLDER"])
        click.echo("Initialized database and seeded sample data for Vision IIT Foundation School.")

    @app.cli.command("seed-demo")
    def seed_demo_command() -> None:
        """Seed LKG to 10 (sections A & B, 10 Faker students/section), transfers, fees, and stops."""
        db.create_all()
        seed_sample_data(app.config["UPLOAD_FOLDER"])
        count = seed_demo_data()
        if count:
            click.echo(f"Seeded {count} demo students across LKG-10 (Sections A & B), fees, and stops.")
        else:
            click.echo("Demo students already exist; academic structure and fee defaults verified.")

    @app.cli.command("create-admin")
    def create_admin_command() -> None:
        """Create or update the single admin account interactively."""
        db.create_all()
        existing = Admin.query.first()
        if existing:
            if not click.confirm(
                f"An admin account ('{existing.username}') already exists. Replace its credentials?",
                default=False,
            ):
                click.echo("Aborted. Existing single admin account kept unchanged.")
                return

        username = click.prompt("Admin username", type=str).strip()
        if len(username) < 2:
            raise click.ClickException("Username must be at least 2 characters long.")

        password = click.prompt(
            "Admin password", hide_input=True, confirmation_prompt=True, type=str
        )
        if len(password) < 6:
            raise click.ClickException("Password must be at least 6 characters long.")

        if existing:
            existing.username = username
            existing.set_password(password)
        else:
            admin = Admin(username=username)
            admin.set_password(password)
            db.session.add(admin)

        db.session.commit()
        click.echo(f"Admin account '{username}' is ready.")

    return app


def _ensure_schema_updates() -> None:
    """Safely add new faculty columns and create any missing SQLite tables."""
    from sqlalchemy import inspect, text

    try:
        inspector = inspect(db.engine)
        if inspector.has_table("faculty"):
            existing_cols = {c["name"] for c in inspector.get_columns("faculty")}
            statements = []
            if "mobile" not in existing_cols:
                statements.append("ALTER TABLE faculty ADD COLUMN mobile VARCHAR(15)")
            if "teaching_level" not in existing_cols:
                statements.append(
                    "ALTER TABLE faculty ADD COLUMN teaching_level VARCHAR(20) NOT NULL DEFAULT 'primary'"
                )
            if "password_hash" not in existing_cols:
                statements.append("ALTER TABLE faculty ADD COLUMN password_hash VARCHAR(256)")
            if "must_change_password" not in existing_cols:
                statements.append(
                    "ALTER TABLE faculty ADD COLUMN must_change_password BOOLEAN NOT NULL DEFAULT 0"
                )
            for stmt in statements:
                db.session.execute(text(stmt))
            if statements:
                db.session.execute(
                    text("CREATE UNIQUE INDEX IF NOT EXISTS ix_faculty_mobile ON faculty (mobile)")
                )
                db.session.commit()
        db.create_all()

        # Seed default 8-period + Lunch Break bell schedule on first boot
        from models import QuestionPaperHeaderField, TimetablePeriod

        if TimetablePeriod.query.count() == 0:
            default_periods = [
                (1, "Period 1", "09:00 AM", "09:45 AM", False, 1),
                (2, "Period 2", "09:45 AM", "10:30 AM", False, 2),
                (3, "Period 3", "10:45 AM", "11:30 AM", False, 3),
                (4, "Period 4", "11:30 AM", "12:15 PM", False, 4),
                (0, "Lunch Break", "12:15 PM", "01:00 PM", True, 5),
                (5, "Period 5", "01:00 PM", "01:45 PM", False, 6),
                (6, "Period 6", "01:45 PM", "02:30 PM", False, 7),
                (7, "Period 7", "02:45 PM", "03:30 PM", False, 8),
                (8, "Period 8", "03:30 PM", "04:15 PM", False, 9),
            ]
            for p_no, lbl, st, et, brk, order in default_periods:
                db.session.add(
                    TimetablePeriod(
                        period_no=p_no,
                        label=lbl,
                        start_time=st,
                        end_time=et,
                        is_break=brk,
                        sort_order=order,
                    )
                )
            db.session.commit()

        # Seed default Student Name & Roll No header boxes for Question Papers
        if QuestionPaperHeaderField.query.count() == 0:
            default_qp_headers = [
                ("Student Name", "______________________________", 1),
                ("Roll No.", "___________________", 2),
            ]
            for lbl, val, order in default_qp_headers:
                db.session.add(
                    QuestionPaperHeaderField(
                        label=lbl, default_value=val, sort_order=order, is_active=True
                    )
                )
            db.session.commit()
    except Exception:
        db.session.rollback()


def _bootstrap_production_defaults(app: Flask) -> None:
    """Seed starter school data if DB is empty and optionally create initial Admin from env vars."""
    if app.config.get("TESTING"):
        return
    try:
        from models import ClassLevel

        if ClassLevel.query.count() == 0:
            seed_sample_data(app.config["UPLOAD_FOLDER"])

        env_user = (os.environ.get("ADMIN_USERNAME") or "").strip()
        env_pass = os.environ.get("ADMIN_PASSWORD") or ""
        force_sync = os.environ.get("ADMIN_SYNC", "0") == "1"
        if env_user and len(env_pass) >= 6:
            existing_admin = Admin.query.first()
            if existing_admin is None:
                admin = Admin(username=env_user)
                admin.set_password(env_pass)
                db.session.add(admin)
                db.session.commit()
            elif force_sync:
                existing_admin.username = env_user
                existing_admin.set_password(env_pass)
                db.session.commit()
    except Exception:
        db.session.rollback()


app = create_app()

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        seed_sample_data(app.config["UPLOAD_FOLDER"])
    app.run(debug=True)
