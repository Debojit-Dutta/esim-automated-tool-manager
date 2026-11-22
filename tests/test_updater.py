"""
tests/test_updater.py
======================
Unit tests for core/updater.py.

Mocking strategy
-----------------
- ``core.updater.subprocess.run``     — never executes real processes.
- ``core.updater.shutil.which``       — never inspects the real filesystem.
- ``core.updater.detect_tool``        — returns controlled detection results.
- ``core.updater.update_tool_config`` — prevents writes to config.json.
- ``core.updater._get_platform_key``  — forces platform for cross-platform tests.
- ``core.updater._probe_package_manager`` — prevents real probes.

Security invariants tested
---------------------------
1. Unknown tool names are rejected before any subprocess call.
2. Upgrade is never executed without confirmed=True.
3. dry_run=True never calls subprocess.run.
4. shell=False is verified on every subprocess.run call.
5. No test triggers a real upgrade or query command.
"""

import subprocess
import pytest
from unittest.mock import patch, MagicMock

import core.updater as upd

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

WINGET_PATH = r"C:\Windows\System32\winget.exe"
APT_PATH    = "/usr/bin/apt-get"


def _make_proc(returncode=0, stdout="", stderr=""):
    """Return a fake subprocess.CompletedProcess."""
    m = MagicMock(spec=subprocess.CompletedProcess)
    m.returncode = returncode
    m.stdout     = stdout
    m.stderr     = stderr
    return m


def _fake_detect_installed(tool_name):
    return {
        "name": tool_name, "installed": True,
        "install_path": f"/usr/bin/{tool_name}",
        "installed_version": "36", "error": None,
    }


def _fake_detect_missing(tool_name):
    return {
        "name": tool_name, "installed": False,
        "install_path": None, "installed_version": None, "error": None,
    }


# ===========================================================================
# check_for_update — unknown tool
# ===========================================================================

class TestCheckForUpdateUnknown:

    def test_unknown_tool_has_error(self):
        result = upd.check_for_update("evil_tool")
        assert result["error"] is not None
        assert "evil_tool" in result["error"]

    def test_unknown_tool_no_subprocess(self):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.check_for_update("evil_tool")
        mock_run.assert_not_called()

    def test_has_all_check_keys(self):
        result = upd.check_for_update("evil_tool")
        for key in ("tool_name", "display_name", "installed_version",
                    "latest_version", "update_available",
                    "package_manager", "error", "timestamp"):
            assert key in result, f"Missing key: {key}"

    def test_update_available_false_for_unknown(self):
        result = upd.check_for_update("evil_tool")
        assert result["update_available"] is False

    def test_timestamp_is_iso8601(self):
        result = upd.check_for_update("evil_tool")
        assert "T" in result["timestamp"]


# ===========================================================================
# check_for_update — tool not installed
# ===========================================================================

class TestCheckForUpdateNotInstalled:

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_error_when_not_installed(self, mock_detect):
        result = upd.check_for_update("ngspice")
        assert result["error"] is not None
        assert "not installed" in result["error"].lower()

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_update_available_false_when_not_installed(self, mock_detect):
        result = upd.check_for_update("ngspice")
        assert result["update_available"] is False

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_no_subprocess_when_not_installed(self, mock_detect):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.check_for_update("ngspice")
        mock_run.assert_not_called()


# ===========================================================================
# check_for_update — no package manager
# ===========================================================================

class TestCheckForUpdateNoPackageManager:

    @patch("core.updater.shutil.which", return_value=None)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_error_when_no_pm(self, mock_detect, mock_which):
        result = upd.check_for_update("ngspice")
        assert result["error"] is not None

    @patch("core.updater.shutil.which", return_value=None)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_update_available_false_when_no_pm(self, mock_detect, mock_which):
        result = upd.check_for_update("ngspice")
        assert result["update_available"] is False


# ===========================================================================
# check_for_update — update available
# ===========================================================================

class TestCheckForUpdateAvailable:

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_update_available_true(
        self, mock_detect, mock_plat, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            # Simulate winget show output with a newer version
            mock_run.return_value = _make_proc(
                returncode=0,
                stdout="Version: 40.0\n",
            )
            result = upd.check_for_update("ngspice")
        assert result["update_available"] is True
        assert result["latest_version"] == "40.0"
        assert result["installed_version"] == "36"

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_update_not_available_same_version(
        self, mock_detect, mock_plat, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            # Same version as installed
            mock_run.return_value = _make_proc(returncode=0, stdout="Version: 36\n")
            result = upd.check_for_update("ngspice")
        assert result["update_available"] is False

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_no_error_when_update_available(
        self, mock_detect, mock_plat, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0, stdout="Version: 40.0\n")
            result = upd.check_for_update("ngspice")
        assert result["error"] is None

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_package_manager_reported(
        self, mock_detect, mock_plat, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0, stdout="Version: 36\n")
            result = upd.check_for_update("ngspice")
        assert result["package_manager"] == "winget"


# ===========================================================================
# check_for_update — query subprocess fails
# ===========================================================================

class TestCheckForUpdateQueryFails:

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_latest_none_when_query_timeout(
        self, mock_detect, mock_plat, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="winget", timeout=30)
            result = upd.check_for_update("ngspice")
        assert result["latest_version"] is None
        assert result["update_available"] is False


# ===========================================================================
# update_tool — allowlist / unknown tool
# ===========================================================================

class TestUpdateToolAllowlist:

    def test_unknown_tool_returns_error(self):
        result = upd.update_tool("evil_tool")
        assert result["status"] == "error"
        assert "evil_tool" in result["error"]

    def test_unknown_tool_no_subprocess(self):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.update_tool("evil_tool")
        mock_run.assert_not_called()

    def test_has_all_update_result_keys(self):
        result = upd.update_tool("evil_tool")
        for key in ("tool_name", "display_name", "status", "command",
                    "package_manager", "return_code", "output",
                    "verified", "error", "timestamp"):
            assert key in result, f"Missing key: {key}"


# ===========================================================================
# update_tool — not installed
# ===========================================================================

class TestUpdateToolNotInstalled:

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_not_installed_returns_correct_status(self, mock_detect):
        result = upd.update_tool("ngspice")
        assert result["status"] == "not_installed"

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_not_installed_no_subprocess(self, mock_detect):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.update_tool("ngspice")
        mock_run.assert_not_called()

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_not_installed_has_error_message(self, mock_detect):
        result = upd.update_tool("ngspice")
        assert result["error"] is not None


# ===========================================================================
# update_tool — confirmation gate
# ===========================================================================

class TestUpdateToolConfirmationGate:

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_not_confirmed_status(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        result = upd.update_tool("ngspice")
        assert result["status"] == "not_confirmed"

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_not_confirmed_no_subprocess(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.update_tool("ngspice")
        mock_run.assert_not_called()

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_not_confirmed_has_error_message(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        result = upd.update_tool("ngspice")
        assert result["error"] is not None
        assert "confirmed=True" in result["error"]

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_not_confirmed_command_previewed(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        result = upd.update_tool("ngspice")
        assert result["command"] is not None
        assert isinstance(result["command"], list)


# ===========================================================================
# update_tool — dry_run
# ===========================================================================

class TestUpdateToolDryRun:

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_dry_run_status(self, mock_plat, mock_which, mock_probe):
        result = upd.update_tool("ngspice", dry_run=True)
        assert result["status"] == "dry_run"

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_dry_run_no_subprocess(self, mock_plat, mock_which, mock_probe):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.update_tool("ngspice", dry_run=True)
        mock_run.assert_not_called()

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_dry_run_command_contains_ngspice_id(
        self, mock_plat, mock_which, mock_probe
    ):
        result = upd.update_tool("ngspice", dry_run=True)
        assert result["command"] is not None
        assert "ngspice.ngspice" in " ".join(result["command"])

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_dry_run_command_contains_kicad_id(
        self, mock_plat, mock_which, mock_probe
    ):
        result = upd.update_tool("kicad", dry_run=True)
        assert "KiCad.KiCad" in " ".join(result["command"])

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=APT_PATH)
    @patch("core.updater._get_platform_key", return_value="linux")
    def test_dry_run_linux_uses_apt(self, mock_plat, mock_which, mock_probe):
        result = upd.update_tool("ngspice", dry_run=True)
        assert result["package_manager"] == "apt-get"

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_dry_run_command_contains_upgrade_verb(
        self, mock_plat, mock_which, mock_probe
    ):
        """The upgrade command must use 'upgrade', not 'install'."""
        result = upd.update_tool("ngspice", dry_run=True)
        cmd_str = " ".join(result["command"])
        assert "upgrade" in cmd_str


# ===========================================================================
# update_tool — no package manager
# ===========================================================================

class TestUpdateToolNoPackageManager:

    @patch("core.updater.shutil.which", return_value=None)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_no_pm_status(self, mock_detect, mock_which):
        result = upd.update_tool("ngspice")
        assert result["status"] == "no_package_manager"

    @patch("core.updater.shutil.which", return_value=None)
    @patch("core.updater.detect_tool", side_effect=_fake_detect_installed)
    def test_no_pm_no_subprocess(self, mock_detect, mock_which):
        with patch("core.updater.subprocess.run") as mock_run:
            upd.update_tool("ngspice")
        mock_run.assert_not_called()


# ===========================================================================
# update_tool — confirmed=True, success
# ===========================================================================

class TestUpdateToolSuccess:

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_success_status(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "40", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0, stdout="Success")
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["status"] == "success"

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_verified_true_after_success(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "40", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0)
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["verified"] is True

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_update_tool_config_called(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "40", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0)
        upd.update_tool("ngspice", confirmed=True)
        mock_update.assert_called_once()
        assert mock_update.call_args[0][0] == "ngspice"

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_shell_false_enforced(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            _fake_detect_installed("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=0)
        upd.update_tool("ngspice", confirmed=True)
        _, kwargs = mock_run.call_args
        assert kwargs.get("shell") is False


# ===========================================================================
# update_tool — confirmed=True, failure
# ===========================================================================

class TestUpdateToolFailure:

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_failed_status_on_nonzero_exit(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            _fake_detect_missing("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=1, stderr="Error")
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["status"] == "failed"

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_return_code_captured(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = [
            _fake_detect_installed("ngspice"),
            _fake_detect_missing("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=99)
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["return_code"] == 99

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_timeout_returns_failed(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = _fake_detect_installed
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="winget", timeout=600)
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["status"] == "failed"
        assert result["error"] is not None
        assert "timed out" in result["error"].lower()

    @patch("core.updater.update_tool_config")
    @patch("core.updater.detect_tool")
    @patch("core.updater.subprocess.run")
    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_file_not_found_returns_error(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        mock_detect.side_effect = _fake_detect_installed
        mock_run.side_effect = FileNotFoundError("No such file")
        result = upd.update_tool("ngspice", confirmed=True)
        assert result["status"] == "error"
        assert result["error"] is not None


# ===========================================================================
# get_latest_version
# ===========================================================================

class TestGetLatestVersion:

    def test_winget_parses_version(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(
                returncode=0, stdout="Version: 40.3\n"
            )
            version = upd.get_latest_version("ngspice", "winget", WINGET_PATH)
        assert version == "40.3"

    def test_apt_parses_candidate(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(
                returncode=0,
                stdout="Installed: 36\nCandidate: 40+1-1ubuntu2\n",
            )
            version = upd.get_latest_version("ngspice", "apt-get", APT_PATH)
        assert version == "40+1-1ubuntu2"

    def test_dnf_parses_version(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(
                returncode=0,
                stdout="Name         : ngspice\nVersion      : 40\nRelease      : 1.fc39\n",
            )
            version = upd.get_latest_version("ngspice", "dnf", "/usr/bin/dnf")
        assert version == "40"

    def test_choco_parses_version(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(
                returncode=0,
                stdout="ngspice|40.3|Description here\n",
            )
            version = upd.get_latest_version("ngspice", "choco", r"C:\choco.exe")
        assert version == "40.3"

    def test_timeout_returns_none(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="winget", timeout=30)
            version = upd.get_latest_version("ngspice", "winget", WINGET_PATH)
        assert version is None

    def test_file_not_found_returns_none(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError
            version = upd.get_latest_version("ngspice", "winget", WINGET_PATH)
        assert version is None

    def test_unknown_tool_returns_none(self):
        version = upd.get_latest_version("evil_tool", "winget", WINGET_PATH)
        assert version is None

    def test_unknown_pm_returns_none(self):
        version = upd.get_latest_version("ngspice", "brew", "/usr/bin/brew")
        assert version is None

    def test_no_match_returns_none(self):
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0, stdout="no version here")
            version = upd.get_latest_version("ngspice", "winget", WINGET_PATH)
        assert version is None

    def test_shell_false_in_query(self):
        """get_latest_version must use shell=False."""
        with patch("core.updater.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0, stdout="Version: 36\n")
            upd.get_latest_version("ngspice", "winget", WINGET_PATH)
            _, kwargs = mock_run.call_args
            assert kwargs.get("shell") is False


# ===========================================================================
# _parse_latest_version
# ===========================================================================

class TestParseLatestVersion:

    def test_winget_version_basic(self):
        output = "Id: ngspice.ngspice\nVersion: 40.3\nPublisher: ngspice\n"
        assert upd._parse_latest_version(output, "winget_version") == "40.3"

    def test_winget_version_case_insensitive(self):
        output = "VERSION: 7.4"
        assert upd._parse_latest_version(output, "winget_version") == "7.4"

    def test_apt_candidate(self):
        output = "Installed: 36\nCandidate: 40+1-1\n"
        assert upd._parse_latest_version(output, "apt_candidate") == "40+1-1"

    def test_dnf_version(self):
        output = "Version      : 40\n"
        assert upd._parse_latest_version(output, "dnf_version") == "40"

    def test_choco_version(self):
        output = "ngspice|40.3|ngspice description\n"
        assert upd._parse_latest_version(output, "choco_version") == "40.3"

    def test_no_match_returns_none(self):
        assert upd._parse_latest_version("nothing useful here", "winget_version") is None

    def test_empty_output_returns_none(self):
        assert upd._parse_latest_version("", "winget_version") is None

    def test_none_output_returns_none(self):
        # Must handle None gracefully (treat as "no output")
        assert upd._parse_latest_version(None, "winget_version") is None

    def test_unknown_parser_key_returns_none(self):
        assert upd._parse_latest_version("Version: 40", "unknown_parser") is None

    def test_none_parser_key_returns_none(self):
        assert upd._parse_latest_version("Version: 40", None) is None


# ===========================================================================
# _is_newer
# ===========================================================================

class TestIsNewer:

    def test_newer_version_returns_true(self):
        assert upd._is_newer("40.0", "36") is True

    def test_same_version_returns_false(self):
        assert upd._is_newer("36", "36") is False

    def test_older_version_returns_false(self):
        assert upd._is_newer("35", "36") is False

    def test_none_latest_returns_false(self):
        assert upd._is_newer(None, "36") is False

    def test_none_installed_returns_false(self):
        assert upd._is_newer("40", None) is False

    def test_both_none_returns_false(self):
        assert upd._is_newer(None, None) is False

    def test_patch_version_comparison(self):
        assert upd._is_newer("36.1", "36.0") is True

    def test_minor_version_comparison(self):
        assert upd._is_newer("7.4.0", "7.3.0") is True

    def test_unparseable_latest_returns_false(self):
        assert upd._is_newer("not_a_version!!!!", "36") is False

    def test_unparseable_installed_returns_false(self):
        assert upd._is_newer("36", "not_a_version!!!!") is False


# ===========================================================================
# get_update_command
# ===========================================================================

class TestGetUpdateCommand:

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_returns_list(self, mock_plat, mock_which, mock_probe):
        cmd = upd.get_update_command("ngspice")
        assert isinstance(cmd, list)

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_winget_contains_ngspice_id(self, mock_plat, mock_which, mock_probe):
        cmd = upd.get_update_command("ngspice")
        assert "ngspice.ngspice" in cmd

    @patch("core.updater._probe_package_manager", return_value=True)
    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    @patch("core.updater._get_platform_key", return_value="windows")
    def test_winget_contains_kicad_id(self, mock_plat, mock_which, mock_probe):
        cmd = upd.get_update_command("kicad")
        assert "KiCad.KiCad" in cmd

    def test_unknown_tool_returns_none(self):
        assert upd.get_update_command("unknown_tool") is None

    @patch("core.updater.shutil.which", return_value=APT_PATH)
    def test_explicit_apt_pm(self, mock_which):
        cmd = upd.get_update_command("ngspice", package_manager="apt-get")
        assert cmd is not None
        assert "ngspice" in cmd

    @patch("core.updater.shutil.which", return_value=WINGET_PATH)
    def test_explicit_winget_pm(self, mock_which):
        cmd = upd.get_update_command("kicad", package_manager="winget")
        assert cmd is not None
        assert "KiCad.KiCad" in cmd


# ===========================================================================
# check_all_updates
# ===========================================================================

class TestCheckAllUpdates:

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_returns_all_tools(self, mock_detect):
        result = upd.check_all_updates()
        assert "ngspice" in result
        assert "kicad" in result

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_returns_dict(self, mock_detect):
        result = upd.check_all_updates()
        assert isinstance(result, dict)

    @patch("core.updater.detect_tool", side_effect=_fake_detect_missing)
    def test_each_entry_has_tool_name(self, mock_detect):
        result = upd.check_all_updates()
        for tool_name, entry in result.items():
            assert entry["tool_name"] == tool_name


# ===========================================================================
# _build_upgrade_command
# ===========================================================================

class TestBuildUpgradeCommand:

    def test_winget_ngspice(self):
        cmd = upd._build_upgrade_command("ngspice", "winget", WINGET_PATH)
        assert cmd is not None
        assert cmd[0] == WINGET_PATH
        assert "ngspice.ngspice" in cmd

    def test_apt_kicad(self):
        cmd = upd._build_upgrade_command("kicad", "apt-get", APT_PATH)
        assert cmd is not None
        assert cmd[0] == APT_PATH
        assert "kicad" in cmd

    def test_unknown_tool_returns_none(self):
        assert upd._build_upgrade_command("unknown", "winget", WINGET_PATH) is None

    def test_unknown_pm_returns_none(self):
        assert upd._build_upgrade_command("ngspice", "brew", "/usr/bin/brew") is None

    def test_copies_template_not_mutate(self):
        """_build_upgrade_command must not mutate UPDATE_SPECS."""
        cmd1 = upd._build_upgrade_command("ngspice", "winget", WINGET_PATH)
        cmd2 = upd._build_upgrade_command("ngspice", "winget", r"C:\other\winget.exe")
        assert cmd1[0] == WINGET_PATH
        assert cmd2[0] == r"C:\other\winget.exe"
        original = upd.UPDATE_SPECS["ngspice"]["upgrade_commands"]["winget"]
        assert original[0] == "winget"

    def test_pm_path_none_keeps_name(self):
        cmd = upd._build_upgrade_command("ngspice", "winget", None)
        assert cmd is not None
        assert cmd[0] == "winget"


# ===========================================================================
# _make_check_result / _make_update_result
# ===========================================================================

class TestMakeCheckResult:

    def test_all_keys_present(self):
        result = upd._make_check_result("ngspice", "Ngspice")
        for key in ("tool_name", "display_name", "installed_version",
                    "latest_version", "update_available",
                    "package_manager", "error", "timestamp"):
            assert key in result

    def test_defaults(self):
        result = upd._make_check_result("ngspice", "Ngspice")
        assert result["installed_version"] is None
        assert result["latest_version"] is None
        assert result["update_available"] is False
        assert result["package_manager"] is None
        assert result["error"] is None

    def test_values_propagated(self):
        result = upd._make_check_result(
            "ngspice", "Ngspice",
            installed_version="36",
            latest_version="40",
            update_available=True,
        )
        assert result["update_available"] is True
        assert result["installed_version"] == "36"
        assert result["latest_version"] == "40"


class TestMakeUpdateResult:

    def test_all_keys_present(self):
        result = upd._make_update_result("ngspice", "Ngspice", "dry_run")
        for key in ("tool_name", "display_name", "status", "command",
                    "package_manager", "return_code", "output",
                    "verified", "error", "timestamp"):
            assert key in result

    def test_defaults(self):
        result = upd._make_update_result("ngspice", "Ngspice", "dry_run")
        assert result["command"] is None
        assert result["package_manager"] is None
        assert result["return_code"] is None
        assert result["output"] is None
        assert result["verified"] is False
        assert result["error"] is None

    def test_timestamp_iso8601(self):
        result = upd._make_update_result("ngspice", "Ngspice", "dry_run")
        assert "T" in result["timestamp"]


# ===========================================================================
# UPDATE_SPECS validation
# ===========================================================================

class TestUpdateSpecsValidation:

    def test_ngspice_winget_upgrade_id(self):
        cmd = upd.UPDATE_SPECS["ngspice"]["upgrade_commands"]["winget"]
        assert "ngspice.ngspice" in cmd

    def test_kicad_winget_upgrade_id(self):
        cmd = upd.UPDATE_SPECS["kicad"]["upgrade_commands"]["winget"]
        assert "KiCad.KiCad" in cmd

    def test_upgrade_commands_use_upgrade_verb_winget(self):
        for tool in ("ngspice", "kicad"):
            cmd = upd.UPDATE_SPECS[tool]["upgrade_commands"]["winget"]
            assert "upgrade" in cmd, f"{tool}/winget upgrade command missing 'upgrade' verb"

    def test_query_commands_defined_for_all_pms(self):
        for tool in ("ngspice", "kicad"):
            for pm in ("winget", "choco", "apt-get", "dnf"):
                assert pm in upd.UPDATE_SPECS[tool]["query_commands"], (
                    f"Missing query command for {tool}/{pm}"
                )

    def test_no_shell_true_in_specs(self):
        for tool, spec in upd.UPDATE_SPECS.items():
            for section in ("upgrade_commands", "query_commands"):
                for pm, cmd in spec[section].items():
                    for token in cmd:
                        assert "shell=True" not in token, (
                            f"shell=True found in {tool}/{section}/{pm}"
                        )
