"""
tests/test_detector.py
=======================
Unit tests for core/detector.py.

Strategy
--------
- ``shutil.which`` is patched so tests never touch the real filesystem.
- ``subprocess.run`` is patched so tests never execute real binaries.
- ``os.path.isfile`` is patched for fallback-directory tests.
- Tests cover: tool found via which, tool not found, version parsing,
  version command timeout, version command FileNotFoundError, unknown
  tool name, and the helper functions.
"""

import subprocess
import pytest
from unittest.mock import patch, MagicMock

import core.detector as det


# ---------------------------------------------------------------------------
# Helpers / shared mocks
# ---------------------------------------------------------------------------

def _make_completed_process(stdout="", stderr="", returncode=0):
    """Return a fake subprocess.CompletedProcess."""
    mock = MagicMock(spec=subprocess.CompletedProcess)
    mock.stdout = stdout
    mock.stderr = stderr
    mock.returncode = returncode
    return mock


NGSPICE_PATH_LINUX  = "/usr/bin/ngspice"
NGSPICE_PATH_WIN    = r"C:\Program Files\Spice64\bin\ngspice.exe"
KICAD_PATH_LINUX    = "/usr/bin/kicad"

NGSPICE_VERSION_OUTPUT = "ngspice-36 : Circuit level simulation program\nAnd other info"
KICAD_VERSION_OUTPUT   = "Application: kicad\nVersion: 8.0.1, release build"


# ---------------------------------------------------------------------------
# Tests: detect_tool — Ngspice found
# ---------------------------------------------------------------------------

class TestDetectToolNgspiceFound:

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_ngspice_installed_true(self, mock_which, mock_run):
        """When shutil.which finds ngspice, installed must be True."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout=NGSPICE_VERSION_OUTPUT)

        result = det.detect_tool("ngspice")

        assert result["installed"] is True

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_ngspice_install_path(self, mock_which, mock_run):
        """install_path must be the path returned by shutil.which."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout=NGSPICE_VERSION_OUTPUT)

        result = det.detect_tool("ngspice")

        assert result["install_path"] == NGSPICE_PATH_LINUX

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_ngspice_version_parsed(self, mock_which, mock_run):
        """installed_version must be extracted from the subprocess output."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout=NGSPICE_VERSION_OUTPUT)

        result = det.detect_tool("ngspice")

        assert result["installed_version"] == "36"

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_ngspice_error_is_none(self, mock_which, mock_run):
        """error must be None when detection succeeds."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout=NGSPICE_VERSION_OUTPUT)

        result = det.detect_tool("ngspice")

        assert result["error"] is None

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_ngspice_display_name(self, mock_which, mock_run):
        """display_name must equal 'Ngspice'."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout=NGSPICE_VERSION_OUTPUT)

        result = det.detect_tool("ngspice")

        assert result["display_name"] == "Ngspice"


# ---------------------------------------------------------------------------
# Tests: detect_tool — Ngspice NOT found
# ---------------------------------------------------------------------------

class TestDetectToolNgspiceNotFound:

    @patch("core.detector.os.path.isfile", return_value=False)
    @patch("core.detector.shutil.which", return_value=None)
    def test_not_installed(self, mock_which, mock_isfile):
        """When shutil.which and fallback dirs both fail, installed must be False."""
        result = det.detect_tool("ngspice")
        assert result["installed"] is False

    @patch("core.detector.os.path.isfile", return_value=False)
    @patch("core.detector.shutil.which", return_value=None)
    def test_install_path_is_none(self, mock_which, mock_isfile):
        """install_path must be None when the tool is not found."""
        result = det.detect_tool("ngspice")
        assert result["install_path"] is None

    @patch("core.detector.os.path.isfile", return_value=False)
    @patch("core.detector.shutil.which", return_value=None)
    def test_version_is_none(self, mock_which, mock_isfile):
        """installed_version must be None when the tool is not found."""
        result = det.detect_tool("ngspice")
        assert result["installed_version"] is None


# ---------------------------------------------------------------------------
# Tests: detect_tool — KiCad found
# ---------------------------------------------------------------------------

class TestDetectToolKiCadFound:

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_kicad_installed_true(self, mock_which, mock_run):
        """KiCad detection must set installed=True when found."""
        mock_which.side_effect = lambda name: KICAD_PATH_LINUX if "kicad" in name else None
        mock_run.return_value = _make_completed_process(stdout=KICAD_VERSION_OUTPUT)

        result = det.detect_tool("kicad")

        assert result["installed"] is True

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_kicad_version_parsed(self, mock_which, mock_run):
        """KiCad version must be parsed from the version output."""
        mock_which.side_effect = lambda name: KICAD_PATH_LINUX if "kicad" in name else None
        mock_run.return_value = _make_completed_process(stdout=KICAD_VERSION_OUTPUT)

        result = det.detect_tool("kicad")

        # The regex r"(\d+\.\d+[\.\d]*)" should match "8.0.1"
        assert result["installed_version"] == "8.0.1"


# ---------------------------------------------------------------------------
# Tests: subprocess edge cases
# ---------------------------------------------------------------------------

class TestVersionSubprocessEdgeCases:

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_version_from_stderr(self, mock_which, mock_run):
        """Version info printed to stderr must still be parsed."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        # stdout is empty; version is in stderr
        mock_run.return_value = _make_completed_process(
            stdout="", stderr="ngspice-37 : Circuit level simulation program"
        )

        result = det.detect_tool("ngspice")

        assert result["installed_version"] == "37"

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_timeout_returns_none_version(self, mock_which, mock_run):
        """A TimeoutExpired from subprocess must not crash detect_tool."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="ngspice", timeout=10)

        result = det.detect_tool("ngspice")

        # installed is True (we found the binary), but version is None.
        assert result["installed"] is True
        assert result["installed_version"] is None

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_file_not_found_returns_none_version(self, mock_which, mock_run):
        """A FileNotFoundError from subprocess must not crash detect_tool."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.side_effect = FileNotFoundError("No such file")

        result = det.detect_tool("ngspice")

        assert result["installed"] is True
        assert result["installed_version"] is None

    @patch("core.detector.subprocess.run")
    @patch("core.detector.shutil.which")
    def test_unrecognised_version_output(self, mock_which, mock_run):
        """If version output does not match the regex, version must be None."""
        mock_which.side_effect = lambda name: NGSPICE_PATH_LINUX if "ngspice" in name else None
        mock_run.return_value = _make_completed_process(stdout="no version info here")

        result = det.detect_tool("ngspice")

        assert result["installed"] is True
        assert result["installed_version"] is None


# ---------------------------------------------------------------------------
# Tests: unknown tool
# ---------------------------------------------------------------------------

class TestUnknownTool:

    def test_unknown_tool_installed_false(self):
        """detect_tool must return installed=False for an unknown tool name."""
        result = det.detect_tool("not_a_tool")
        assert result["installed"] is False

    def test_unknown_tool_has_error_message(self):
        """detect_tool must set an error message for an unknown tool."""
        result = det.detect_tool("not_a_tool")
        assert result["error"] is not None
        assert "not_a_tool" in result["error"]


# ---------------------------------------------------------------------------
# Tests: detect_all_tools
# ---------------------------------------------------------------------------

class TestDetectAllTools:

    @patch("core.detector.detect_tool")
    def test_returns_all_tools(self, mock_detect):
        """detect_all_tools must call detect_tool for each managed tool."""
        mock_detect.return_value = {"installed": False, "installed_version": None}
        results = det.detect_all_tools()
        assert "ngspice" in results
        assert "kicad" in results
        assert mock_detect.call_count == 2

    @patch("core.detector.detect_tool")
    def test_returns_dict(self, mock_detect):
        """detect_all_tools must return a dict."""
        mock_detect.return_value = {}
        assert isinstance(det.detect_all_tools(), dict)


# ---------------------------------------------------------------------------
# Tests: fallback directory detection
# ---------------------------------------------------------------------------

class TestFallbackDirectoryDetection:

    def test_finds_binary_in_fallback_dir(self, monkeypatch):
        """
        When shutil.which returns None but the binary exists in a known
        fallback directory, _find_binary must return that path.

        Note: on Windows os.path.join uses backslashes, so we build the
        expected candidate using os.path.join to stay platform-neutral.
        """
        import os as _os
        # Build the expected path the same way the production code does.
        expected = _os.path.join("/usr/bin", "ngspice")

        # Patch shutil.which so it always returns None (tool not on PATH).
        monkeypatch.setattr(det.shutil, "which", lambda name: None)

        # Patch os.path.isfile — match the platform-native joined path.
        monkeypatch.setattr(det.os.path, "isfile", lambda p: p == expected)

        defn = det._TOOL_DEFINITIONS["ngspice"]
        # Force the Linux fallback-dir list so the test is consistent on Windows CI.
        monkeypatch.setattr(det, "_get_platform_key", lambda: "linux")

        path = det._find_binary("ngspice", defn)

        assert path == expected


# ---------------------------------------------------------------------------
# Tests: _parse_version helper
# ---------------------------------------------------------------------------

class TestParseVersion:

    def test_ngspice_pattern(self):
        """ngspice version pattern must extract the version number."""
        output = "ngspice-36 : Circuit level simulation program"
        version = det._parse_version(output, r"ngspice[- ]?(\d+[\.\d]*)")
        assert version == "36"

    def test_kicad_pattern(self):
        """KiCad version pattern must extract the dotted version number."""
        output = "Application: kicad\nVersion: 8.0.1, release build"
        version = det._parse_version(output, r"(\d+\.\d+[\.\d]*)")
        assert version == "8.0.1"

    def test_no_match_returns_none(self):
        """_parse_version must return None if the pattern does not match."""
        version = det._parse_version("no numbers here", r"(\d+\.\d+)")
        assert version is None

    def test_case_insensitive(self):
        """_parse_version must match case-insensitively."""
        output = "NGSPICE-40 build info"
        version = det._parse_version(output, r"ngspice[- ]?(\d+[\.\d]*)")
        assert version == "40"


# ---------------------------------------------------------------------------
# Tests: convenience wrappers
# ---------------------------------------------------------------------------

class TestConvenienceWrappers:

    @patch("core.detector.detect_tool")
    def test_get_installed_version(self, mock_detect):
        """get_installed_version must return the version from detect_tool."""
        mock_detect.return_value = {
            "installed": True,
            "installed_version": "36.1",
            "install_path": "/usr/bin/ngspice",
        }
        assert det.get_installed_version("ngspice") == "36.1"

    @patch("core.detector.detect_tool")
    def test_get_install_path(self, mock_detect):
        """get_install_path must return the path from detect_tool."""
        mock_detect.return_value = {
            "installed": True,
            "installed_version": "36.1",
            "install_path": "/usr/bin/ngspice",
        }
        assert det.get_install_path("ngspice") == "/usr/bin/ngspice"

    @patch("core.detector.detect_tool")
    def test_get_installed_version_none_when_missing(self, mock_detect):
        """get_installed_version must return None when the tool is absent."""
        mock_detect.return_value = {"installed": False, "installed_version": None}
        assert det.get_installed_version("ngspice") is None
