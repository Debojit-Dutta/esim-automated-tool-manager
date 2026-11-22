"""
tests/test_installer.py
========================
Unit tests for core/installer.py.

Mocking strategy
-----------------
- ``core.installer.subprocess.run``  — never executes real processes.
- ``core.installer.shutil.which``    — never inspects the real filesystem.
- ``core.installer.detect_tool``     — returns controlled post-install results.
- ``core.installer.update_tool_config`` — prevents writes to config.json.
- ``core.installer._get_platform_key``  — forces platform for cross-platform tests.

Security invariants tested
---------------------------
1. Unknown tool names are rejected before any subprocess call.
2. Installation is never executed without confirmed=True.
3. dry_run=True never calls subprocess.run.
4. shell=False is verified on every subprocess.run call.
5. No test triggers a real installation command.
"""

import subprocess
import sys
import pytest
from unittest.mock import patch, MagicMock, call

import core.installer as inst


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
        "installed_version": "1.0", "error": None,
    }

def _fake_detect_missing(tool_name):
    return {
        "name": tool_name, "installed": False,
        "install_path": None, "installed_version": None, "error": None,
    }


# ===========================================================================
# install_tool — allowlist / unknown tool
# ===========================================================================

class TestInstallToolAllowlist:

    def test_unknown_tool_rejected(self):
        """An unknown tool name must return status='error' immediately."""
        result = inst.install_tool("evil_tool")
        assert result["status"] == "error"
        assert "evil_tool" in result["error"]

    def test_unknown_tool_no_subprocess(self):
        """subprocess.run must never be called for an unknown tool."""
        with patch("core.installer.subprocess.run") as mock_run:
            inst.install_tool("evil_tool")
            mock_run.assert_not_called()

    def test_result_has_all_keys(self):
        """Result dict must always contain all required keys."""
        result = inst.install_tool("evil_tool")
        for key in ("tool_name", "display_name", "status", "command",
                    "package_manager", "return_code", "output",
                    "verified", "error", "timestamp"):
            assert key in result, f"Missing key: {key}"

    def test_timestamp_is_iso8601(self):
        result = inst.install_tool("evil_tool")
        assert "T" in result["timestamp"]


# ===========================================================================
# install_tool — confirmation gate
# ===========================================================================

class TestInstallToolConfirmationGate:

    def _setup_winget(self, mock_which, mock_probe):
        """Make winget appear available and functional."""
        mock_which.return_value = WINGET_PATH
        mock_probe.return_value = True

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_not_confirmed_returns_not_confirmed(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """
        Calling install_tool without confirmed=True must return
        status='not_confirmed' and must NOT run subprocess.
        """
        with patch("core.installer.subprocess.run") as mock_run:
            result = inst.install_tool("ngspice")   # confirmed defaults to False
        assert result["status"] == "not_confirmed"
        mock_run.assert_not_called()

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_not_confirmed_has_error_message(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """not_confirmed result must include a helpful error message."""
        result = inst.install_tool("ngspice")
        assert result["error"] is not None
        assert "confirmed=True" in result["error"]

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_not_confirmed_command_is_previewed(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """
        Even without confirmation, the command to be run must be included
        in the result so the caller can display it to the user.
        """
        result = inst.install_tool("ngspice")
        assert result["command"] is not None
        assert isinstance(result["command"], list)
        assert len(result["command"]) > 0


# ===========================================================================
# install_tool — dry_run mode
# ===========================================================================

class TestInstallToolDryRun:

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_dry_run_status(self, mock_plat, mock_which, mock_probe):
        """dry_run=True must return status='dry_run'."""
        result = inst.install_tool("ngspice", dry_run=True)
        assert result["status"] == "dry_run"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_dry_run_no_subprocess(self, mock_plat, mock_which, mock_probe):
        """subprocess.run must never be called in dry_run mode."""
        with patch("core.installer.subprocess.run") as mock_run:
            inst.install_tool("ngspice", dry_run=True)
        mock_run.assert_not_called()

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_dry_run_command_contains_ngspice_id(
        self, mock_plat, mock_which, mock_probe
    ):
        """The dry-run command must contain the correct winget package ID."""
        result = inst.install_tool("ngspice", dry_run=True)
        assert result["command"] is not None
        cmd_str = " ".join(result["command"])
        assert "ngspice.ngspice" in cmd_str

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_dry_run_command_contains_kicad_id(
        self, mock_plat, mock_which, mock_probe
    ):
        """The dry-run command for kicad must contain KiCad.KiCad."""
        result = inst.install_tool("kicad", dry_run=True)
        cmd_str = " ".join(result["command"])
        assert "KiCad.KiCad" in cmd_str

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_dry_run_package_manager_is_winget(
        self, mock_plat, mock_which, mock_probe
    ):
        """package_manager must be 'winget' on Windows in dry-run."""
        result = inst.install_tool("ngspice", dry_run=True)
        assert result["package_manager"] == "winget"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=APT_PATH)
    @patch("core.installer._get_platform_key", return_value="linux")
    def test_dry_run_package_manager_is_apt_on_linux(
        self, mock_plat, mock_which, mock_probe
    ):
        """package_manager must be 'apt-get' on Linux in dry-run."""
        result = inst.install_tool("ngspice", dry_run=True)
        assert result["package_manager"] == "apt-get"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=APT_PATH)
    @patch("core.installer._get_platform_key", return_value="linux")
    def test_dry_run_linux_command_uses_apt(
        self, mock_plat, mock_which, mock_probe
    ):
        """apt-get install command must be built correctly on Linux."""
        result = inst.install_tool("ngspice", dry_run=True)
        cmd_str = " ".join(result["command"])
        assert "apt-get" in cmd_str or APT_PATH in cmd_str
        assert "install" in cmd_str
        assert "ngspice" in cmd_str


# ===========================================================================
# install_tool — already installed
# ===========================================================================

class TestInstallToolAlreadyInstalled:

    @patch("core.installer.detect_tool", side_effect=_fake_detect_installed)
    def test_already_installed_skipped(self, mock_detect):
        """If the tool is already installed, status must be 'already_installed'."""
        result = inst.install_tool("ngspice")
        assert result["status"] == "already_installed"

    @patch("core.installer.detect_tool", side_effect=_fake_detect_installed)
    def test_already_installed_no_subprocess(self, mock_detect):
        """No subprocess should run if the tool is already installed."""
        with patch("core.installer.subprocess.run") as mock_run:
            inst.install_tool("ngspice")
        mock_run.assert_not_called()

    @patch("core.installer.detect_tool", side_effect=_fake_detect_installed)
    def test_already_installed_verified_true(self, mock_detect):
        """verified must be True when the tool is already present."""
        result = inst.install_tool("ngspice")
        assert result["verified"] is True


# ===========================================================================
# install_tool — no package manager found
# ===========================================================================

class TestInstallToolNoPackageManager:

    @patch("core.installer.shutil.which", return_value=None)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    def test_no_pm_returns_correct_status(self, mock_detect, mock_which):
        """When no PM is found, status must be 'no_package_manager'."""
        result = inst.install_tool("ngspice")
        assert result["status"] == "no_package_manager"

    @patch("core.installer.shutil.which", return_value=None)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    def test_no_pm_has_error_message(self, mock_detect, mock_which):
        """The result must include a descriptive error message."""
        result = inst.install_tool("ngspice")
        assert result["error"] is not None

    @patch("core.installer.shutil.which", return_value=None)
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    def test_no_pm_no_subprocess(self, mock_detect, mock_which):
        """subprocess must not be called when no PM is available."""
        with patch("core.installer.subprocess.run") as mock_run:
            inst.install_tool("ngspice")
        mock_run.assert_not_called()


# ===========================================================================
# install_tool — confirmed=True, successful installation
# ===========================================================================

class TestInstallToolSuccess:

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_success_status(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """
        When PM exits 0 and tool is detectable after, status must be 'success'.
        """
        # First call = pre-install check (not installed)
        # Second call = post-install verification (installed)
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "36", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0, stdout="Success")
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["status"] == "success"

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_success_verified_true(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """verified must be True when detect_tool finds the tool post-install."""
        # First call (pre-check): not installed; second call (post-verify): installed
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "36", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0)
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["verified"] is True

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_success_calls_update_tool_config(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """update_tool_config must be called after a successful install."""
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            {"installed": True, "install_path": "/bin/ngspice",
             "installed_version": "36", "error": None},
        ]
        mock_run.return_value = _make_proc(returncode=0)
        inst.install_tool("ngspice", confirmed=True)
        mock_update.assert_called_once()
        call_args = mock_update.call_args
        assert call_args[0][0] == "ngspice"

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_shell_false_enforced(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """
        shell=False must be passed to subprocess.run.
        This is a security invariant — shell=True must never be used.
        """
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            _fake_detect_installed("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=0)
        inst.install_tool("ngspice", confirmed=True)

        _, kwargs = mock_run.call_args
        assert kwargs.get("shell") is False or mock_run.call_args[1].get("shell") is False


# ===========================================================================
# install_tool — confirmed=True, PM returns non-zero exit code
# ===========================================================================

class TestInstallToolFailure:

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_failed_status_on_nonzero_exit(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """PM exit code != 0 must produce status='failed'."""
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            _fake_detect_missing("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=1, stderr="Error")
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["status"] == "failed"

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_return_code_captured(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """The PM return code must be present in the result."""
        mock_detect.side_effect = [
            _fake_detect_missing("ngspice"),
            _fake_detect_missing("ngspice"),
        ]
        mock_run.return_value = _make_proc(returncode=42)
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["return_code"] == 42

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_timeout_returns_failed(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """A TimeoutExpired from subprocess must produce status='failed'."""
        mock_detect.side_effect = _fake_detect_missing
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="winget", timeout=600)
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["status"] == "failed"
        assert result["error"] is not None
        assert "timed out" in result["error"].lower()

    @patch("core.installer.update_tool_config")
    @patch("core.installer.detect_tool")
    @patch("core.installer.subprocess.run")
    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_file_not_found_returns_error(
        self, mock_plat, mock_which, mock_probe,
        mock_run, mock_detect, mock_update
    ):
        """FileNotFoundError from subprocess must produce status='error'."""
        mock_detect.side_effect = _fake_detect_missing
        mock_run.side_effect = FileNotFoundError("No such file")
        result = inst.install_tool("ngspice", confirmed=True)
        assert result["status"] == "error"
        assert result["error"] is not None


# ===========================================================================
# install_tool — Chocolatey fallback on Windows
# ===========================================================================

class TestInstallToolChocolateyFallback:

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which")
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_fallback_to_choco_when_winget_absent(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """When winget is absent, choco must be selected as fallback."""
        choco_path = r"C:\ProgramData\chocolatey\bin\choco.exe"
        mock_which.side_effect = (
            lambda name: choco_path if name == "choco" else None
        )
        result = inst.install_tool("ngspice", dry_run=True)
        assert result["package_manager"] == "choco"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which")
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_choco_command_contains_ngspice(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """choco install command must include 'ngspice'."""
        choco_path = r"C:\ProgramData\chocolatey\bin\choco.exe"
        mock_which.side_effect = (
            lambda name: choco_path if name == "choco" else None
        )
        result = inst.install_tool("ngspice", dry_run=True)
        cmd_str = " ".join(result["command"])
        assert "ngspice" in cmd_str


# ===========================================================================
# install_tool — Linux dnf fallback
# ===========================================================================

class TestInstallToolDnfFallback:

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which")
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="linux")
    def test_fallback_to_dnf_when_apt_absent(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        """On Linux with no apt-get, dnf must be used as fallback."""
        dnf_path = "/usr/bin/dnf"
        mock_which.side_effect = (
            lambda name: dnf_path if name == "dnf" else None
        )
        result = inst.install_tool("kicad", dry_run=True)
        assert result["package_manager"] == "dnf"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which")
    @patch("core.installer.detect_tool", side_effect=_fake_detect_missing)
    @patch("core.installer._get_platform_key", return_value="linux")
    def test_dnf_command_contains_kicad(
        self, mock_plat, mock_detect, mock_which, mock_probe
    ):
        dnf_path = "/usr/bin/dnf"
        mock_which.side_effect = (
            lambda name: dnf_path if name == "dnf" else None
        )
        result = inst.install_tool("kicad", dry_run=True)
        cmd_str = " ".join(result["command"])
        assert "kicad" in cmd_str


# ===========================================================================
# get_install_command
# ===========================================================================

class TestGetInstallCommand:

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_returns_list(self, mock_plat, mock_which, mock_probe):
        cmd = inst.get_install_command("ngspice")
        assert isinstance(cmd, list)

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_winget_ngspice_id_present(self, mock_plat, mock_which, mock_probe):
        cmd = inst.get_install_command("ngspice")
        assert "ngspice.ngspice" in cmd

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_winget_kicad_id_present(self, mock_plat, mock_which, mock_probe):
        cmd = inst.get_install_command("kicad")
        assert "KiCad.KiCad" in cmd

    def test_unknown_tool_returns_none(self):
        assert inst.get_install_command("unknown_tool") is None

    @patch("core.installer.shutil.which", return_value=APT_PATH)
    def test_explicit_pm_overrides_detection(self, mock_which):
        """When package_manager is explicitly supplied, it must be used."""
        cmd = inst.get_install_command("ngspice", package_manager="apt-get")
        assert cmd is not None
        assert "ngspice" in cmd

    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    def test_explicit_winget_pm(self, mock_which):
        cmd = inst.get_install_command("kicad", package_manager="winget")
        assert cmd is not None
        assert "KiCad.KiCad" in cmd


# ===========================================================================
# list_supported_tools
# ===========================================================================

class TestListSupportedTools:

    def test_returns_list(self):
        assert isinstance(inst.list_supported_tools(), list)

    def test_contains_ngspice(self):
        assert "ngspice" in inst.list_supported_tools()

    def test_contains_kicad(self):
        assert "kicad" in inst.list_supported_tools()


# ===========================================================================
# get_available_package_manager
# ===========================================================================

class TestGetAvailablePackageManager:

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=WINGET_PATH)
    @patch("core.installer._get_platform_key", return_value="windows")
    def test_returns_winget_on_windows(self, mock_plat, mock_which, mock_probe):
        assert inst.get_available_package_manager() == "winget"

    @patch("core.installer._probe_package_manager", return_value=True)
    @patch("core.installer.shutil.which", return_value=APT_PATH)
    @patch("core.installer._get_platform_key", return_value="linux")
    def test_returns_apt_on_linux(self, mock_plat, mock_which, mock_probe):
        assert inst.get_available_package_manager() == "apt-get"

    @patch("core.installer.shutil.which", return_value=None)
    def test_returns_none_when_no_pm(self, mock_which):
        assert inst.get_available_package_manager() is None


# ===========================================================================
# _get_platform_key
# ===========================================================================

class TestGetPlatformKey:

    @patch("core.installer.platform.system", return_value="Windows")
    def test_windows(self, mock_sys):
        assert inst._get_platform_key() == "windows"

    @patch("core.installer.platform.system", return_value="Linux")
    def test_linux(self, mock_sys):
        assert inst._get_platform_key() == "linux"

    @patch("core.installer.platform.system", return_value="Darwin")
    def test_macos_treated_as_linux(self, mock_sys):
        assert inst._get_platform_key() == "linux"


# ===========================================================================
# _probe_package_manager
# ===========================================================================

class TestProbePackageManager:

    def test_returns_true_on_zero_exit(self):
        with patch("core.installer.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0)
            assert inst._probe_package_manager("winget", WINGET_PATH) is True

    def test_returns_false_on_nonzero_exit(self):
        with patch("core.installer.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=1)
            assert inst._probe_package_manager("winget", WINGET_PATH) is False

    def test_returns_false_on_timeout(self):
        with patch("core.installer.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd="winget", timeout=15)
            assert inst._probe_package_manager("winget", WINGET_PATH) is False

    def test_returns_false_on_file_not_found(self):
        with patch("core.installer.subprocess.run") as mock_run:
            mock_run.side_effect = FileNotFoundError
            assert inst._probe_package_manager("winget", WINGET_PATH) is False

    def test_shell_false_in_probe(self):
        """Probe must use shell=False."""
        with patch("core.installer.subprocess.run") as mock_run:
            mock_run.return_value = _make_proc(returncode=0)
            inst._probe_package_manager("winget", WINGET_PATH)
            _, kwargs = mock_run.call_args
            assert kwargs.get("shell") is False


# ===========================================================================
# _build_command
# ===========================================================================

class TestBuildCommand:

    def test_winget_ngspice(self):
        cmd = inst._build_command("ngspice", "winget", WINGET_PATH)
        assert cmd is not None
        assert cmd[0] == WINGET_PATH
        assert "ngspice.ngspice" in cmd

    def test_apt_kicad(self):
        cmd = inst._build_command("kicad", "apt-get", APT_PATH)
        assert cmd is not None
        assert cmd[0] == APT_PATH
        assert "kicad" in cmd

    def test_unknown_tool_returns_none(self):
        assert inst._build_command("unknown", "winget", WINGET_PATH) is None

    def test_unknown_pm_returns_none(self):
        assert inst._build_command("ngspice", "brew", "/usr/bin/brew") is None

    def test_copies_template_not_mutate(self):
        """
        _build_command must return a copy of the template, not modify it.
        INSTALL_SPECS must remain unchanged between calls.
        """
        cmd1 = inst._build_command("ngspice", "winget", WINGET_PATH)
        cmd2 = inst._build_command("ngspice", "winget", r"C:\other\winget.exe")
        # First elements differ (resolved paths differ)
        assert cmd1[0] == WINGET_PATH
        assert cmd2[0] == r"C:\other\winget.exe"
        # Template in INSTALL_SPECS must still have the original binary name
        original = inst.INSTALL_SPECS["ngspice"]["commands"]["winget"]
        assert original[0] == "winget"

    def test_pm_path_none_keeps_name(self):
        """When pm_path is None, the template binary name must be kept."""
        cmd = inst._build_command("ngspice", "winget", None)
        assert cmd is not None
        assert cmd[0] == "winget"


# ===========================================================================
# _make_result
# ===========================================================================

class TestMakeResult:

    def test_all_keys_present(self):
        result = inst._make_result("ngspice", "Ngspice", "dry_run")
        for key in ("tool_name", "display_name", "status", "command",
                    "package_manager", "return_code", "output",
                    "verified", "error", "timestamp"):
            assert key in result

    def test_defaults(self):
        result = inst._make_result("ngspice", "Ngspice", "dry_run")
        assert result["command"] is None
        assert result["package_manager"] is None
        assert result["return_code"] is None
        assert result["output"] is None
        assert result["verified"] is False
        assert result["error"] is None

    def test_timestamp_iso8601(self):
        result = inst._make_result("ngspice", "Ngspice", "dry_run")
        assert "T" in result["timestamp"]

    def test_values_propagated(self):
        result = inst._make_result(
            "kicad", "KiCad", "success",
            command=["winget", "install"],
            package_manager="winget",
            return_code=0,
            output="Done",
            verified=True,
            error=None,
        )
        assert result["status"] == "success"
        assert result["command"] == ["winget", "install"]
        assert result["return_code"] == 0
        assert result["verified"] is True


# ===========================================================================
# INSTALL_SPECS validation — package IDs are correct
# ===========================================================================

class TestInstallSpecsPackageIds:
    """Verify that the package IDs in INSTALL_SPECS match official identifiers."""

    def test_ngspice_winget_id(self):
        cmd = inst.INSTALL_SPECS["ngspice"]["commands"]["winget"]
        assert "ngspice.ngspice" in cmd

    def test_kicad_winget_id(self):
        cmd = inst.INSTALL_SPECS["kicad"]["commands"]["winget"]
        assert "KiCad.KiCad" in cmd

    def test_ngspice_choco_name(self):
        cmd = inst.INSTALL_SPECS["ngspice"]["commands"]["choco"]
        assert "ngspice" in cmd

    def test_kicad_choco_name(self):
        cmd = inst.INSTALL_SPECS["kicad"]["commands"]["choco"]
        assert "kicad" in cmd

    def test_ngspice_apt_name(self):
        cmd = inst.INSTALL_SPECS["ngspice"]["commands"]["apt-get"]
        assert "ngspice" in cmd

    def test_kicad_apt_name(self):
        cmd = inst.INSTALL_SPECS["kicad"]["commands"]["apt-get"]
        assert "kicad" in cmd

    def test_ngspice_dnf_name(self):
        cmd = inst.INSTALL_SPECS["ngspice"]["commands"]["dnf"]
        assert "ngspice" in cmd

    def test_kicad_dnf_name(self):
        cmd = inst.INSTALL_SPECS["kicad"]["commands"]["dnf"]
        assert "kicad" in cmd

    def test_shell_false_not_in_specs(self):
        """
        None of the command templates must contain shell=True — they are argv
        lists, not shell strings.
        """
        for tool, spec in inst.INSTALL_SPECS.items():
            for pm, cmd in spec["commands"].items():
                for token in cmd:
                    assert "shell=True" not in token, (
                        f"shell=True found in {tool}/{pm} command"
                    )
