"""
routes/dashboard.py
====================
Blueprint that serves the main HTML dashboard page.

A single route ``GET /`` renders ``templates/index.html``.
The frontend JavaScript fetches live data from the ``/api/`` endpoints
provided by ``tools_api_bp`` and ``logs_api_bp``; this route only
delivers the HTML shell.
"""

from flask import Blueprint, render_template

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def index():
    """
    Serve the main dashboard HTML page.

    The page itself is a static HTML shell; all dynamic content is loaded
    by the JavaScript in ``static/js/dashboard.js`` via REST API calls.

    Returns
    -------
    str
        Rendered HTML from ``templates/index.html``.
    """
    return render_template("index.html")
