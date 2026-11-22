"""
routes/tools_api.py
====================
REST API Blueprint for tool management.

All endpoints return ``application/json``.  Business logic stays inside
``core/``; this module is strictly a thin HTTP adapter.

Endpoints
---------
GET  /api/tools/status
    Return live detection status for all tools and dependency checks.

GET  /api/tools/check/<name>
    Re-detect a single tool and return its current status.

POST /api/tools/install/<name>
    Install a tool.  Body JSON: ``{"confirmed": true}`` required to execute.
    Omit or pass ``{"dry_run": true}`` for a preview.

POST /api/tools/update/<name>
    Update a tool.  Body JSON: ``{"confirmed": true}`` required to execute.
    Omit or pass ``{"dry_run": true}`` for a preview.

Error responses
---------------
All errors return JSON ``{"error": "<message>"}`` with an appropriate
HTTP status code:

  400  Bad Request     — invalid tool name, missing/malformed body
  404  Not Found       — unknown route
  500  Internal Error  — unexpected exception in a core module

Security
--------
- Tool names are validated against an explicit allowlist before any core
  function is called.
- Installation and update require ``confirmed: true`` in the request body;
  the route never passes ``confirmed=True`` without it.
- ``shell=False`` is enforced inside ``installer.py`` and ``updater.py``.
- No arbitrary command execution is possible through the API.
"""

from flask import Blueprint, jsonify, request

from core.config_manager import get_all_tools
from core.dependency_checker import check_all_dependencies, check_dependencies
from core.detector import detect_all_tools, detect_tool
from core.installer import INSTALL_SPECS, install_tool
from core.logger_setup import get_logger
from core.updater import UPDATE_SPECS, check_for_update, update_tool

log = get_logger(__name__)

tools_api_bp = Blueprint("tools_api", __name__, url_prefix="/api/tools")

# Allowlist: the union of tools handled by installer and updater.
_ALLOWED_TOOLS = frozenset(INSTALL_SPECS.keys()) | frozenset(UPDATE_SPECS.keys())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tool_not_found(name: str):
    """Return a 400 JSON error for an unknown tool name."""
    return jsonify({
        "error": (
            f"Unknown tool: '{name}'. "
            f"Supported tools: {sorted(_ALLOWED_TOOLS)}"
        )
    }), 400


def _json_body() -> dict:
    """
    Parse the request body as JSON.

    Returns an empty dict if the body is absent or not JSON — never raises.
    ``force=True`` lets us accept requests without an explicit
    ``Content-Type: application/json`` header, which is convenient for
    command-line testing with curl.
    """
    return request.get_json(force=True, silent=True) or {}


# ---------------------------------------------------------------------------
# GET /api/tools/status
# ---------------------------------------------------------------------------

@tools_api_bp.route("/status", methods=["GET"])
def tools_status():
    """
    Return live detection status for all supported tools.

    Calls ``detect_all_tools()`` and ``check_all_dependencies()`` and
    merges the results with the persisted config so the client has a
    single consolidated view.

    Response body (200)
    -------------------
    .. code-block:: json

        {
          "tools": {
            "ngspice": {
              "name": "ngspice",
              "display_name": "Ngspice",
              "installed": false,
              "installed_version": null,
              "install_path": null,
              "dependencies": { "all_satisfied": true, ... },
              "config": { ... }
            },
            ...
          },
          "timestamp": "2026-..."
        }
    """
    try:
        detections   = detect_all_tools()
        dep_reports  = check_all_dependencies()
        config_tools = get_all_tools()

        tools = {}
        for name in _ALLOWED_TOOLS:
            det  = detections.get(name, {})
            deps = dep_reports.get(name, {})
            cfg  = config_tools.get(name, {})
            tools[name] = {
                "name":              name,
                "display_name":      det.get("display_name") or cfg.get("display_name", name.title()),
                "installed":         det.get("installed", False),
                "installed_version": det.get("installed_version"),
                "install_path":      det.get("install_path"),
                "error":             det.get("error"),
                "dependencies":      deps,
                "config":            cfg,
            }

        from datetime import datetime, timezone
        return jsonify({
            "tools":     tools,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }), 200

    except Exception as exc:  # pragma: no cover — unexpected server fault
        log.exception("tools_status: unexpected error: %s", exc)
        return jsonify({"error": "Internal server error."}), 500


# ---------------------------------------------------------------------------
# GET /api/tools/check/<name>
# ---------------------------------------------------------------------------

@tools_api_bp.route("/check/<name>", methods=["GET"])
def tool_check(name: str):
    """
    Re-detect a single tool and return its current status.

    Parameters
    ----------
    name : str  (URL segment)
        Tool name — ``"ngspice"`` or ``"kicad"``.

    Response body (200)
    -------------------
    .. code-block:: json

        {
          "name": "ngspice",
          "display_name": "Ngspice",
          "installed": false,
          "installed_version": null,
          "install_path": null,
          "error": null,
          "dependencies": { ... },
          "update_check": { ... }
        }
    """
    name = name.lower().strip()
    if name not in _ALLOWED_TOOLS:
        return _tool_not_found(name)

    try:
        det        = detect_tool(name)
        deps       = check_dependencies(name)
        upd_check  = check_for_update(name)

        return jsonify({
            "name":              name,
            "display_name":      det.get("display_name", name.title()),
            "installed":         det.get("installed", False),
            "installed_version": det.get("installed_version"),
            "install_path":      det.get("install_path"),
            "error":             det.get("error"),
            "dependencies":      deps,
            "update_check":      upd_check,
        }), 200

    except Exception as exc:  # pragma: no cover
        log.exception("tool_check(%s): unexpected error: %s", name, exc)
        return jsonify({"error": "Internal server error."}), 500


# ---------------------------------------------------------------------------
# POST /api/tools/install/<name>
# ---------------------------------------------------------------------------

@tools_api_bp.route("/install/<name>", methods=["POST"])
def tool_install(name: str):
    """
    Install a tool.

    Request body (JSON, optional)
    ------------------------------
    ``confirmed`` : bool
        Pass ``true`` to execute the installation.  Any other value (or
        omitting the key) triggers a preview (``dry_run`` mode) which
        returns the command that *would* be run without touching the system.
    ``dry_run`` : bool
        Pass ``true`` to explicitly request a preview; overrides
        ``confirmed``.

    Response body (200)
    -------------------
    The dict returned by ``installer.install_tool()`` — see that function's
    docstring for the full field list.

    Security
    --------
    Installation is never executed unless the parsed ``confirmed`` value is
    exactly Python ``True``.  This route never passes ``confirmed=True``
    without reading it from the request body.

    Parameters
    ----------
    name : str  (URL segment)
    """
    name = name.lower().strip()
    if name not in _ALLOWED_TOOLS:
        return _tool_not_found(name)

    body      = _json_body()
    confirmed = body.get("confirmed", False) is True
    dry_run   = body.get("dry_run",   False) is True

    log.info(
        "POST /api/tools/install/%s  confirmed=%s  dry_run=%s",
        name, confirmed, dry_run,
    )

    try:
        result = install_tool(name, confirmed=confirmed, dry_run=dry_run)
        return jsonify(result), 200
    except Exception as exc:  # pragma: no cover
        log.exception("tool_install(%s): unexpected error: %s", name, exc)
        return jsonify({"error": "Internal server error."}), 500


# ---------------------------------------------------------------------------
# POST /api/tools/update/<name>
# ---------------------------------------------------------------------------

@tools_api_bp.route("/update/<name>", methods=["POST"])
def tool_update(name: str):
    """
    Update a tool.

    Request body (JSON, optional)
    ------------------------------
    ``confirmed`` : bool — pass ``true`` to execute the upgrade.
    ``dry_run``   : bool — pass ``true`` for a command preview.

    Response body (200)
    -------------------
    The dict returned by ``updater.update_tool()`` — see that function's
    docstring for the full field list.

    Parameters
    ----------
    name : str  (URL segment)
    """
    name = name.lower().strip()
    if name not in _ALLOWED_TOOLS:
        return _tool_not_found(name)

    body      = _json_body()
    confirmed = body.get("confirmed", False) is True
    dry_run   = body.get("dry_run",   False) is True

    log.info(
        "POST /api/tools/update/%s  confirmed=%s  dry_run=%s",
        name, confirmed, dry_run,
    )

    try:
        result = update_tool(name, confirmed=confirmed, dry_run=dry_run)
        return jsonify(result), 200
    except Exception as exc:  # pragma: no cover
        log.exception("tool_update(%s): unexpected error: %s", name, exc)
        return jsonify({"error": "Internal server error."}), 500
