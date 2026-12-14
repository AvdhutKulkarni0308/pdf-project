"""
app/__init__.py
~~~~~~~~~~~~~~~
Application factory.  Call create_app() to get a configured Flask instance.
"""

import logging
import os

from flask import Flask, render_template

from config import get_config
from app.api import register_blueprints
from app.errors import register_error_handlers
from app.extensions import scheduler
from app.core.cleanup import cleanup_old_files


def create_app(config_name: str = None) -> Flask:
    """Create and configure the Flask application."""

    app = Flask(
        __name__,
        # Keep templates and static at the project root (not inside app/)
        template_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), "templates"),
        static_folder=os.path.join(os.path.dirname(os.path.dirname(__file__)), "static"),
    )

    # ── Configuration ────────────────────────────────────────────────────────
    app.config.from_object(get_config(config_name))

    # Guard: refuse to start in production without a real SECRET_KEY
    if not app.config.get("DEBUG") and not app.config.get("SECRET_KEY"):
        raise RuntimeError(
            "SECRET_KEY environment variable is not set. "
            "Set it before starting the application in production."
        )

    # ── Logging ──────────────────────────────────────────────────────────────
    log_level = logging.DEBUG if app.config.get("DEBUG") else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # ── Storage directories ───────────────────────────────────────────────────
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["RESULT_FOLDER"], exist_ok=True)

    # ── Blueprints & error handlers ───────────────────────────────────────────
    register_blueprints(app)
    register_error_handlers(app)

    # ── Index page ────────────────────────────────────────────────────────────
    @app.route("/")
    def index():
        return render_template("index.html")

    # ── Background cleanup scheduler ──────────────────────────────────────────
    if not app.config.get("TESTING"):
        upload_folder  = app.config["UPLOAD_FOLDER"]
        result_folder  = app.config["RESULT_FOLDER"]
        max_age        = app.config["CLEANUP_MAX_AGE_SECONDS"]
        interval_mins  = app.config["CLEANUP_INTERVAL_MINUTES"]

        def _cleanup_job():
            cleanup_old_files(upload_folder, result_folder, max_age_seconds=max_age)

        scheduler.add_job(_cleanup_job, "interval", minutes=interval_mins, id="file_cleanup", replace_existing=True)

        if not scheduler.running:
            scheduler.start()
            app.logger.info("Background cleanup scheduler started (every %d min).", interval_mins)

    return app
