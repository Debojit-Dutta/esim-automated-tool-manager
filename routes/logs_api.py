"""
routes/logs_api.py
===================
REST API Blueprint for log access.

Endpoints
---------
GET /api/logs
    Return the most recent log lines from the application log file as JSON.
    Query parameter ``lines`` (int, default 100) controls how many lines
    are returned.

GET /api/logs/stream
    Server-Sent Events (SSE) stream.  Tails the log file and pushes new
    lines to the browser as they arrive.  Used by the dashboard's live
    activity-log panel.

Design notes
------------
- ``/api/logs`` is a simple polling endpoint — safe, stateless.
- ``/api/logs/stream`` uses chunked streaming via Flask's
  ``Response(stream_with_context(...))`` — the connection stays open and
  new log lines are pushed as ``data: <line>\\n\\n`` SSE events.
- Both endpoints read the log file on disk; they never expose internal
  Python objects.
- Log file path is resolved from ``core.logger_setup`` constants so there
  is a single source of truth for the file location.
"""

import os
import time

from flask import Blueprint, Response, jsonify, request, stream_with_context

from core.logger_setup import get_logger

log = get_logger(__name__)

logs_api_bp = Blueprint("logs_api", __name__, url_prefix="/api/logs")

# Resolve the log file path the same way logger_setup does.
_LOGS_DIR  = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
_LOG_FILE  = os.path.join(_LOGS_DIR, "esim_tool_manager.log")

# SSE keep-alive interval — send a comment every N seconds so proxies
# and browsers don't close the connection on idle.
_SSE_KEEPALIVE_SECONDS = 15

# Maximum lines returned by /api/logs (caps the ``lines`` query param).
_MAX_LINES = 1000


# ---------------------------------------------------------------------------
# GET /api/logs
# ---------------------------------------------------------------------------

@logs_api_bp.route("", methods=["GET"])
def get_logs():
    """
    Return recent log lines as JSON.

    Query parameters
    ----------------
    lines : int, optional
        Number of lines to return from the end of the log file.
        Default 100, maximum 1000.

    Response body (200)
    -------------------
    .. code-block:: json

        {
          "lines": ["2026-... INFO ...", ...],
          "count": 42,
          "log_file": "logs/esim_tool_manager.log"
        }

    If the log file does not exist yet (application just started), ``lines``
    is an empty list and ``count`` is 0.
    """
    try:
        n = int(request.args.get("lines", 100))
    except (TypeError, ValueError):
        return jsonify({"error": "'lines' must be an integer."}), 400

    n = max(1, min(n, _MAX_LINES))

    lines = _tail_file(_LOG_FILE, n)
    return jsonify({
        "lines":    lines,
        "count":    len(lines),
        "log_file": os.path.relpath(_LOG_FILE),
    }), 200


# ---------------------------------------------------------------------------
# GET /api/logs/stream
# ---------------------------------------------------------------------------

@logs_api_bp.route("/stream", methods=["GET"])
def stream_logs():
    """
    Server-Sent Events stream of log file tail.

    The browser connects once and receives new log lines in real time as
    they are written to the log file.  Each SSE event has the form::

        data: <log line>\\n\\n

    Keep-alive comment events (``:``) are sent every
    ``_SSE_KEEPALIVE_SECONDS`` seconds so the connection is not dropped by
    proxies or browsers.

    The client should use the browser ``EventSource`` API or any SSE
    library.  The stream runs until the client disconnects.

    Response
    --------
    ``Content-Type: text/event-stream``
    HTTP 200, chunked transfer.
    """
    def _generate():
        # Start from the current end of the file so we only send *new* lines.
        offset = _file_size(_LOG_FILE)
        last_keepalive = time.monotonic()

        while True:
            new_lines = _read_new_lines(_LOG_FILE, offset)
            if new_lines:
                for line in new_lines:
                    yield f"data: {line}\n\n"
                offset += sum(len(l.encode()) + 1 for l in new_lines)
            else:
                # Send keep-alive if nothing new and interval elapsed.
                if time.monotonic() - last_keepalive >= _SSE_KEEPALIVE_SECONDS:
                    yield ": keep-alive\n\n"
                    last_keepalive = time.monotonic()

            time.sleep(0.5)

    return Response(
        stream_with_context(_generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":    "no-cache",
            "X-Accel-Buffering": "no",   # disable nginx buffering if behind proxy
        },
    )


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _tail_file(path: str, n: int) -> list:
    """
    Return the last *n* lines of *path* as a list of strings.

    Uses a memory-efficient approach that reads only the bytes needed.
    Returns an empty list if the file does not exist.
    """
    if not os.path.isfile(path):
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            # For small files just read all; for larger ones seek from end.
            fh.seek(0, 2)
            size = fh.tell()
            if size == 0:
                return []

            # Read the whole file if small, else seek back ~8 KB * n lines.
            block = min(size, 8192 * max(n, 1))
            fh.seek(max(0, size - block))
            content = fh.read()

        all_lines = content.splitlines()
        return all_lines[-n:]
    except OSError:
        return []


def _file_size(path: str) -> int:
    """Return the byte size of *path*, or 0 if it does not exist."""
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def _read_new_lines(path: str, offset: int) -> list:
    """
    Read any bytes appended to *path* since *offset* and return as lines.

    Returns an empty list if nothing new was written or the file is gone.
    """
    if not os.path.isfile(path):
        return []
    try:
        size = os.path.getsize(path)
        if size <= offset:
            return []
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            fh.seek(offset)
            new_content = fh.read()
        return [l for l in new_content.splitlines() if l.strip()]
    except OSError:
        return []
