"""
app.py — eSim Automated Tool Manager
======================================
Flask application factory and entry point.

Usage
-----
Development server (Windows)::

    python app.py

Or via Flask CLI::

    set FLASK_APP=app.py
    flask run --host=127.0.0.1 --port=5000

Configuration
-------------
All runtime configuration is read from ``config.json`` via
``core.config_manager``.  Flask debug mode is **off** by default and must
be enabled explicitly by setting the environment variable
``ESIM_DEBUG=1`` before starting the server.

Architecture
------------
- ``app.py``              — creates the Flask instance, registers Blueprints
- ``routes/dashboard.py`` — serves the main HTML dashboard page
- ``routes/tools_api.py`` — REST API for tool status / install / update
- ``routes/logs_api.py``  — REST API for log access and SSE streaming
- ``core/``               — all business logic; Flask-independent
"""

import os

from flask import Flask

from core.logger_setup import get_logger
from routes.dashboard import dashboard_bp
from routes.logs_api import logs_api_bp
from routes.tools_api import tools_api_bp

log = get_logger(__name__)


def create_app() -> Flask:
    """
    Application factory.

    Creates and configures the Flask application, registers all Blueprints,
    and returns the app instance.  Keeping construction in a factory function
    makes the app testable without side-effects at import time.

    Returns
    -------
    Flask
        The configured application instance.
    """
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    # ── Secret key ────────────────────────────────────────────────────────────
    # Required by Flask internals (flash, session).  For this dev-only tool a
    # random bytes value is sufficient.  Override via ESIM_SECRET_KEY env var.
    app.secret_key = os.environ.get(
        "ESIM_SECRET_KEY",
        os.urandom(32),
    )

    # ── Debug mode ────────────────────────────────────────────────────────────
    # Off by default.  Set ESIM_DEBUG=1 to enable during development.
    app.debug = os.environ.get("ESIM_DEBUG", "0") == "1"

    # ── Blueprint registration ────────────────────────────────────────────────
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(tools_api_bp)
    app.register_blueprint(logs_api_bp)

    log.info(
        "eSim Tool Manager app created (debug=%s, pid=%d).",
        app.debug, os.getpid(),
    )
    return app


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

# Module-level app instance used by Flask CLI and direct ``python app.py``.
app = create_app()

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=os.environ.get("ESIM_DEBUG", "0") == "1",
    )
