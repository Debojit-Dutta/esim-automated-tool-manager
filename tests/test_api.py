"""
tests/test_api.py
==================
Flask API tests for Phase 6.

Uses Flask's built-in test client (``app.test_client()``) together with
``unittest.mock.patch`` to intercept all core-module calls.  No real
subprocess, installer, or updater operations are performed.

Test coverage
-------------
- GET  /                           → 200 HTML
- GET  /api/tools/status           → structure, field types
- GET  /api/tools/check/<name>     → valid name, invalid name
- POST /api/tools/install/<name>   → dry_run, not_confirmed, confirmed,
                                     invalid name, missing body
- POST /api/tools/update/<name>    → dry_run, not_confirmed, confirmed,
                                     invalid name, missing body
- GET  /api/logs                   → default lines, custom lines, bad param
- GET  /api/logs/stream            → content-type, first chunk
- Security invariants              → allowlist, confirmed gate
"""

import json
import pytest
from unittest.mock import MagicMock, patch

from app import create_app

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def client():
    """Return a Flask test client with TESTING=True."""
    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


# ---------------------------------------------------------------------------
# Shared fake core responses
# ---------------------------------------------------------------------------

def _fake_detect_all():
    return {
        "ngspice": {
            "name": "ngspice", "display_name": "Ngspice",
            "installed": False, "installed_version": None,
            "install_path": None, "error": None,
        },
        "kicad": {
            "name": "kicad", "display_name": "KiCad",
            "installed": False, "installed_version": None,
            "install_path": None, "error": None,
        },
    }

def _fake_detect_tool(name):
    return {
        "name": name, "display_name": name.title(),
        "installed": False, "installed_version": None,
        "install_path": None, "error": None,
    }

def _fake_check_all_deps():
    return {
        "ngspice": {"tool_name": "ngspice", "all_satisfied": True,
                    "tool_deps": [], "system_deps": [], "error": None},
        "kicad":   {"tool_name": "kicad",   "all_satisfied": True,
                    "tool_deps": [], "system_deps": [], "error": None},
    }

def _fake_check_deps(name):
    return {"tool_name": name, "all_satisfied": True,
            "tool_deps": [], "system_deps": [], "error": None}

def _fake_check_update(name):
    return {"tool_name": name, "display_name": name.title(),
            "installed_version": None, "latest_version": None,
            "update_available": False, "package_manager": None,
            "error": f"{name.title()} is not installed.", "timestamp": "2026-T"}

def _fake_get_all_tools():
    return {
        "ngspice": {"display_name": "Ngspice", "installed": False},
        "kicad":   {"display_name": "KiCad",   "installed": False},
    }

def _fake_install_dry(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "dry_run", "command": ["winget", "install", name],
            "package_manager": "winget", "return_code": None,
            "output": None, "verified": False, "error": None,
            "timestamp": "2026-T"}

def _fake_install_not_confirmed(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "not_confirmed", "command": ["winget", "install", name],
            "package_manager": "winget", "return_code": None,
            "output": None, "verified": False,
            "error": "Installation requires confirmed=True.",
            "timestamp": "2026-T"}

def _fake_install_success(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "success", "command": ["winget", "install", name],
            "package_manager": "winget", "return_code": 0,
            "output": "Done", "verified": True, "error": None,
            "timestamp": "2026-T"}

def _fake_update_dry(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "dry_run", "command": ["winget", "upgrade", name],
            "package_manager": "winget", "return_code": None,
            "output": None, "verified": False, "error": None,
            "timestamp": "2026-T"}

def _fake_update_not_confirmed(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "not_confirmed", "command": ["winget", "upgrade", name],
            "package_manager": "winget", "return_code": None,
            "output": None, "verified": False,
            "error": "Update requires confirmed=True.",
            "timestamp": "2026-T"}

def _fake_update_success(name, *, confirmed=False, dry_run=False):
    return {"tool_name": name, "display_name": name.title(),
            "status": "success", "command": ["winget", "upgrade", name],
            "package_manager": "winget", "return_code": 0,
            "output": "Done", "verified": True, "error": None,
            "timestamp": "2026-T"}


# ===========================================================================
# GET /  — dashboard
# ===========================================================================

class TestDashboard:

    def test_root_returns_200(self, client):
        resp = client.get("/")
        assert resp.status_code == 200

    def test_root_returns_html(self, client):
        resp = client.get("/")
        assert b"eSim" in resp.data or b"html" in resp.data.lower()

    def test_root_content_type_html(self, client):
        resp = client.get("/")
        assert "text/html" in resp.content_type


# ===========================================================================
# GET /api/tools/status
# ===========================================================================

class TestToolsStatus:

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_200(self, m_det, m_dep, m_cfg, client):
        resp = client.get("/api/tools/status")
        assert resp.status_code == 200

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_json_content_type(self, m_det, m_dep, m_cfg, client):
        resp = client.get("/api/tools/status")
        assert resp.content_type == "application/json"

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_has_tools_key(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        assert "tools" in data

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_has_timestamp(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        assert "timestamp" in data
        assert "T" in data["timestamp"]

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_contains_ngspice(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        assert "ngspice" in data["tools"]

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_contains_kicad(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        assert "kicad" in data["tools"]

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_tool_has_required_fields(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        for field in ("name", "display_name", "installed",
                      "installed_version", "dependencies"):
            assert field in data["tools"]["ngspice"], f"Missing field: {field}"

    @patch("routes.tools_api.get_all_tools",        side_effect=lambda: _fake_get_all_tools())
    @patch("routes.tools_api.check_all_dependencies", side_effect=lambda: _fake_check_all_deps())
    @patch("routes.tools_api.detect_all_tools",      side_effect=lambda: _fake_detect_all())
    def test_status_installed_is_bool(self, m_det, m_dep, m_cfg, client):
        data = client.get("/api/tools/status").get_json()
        assert isinstance(data["tools"]["ngspice"]["installed"], bool)


# ===========================================================================
# GET /api/tools/check/<name>
# ===========================================================================

class TestToolCheck:

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_ngspice_200(self, m_det, m_dep, m_upd, client):
        resp = client.get("/api/tools/check/ngspice")
        assert resp.status_code == 200

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_kicad_200(self, m_det, m_dep, m_upd, client):
        resp = client.get("/api/tools/check/kicad")
        assert resp.status_code == 200

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_has_name_field(self, m_det, m_dep, m_upd, client):
        data = client.get("/api/tools/check/ngspice").get_json()
        assert data["name"] == "ngspice"

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_has_dependencies(self, m_det, m_dep, m_upd, client):
        data = client.get("/api/tools/check/ngspice").get_json()
        assert "dependencies" in data

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_has_update_check(self, m_det, m_dep, m_upd, client):
        data = client.get("/api/tools/check/ngspice").get_json()
        assert "update_check" in data

    def test_check_unknown_tool_400(self, client):
        resp = client.get("/api/tools/check/evil_tool")
        assert resp.status_code == 400

    def test_check_unknown_tool_error_message(self, client):
        data = client.get("/api/tools/check/evil_tool").get_json()
        assert "error" in data
        assert "evil_tool" in data["error"]

    @patch("routes.tools_api.check_for_update",   side_effect=_fake_check_update)
    @patch("routes.tools_api.check_dependencies", side_effect=_fake_check_deps)
    @patch("routes.tools_api.detect_tool",        side_effect=_fake_detect_tool)
    def test_check_case_insensitive_name(self, m_det, m_dep, m_upd, client):
        """URL names must be normalised to lowercase."""
        resp = client.get("/api/tools/check/NGSPICE")
        assert resp.status_code == 200


# ===========================================================================
# POST /api/tools/install/<name>
# ===========================================================================

class TestToolInstall:

    # ── dry_run (no body → default confirmed=False) ─────────────────────────

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_install_no_body_returns_200(self, mock_install, client):
        resp = client.post("/api/tools/install/ngspice")
        assert resp.status_code == 200

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_install_no_body_not_confirmed(self, mock_install, client):
        data = client.post("/api/tools/install/ngspice").get_json()
        assert data["status"] == "not_confirmed"

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_dry)
    def test_install_dry_run_true(self, mock_install, client):
        resp = client.post(
            "/api/tools/install/ngspice",
            json={"dry_run": True},
        )
        data = resp.get_json()
        assert data["status"] == "dry_run"
        # Verify the route forwarded dry_run=True to install_tool
        _, kwargs = mock_install.call_args
        assert kwargs.get("dry_run") is True

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_dry)
    def test_install_dry_run_no_subprocess(self, mock_install, client):
        """With dry_run=True the route must pass dry_run to install_tool, not confirmed."""
        client.post("/api/tools/install/ngspice", json={"dry_run": True})
        _, kwargs = mock_install.call_args
        assert kwargs.get("confirmed") is False

    # ── confirmed=True ───────────────────────────────────────────────────────

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_success)
    def test_install_confirmed_true(self, mock_install, client):
        resp = client.post(
            "/api/tools/install/ngspice",
            json={"confirmed": True},
        )
        data = resp.get_json()
        assert data["status"] == "success"
        _, kwargs = mock_install.call_args
        assert kwargs.get("confirmed") is True

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_success)
    def test_install_confirmed_string_not_trusted(self, mock_install, client):
        """
        confirmed='true' (string) must NOT be treated as confirmed=True.
        Only the boolean true is accepted.
        """
        client.post("/api/tools/install/ngspice", json={"confirmed": "true"})
        _, kwargs = mock_install.call_args
        assert kwargs.get("confirmed") is False

    # ── invalid tool name ────────────────────────────────────────────────────

    def test_install_unknown_tool_400(self, client):
        resp = client.post("/api/tools/install/evil_tool")
        assert resp.status_code == 400

    def test_install_unknown_tool_error_field(self, client):
        data = client.post("/api/tools/install/evil_tool").get_json()
        assert "error" in data

    def test_install_unknown_tool_no_core_called(self, client):
        with patch("routes.tools_api.install_tool") as mock_install:
            client.post("/api/tools/install/evil_tool")
        mock_install.assert_not_called()

    # ── malformed / absent body ──────────────────────────────────────────────

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_install_no_json_body_safe(self, mock_install, client):
        """A POST with no body must still work (defaults to not_confirmed)."""
        resp = client.post("/api/tools/install/ngspice",
                           content_type="application/json")
        assert resp.status_code == 200

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_install_plaintext_body_safe(self, mock_install, client):
        """A POST with a plain-text body must not crash."""
        resp = client.post("/api/tools/install/ngspice",
                           data="not json", content_type="text/plain")
        assert resp.status_code == 200

    # ── case insensitivity ───────────────────────────────────────────────────

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_install_uppercase_name_normalised(self, mock_install, client):
        resp = client.post("/api/tools/install/KICAD")
        assert resp.status_code == 200


# ===========================================================================
# POST /api/tools/update/<name>
# ===========================================================================

class TestToolUpdate:

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_not_confirmed)
    def test_update_no_body_not_confirmed(self, mock_update, client):
        data = client.post("/api/tools/update/ngspice").get_json()
        assert data["status"] == "not_confirmed"

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_dry)
    def test_update_dry_run_status(self, mock_update, client):
        data = client.post("/api/tools/update/ngspice",
                           json={"dry_run": True}).get_json()
        assert data["status"] == "dry_run"

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_dry)
    def test_update_dry_run_flag_forwarded(self, mock_update, client):
        client.post("/api/tools/update/kicad", json={"dry_run": True})
        _, kwargs = mock_update.call_args
        assert kwargs.get("dry_run") is True

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_success)
    def test_update_confirmed_true(self, mock_update, client):
        data = client.post("/api/tools/update/ngspice",
                           json={"confirmed": True}).get_json()
        assert data["status"] == "success"
        _, kwargs = mock_update.call_args
        assert kwargs.get("confirmed") is True

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_success)
    def test_update_confirmed_string_not_trusted(self, mock_update, client):
        client.post("/api/tools/update/ngspice", json={"confirmed": "yes"})
        _, kwargs = mock_update.call_args
        assert kwargs.get("confirmed") is False

    def test_update_unknown_tool_400(self, client):
        resp = client.post("/api/tools/update/evil_tool")
        assert resp.status_code == 400

    def test_update_unknown_tool_no_core_called(self, client):
        with patch("routes.tools_api.update_tool") as mock_update:
            client.post("/api/tools/update/evil_tool")
        mock_update.assert_not_called()

    @patch("routes.tools_api.update_tool", side_effect=_fake_update_not_confirmed)
    def test_update_200_on_valid_tool(self, mock_update, client):
        resp = client.post("/api/tools/update/kicad")
        assert resp.status_code == 200


# ===========================================================================
# GET /api/logs
# ===========================================================================

class TestGetLogs:

    @patch("routes.logs_api._tail_file", return_value=["line1", "line2", "line3"])
    def test_logs_200(self, mock_tail, client):
        resp = client.get("/api/logs")
        assert resp.status_code == 200

    @patch("routes.logs_api._tail_file", return_value=["line1", "line2"])
    def test_logs_json_content_type(self, mock_tail, client):
        resp = client.get("/api/logs")
        assert resp.content_type == "application/json"

    @patch("routes.logs_api._tail_file", return_value=["a", "b", "c"])
    def test_logs_has_lines_key(self, mock_tail, client):
        data = client.get("/api/logs").get_json()
        assert "lines" in data

    @patch("routes.logs_api._tail_file", return_value=["a", "b", "c"])
    def test_logs_has_count_key(self, mock_tail, client):
        data = client.get("/api/logs").get_json()
        assert data["count"] == 3

    @patch("routes.logs_api._tail_file", return_value=["a", "b", "c"])
    def test_logs_has_log_file_key(self, mock_tail, client):
        data = client.get("/api/logs").get_json()
        assert "log_file" in data

    @patch("routes.logs_api._tail_file", return_value=["a", "b"])
    def test_logs_default_100_lines_requested(self, mock_tail, client):
        client.get("/api/logs")
        mock_tail.assert_called_once()
        _, args = mock_tail.call_args[0], mock_tail.call_args
        # Second positional arg is n (the line count)
        assert mock_tail.call_args[0][1] == 100

    @patch("routes.logs_api._tail_file", return_value=["a"])
    def test_logs_custom_lines_param(self, mock_tail, client):
        client.get("/api/logs?lines=50")
        assert mock_tail.call_args[0][1] == 50

    def test_logs_invalid_lines_param_400(self, client):
        resp = client.get("/api/logs?lines=abc")
        assert resp.status_code == 400

    @patch("routes.logs_api._tail_file", return_value=["a"])
    def test_logs_lines_capped_at_max(self, mock_tail, client):
        """lines > 1000 must be silently capped to 1000."""
        client.get("/api/logs?lines=9999")
        assert mock_tail.call_args[0][1] == 1000

    @patch("routes.logs_api._tail_file", return_value=["a"])
    def test_logs_lines_min_1(self, mock_tail, client):
        """lines=0 or negative must be clamped to 1."""
        client.get("/api/logs?lines=0")
        assert mock_tail.call_args[0][1] == 1

    @patch("routes.logs_api._tail_file", return_value=[])
    def test_logs_empty_file_returns_empty_list(self, mock_tail, client):
        data = client.get("/api/logs").get_json()
        assert data["lines"] == []
        assert data["count"] == 0


# ===========================================================================
# GET /api/logs/stream
# ===========================================================================

class TestLogsStream:
    """
    Tests for GET /api/logs/stream.

    The endpoint returns a Server-Sent Events stream backed by an infinite
    generator.  The Flask test client drains the full response body before
    returning, which would block indefinitely.

    Strategy: replace the streaming generator entirely with a finite one
    via ``stream_with_context`` substitution.  We test only what the route
    sets up before the generator runs — headers and status code — by using
    Flask's ``response_wrapper`` to capture the response object without
    consuming the body.
    """

    def test_stream_content_type_sse(self, client):
        """The route must set Content-Type: text/event-stream."""
        # Substitute the infinite generator with a finite one that yields
        # one event and then stops.
        finite_gen = iter(["data: test line\n\n"])

        with patch("routes.logs_api._file_size", return_value=0), \
             patch("routes.logs_api.stream_with_context",
                   side_effect=lambda g: finite_gen):
            resp = client.get("/api/logs/stream")
        assert "text/event-stream" in resp.content_type

    def test_stream_200_status(self, client):
        """The route must return HTTP 200."""
        finite_gen = iter(["data: hello\n\n"])

        with patch("routes.logs_api._file_size", return_value=0), \
             patch("routes.logs_api.stream_with_context",
                   side_effect=lambda g: finite_gen):
            resp = client.get("/api/logs/stream")
        assert resp.status_code == 200


# ===========================================================================
# _tail_file helper
# ===========================================================================

class TestTailFile:

    def test_returns_empty_list_when_file_missing(self, tmp_path):
        from routes.logs_api import _tail_file
        result = _tail_file(str(tmp_path / "nofile.log"), 10)
        assert result == []

    def test_returns_last_n_lines(self, tmp_path):
        from routes.logs_api import _tail_file
        log_file = tmp_path / "app.log"
        log_file.write_text("\n".join(f"line{i}" for i in range(1, 21)))
        result = _tail_file(str(log_file), 5)
        assert result == [f"line{i}" for i in range(16, 21)]

    def test_returns_all_lines_when_n_exceeds_total(self, tmp_path):
        from routes.logs_api import _tail_file
        log_file = tmp_path / "app.log"
        log_file.write_text("a\nb\nc")
        result = _tail_file(str(log_file), 100)
        assert result == ["a", "b", "c"]

    def test_empty_file_returns_empty(self, tmp_path):
        from routes.logs_api import _tail_file
        log_file = tmp_path / "empty.log"
        log_file.write_text("")
        assert _tail_file(str(log_file), 10) == []


# ===========================================================================
# _read_new_lines helper
# ===========================================================================

class TestReadNewLines:

    def test_returns_empty_when_no_new_content(self, tmp_path):
        from routes.logs_api import _read_new_lines
        f = tmp_path / "app.log"
        f.write_text("existing\n")
        size = f.stat().st_size
        assert _read_new_lines(str(f), size) == []

    def test_returns_new_lines(self, tmp_path):
        from routes.logs_api import _read_new_lines
        f = tmp_path / "app.log"
        f.write_text("old\n")
        offset = f.stat().st_size
        with open(str(f), "a") as fh:
            fh.write("new_line\n")
        result = _read_new_lines(str(f), offset)
        assert "new_line" in result

    def test_returns_empty_when_file_missing(self, tmp_path):
        from routes.logs_api import _read_new_lines
        assert _read_new_lines(str(tmp_path / "gone.log"), 0) == []


# ===========================================================================
# Security invariants
# ===========================================================================

class TestSecurityInvariants:

    def test_install_allowlist_rejects_path_traversal(self, client):
        """../../etc/passwd must be rejected by the allowlist."""
        resp = client.post("/api/tools/install/../../etc/passwd")
        # Flask will return 404 for path segments with slashes; either 404
        # or 400 is acceptable — the key invariant is no install runs.
        assert resp.status_code in (400, 404)

    def test_update_allowlist_rejects_path_traversal(self, client):
        resp = client.post("/api/tools/update/../../etc/passwd")
        assert resp.status_code in (400, 404)

    def test_install_no_core_call_on_unknown_tool(self, client):
        with patch("routes.tools_api.install_tool") as m:
            client.post("/api/tools/install/evil")
        m.assert_not_called()

    def test_update_no_core_call_on_unknown_tool(self, client):
        with patch("routes.tools_api.update_tool") as m:
            client.post("/api/tools/update/evil")
        m.assert_not_called()

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_confirmed_string_true_does_not_install(self, mock_install, client):
        """
        JSON ``"confirmed": "true"`` (string) must never trigger an install.
        Only boolean ``true`` is accepted.
        """
        client.post("/api/tools/install/ngspice", json={"confirmed": "true"})
        _, kwargs = mock_install.call_args
        assert kwargs["confirmed"] is False

    @patch("routes.tools_api.install_tool", side_effect=_fake_install_not_confirmed)
    def test_confirmed_1_does_not_install(self, mock_install, client):
        """
        JSON ``"confirmed": 1`` (integer) must never trigger an install.
        Only the literal boolean ``true`` is accepted.
        """
        client.post("/api/tools/install/ngspice", json={"confirmed": 1})
        _, kwargs = mock_install.call_args
        assert kwargs["confirmed"] is False
