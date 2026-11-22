"""
tests/test_dependency_checker.py
==================================
Unit tests for the corrected core/dependency_checker.py.

Key design principles under test
----------------------------------
1. Ngspice and KiCad are **independent** tools — neither being absent
   makes the other's dependency check fail.
2. Python 3 is an **application prerequisite**, not a per-tool dependency.
   It must be checked via check_app_prerequisites(), not check_dependencies().
3. Git is **optional** for KiCad — its absence must never set all_satisfied=False.
4. Windows Store execution aliases must be **rejected** as invalid Python.
5. No installation commands are executed anywhere.

Mocking strategy
-----------------
- ``core.dependency_checker.detect_tool`` is patched for tool-dep tests.
- ``core.dependency_checker.shutil.which`` is patched for system-dep tests.
- ``core.dependency_checker._validate_python`` is patched where the test
  cares only about whether a path is accepted/rejected, not the full logic.
"""

import sys
import pytest
from unittest.mock import patch, MagicMock

import core.dependency_checker as dc


# ---------------------------------------------------------------------------
# Shared fake detect_tool responses
# ---------------------------------------------------------------------------

def _fake_detect_installed(tool_name):
    return {
        "name": tool_name, "display_name": tool_name.title(),
        "installed": True, "install_path": f"/usr/bin/{tool_name}",
        "installed_version": "1.0", "error": None,
    }

def _fake_detect_missing(tool_name):
    return {
        "name": tool_name, "display_name": tool_name.title(),
        "installed": False, "install_path": None,
        "installed_version": None, "error": None,
    }


# ===========================================================================
# check_app_prerequisites
# ===========================================================================

class TestCheckAppPrerequisites:

    @patch("core.dependency_checker.shutil.which")
    def test_satisfied_when_real_python_found(self, mock_which):
        """all_satisfied=True when a real Python 3 interpreter is on PATH."""
        mock_which.return_value = sys.executable
        result = dc.check_app_prerequisites()
        assert result["all_satisfied"] is True

    @patch("core.dependency_checker.shutil.which", return_value=None)
    def test_not_satisfied_when_python_missing(self, mock_which):
        """all_satisfied=False when no Python executable is found."""
        result = dc.check_app_prerequisites()
        assert result["all_satisfied"] is False

    @patch("core.dependency_checker.shutil.which")
    def test_windows_store_alias_rejected(self, mock_which):
        """
        A Windows Store execution alias must be rejected and all_satisfied
        must be False — even though shutil.which returned a path.
        """
        mock_which.return_value = (
            r"C:\Users\dutta\AppData\Local\Microsoft\WindowsApps\python3.EXE"
        )
        result = dc.check_app_prerequisites()
        assert result["all_satisfied"] is False

    @patch("core.dependency_checker.shutil.which")
    def test_windows_store_alias_note_is_set(self, mock_which):
        """The rejection note must mention the Windows Store."""
        mock_which.return_value = (
            r"C:\Users\dutta\AppData\Local\Microsoft\WindowsApps\python3.EXE"
        )
        result = dc.check_app_prerequisites()
        prereq = result["prerequisites"][0]
        assert prereq["note"] is not None
        assert "Store" in prereq["note"] or "windowsapps" in prereq["note"].lower()

    @patch("core.dependency_checker.shutil.which")
    def test_fallback_to_second_python_binary(self, mock_which):
        """
        If python3 is a Store alias, the checker must fall back to 'python'
        and accept it if it is a real interpreter.
        """
        store_path = (
            r"C:\Users\dutta\AppData\Local\Microsoft\WindowsApps\python3.EXE"
        )
        real_path = sys.executable

        # python3 → Store alias, python → real interpreter
        def which_side(name):
            return store_path if name == "python3" else real_path

        mock_which.side_effect = which_side
        result = dc.check_app_prerequisites()
        assert result["all_satisfied"] is True
        prereq = result["prerequisites"][0]
        assert prereq["executable"] == "python"
        assert prereq["path"] == real_path

    def test_has_required_keys(self):
        """check_app_prerequisites must return all expected top-level keys."""
        with patch("core.dependency_checker.shutil.which", return_value=sys.executable):
            result = dc.check_app_prerequisites()
        for key in ("all_satisfied", "checked_at", "prerequisites", "error"):
            assert key in result, f"Missing key: {key}"

    def test_checked_at_is_iso8601(self):
        """checked_at must contain 'T' — ISO-8601 format."""
        with patch("core.dependency_checker.shutil.which", return_value=sys.executable):
            result = dc.check_app_prerequisites()
        assert "T" in result["checked_at"]

    def test_python3_not_in_tool_dep_reports(self):
        """
        Python 3 must NOT appear in check_dependencies() reports for ngspice
        or kicad — it belongs in check_app_prerequisites() only.
        """
        with patch("core.dependency_checker.shutil.which", return_value=None):
            for tool in ("ngspice", "kicad"):
                report = dc.check_dependencies(tool)
                names = [d["name"] for d in report["system_deps"]]
                assert "Python 3" not in names, (
                    f"Python 3 must not appear in {tool} system_deps"
                )


# ===========================================================================
# check_dependencies — unknown tool
# ===========================================================================

class TestCheckDependenciesUnknownTool:

    def test_all_satisfied_false(self):
        report = dc.check_dependencies("not_a_real_tool")
        assert report["all_satisfied"] is False

    def test_has_error_message(self):
        report = dc.check_dependencies("not_a_real_tool")
        assert report["error"] is not None
        assert "not_a_real_tool" in report["error"]

    def test_empty_dep_lists(self):
        report = dc.check_dependencies("not_a_real_tool")
        assert report["tool_deps"] == []
        assert report["system_deps"] == []

    def test_has_timestamp(self):
        report = dc.check_dependencies("not_a_real_tool")
        assert "T" in report["checked_at"]


# ===========================================================================
# check_dependencies — Ngspice
# (no tool deps, no required system deps — all_satisfied is always True)
# ===========================================================================

class TestCheckDependenciesNgspice:

    def test_all_satisfied_true_regardless_of_python(self):
        """
        Ngspice has no required deps in DEPENDENCY_MAP.
        all_satisfied must be True even if Python is absent.
        """
        with patch("core.dependency_checker.shutil.which", return_value=None):
            report = dc.check_dependencies("ngspice")
        assert report["all_satisfied"] is True

    def test_no_tool_deps(self):
        """Ngspice must have an empty tool_deps list."""
        report = dc.check_dependencies("ngspice")
        assert report["tool_deps"] == []

    def test_no_system_deps(self):
        """Ngspice must have an empty system_deps list (Python is app-level)."""
        report = dc.check_dependencies("ngspice")
        assert report["system_deps"] == []

    def test_python_not_in_system_deps(self):
        """Python 3 must not appear anywhere in the Ngspice dep report."""
        report = dc.check_dependencies("ngspice")
        names = [d["name"] for d in report["system_deps"]]
        assert "Python 3" not in names

    def test_display_name(self):
        assert dc.check_dependencies("ngspice")["display_name"] == "Ngspice"

    def test_error_is_none(self):
        assert dc.check_dependencies("ngspice")["error"] is None

    def test_report_keys(self):
        report = dc.check_dependencies("ngspice")
        for key in ("tool_name", "display_name", "all_satisfied",
                    "checked_at", "tool_deps", "system_deps", "error"):
            assert key in report


# ===========================================================================
# check_dependencies — KiCad
# (no required deps; Git is optional only)
# ===========================================================================

class TestCheckDependenciesKiCad:

    def test_all_satisfied_true_when_git_missing(self):
        """
        KiCad has no *required* deps. Git is optional.
        all_satisfied must be True even when Git is absent.
        """
        with patch("core.dependency_checker.shutil.which", return_value=None):
            report = dc.check_dependencies("kicad")
        assert report["all_satisfied"] is True

    def test_all_satisfied_true_when_ngspice_missing(self):
        """
        KiCad and Ngspice are independent tools.
        KiCad must be all_satisfied=True regardless of whether Ngspice exists.
        """
        with patch("core.dependency_checker.detect_tool", side_effect=_fake_detect_missing):
            with patch("core.dependency_checker.shutil.which", return_value=None):
                report = dc.check_dependencies("kicad")
        assert report["all_satisfied"] is True

    def test_no_tool_deps(self):
        """KiCad must have an empty tool_deps list (not dependent on ngspice)."""
        with patch("core.dependency_checker.shutil.which", return_value=None):
            report = dc.check_dependencies("kicad")
        assert report["tool_deps"] == []

    def test_ngspice_not_in_tool_deps(self):
        """ngspice must not appear in KiCad's tool_deps."""
        with patch("core.dependency_checker.shutil.which", return_value=None):
            report = dc.check_dependencies("kicad")
        tool_dep_names = [d["name"] for d in report["tool_deps"]]
        assert "ngspice" not in tool_dep_names

    def test_python_not_in_system_deps(self):
        """Python 3 must not appear in KiCad system_deps."""
        with patch("core.dependency_checker.shutil.which", return_value=None):
            report = dc.check_dependencies("kicad")
        names = [d["name"] for d in report["system_deps"]]
        assert "Python 3" not in names

    @patch("core.dependency_checker.shutil.which", return_value=None)
    def test_git_shown_as_optional_missing(self, mock_which):
        """Git must appear in system_deps as required=False, available=False."""
        report = dc.check_dependencies("kicad")
        git = next((d for d in report["system_deps"] if d["name"] == "Git"), None)
        assert git is not None, "Git dep entry missing from report"
        assert git["required"] is False
        assert git["available"] is False

    @patch("core.dependency_checker.shutil.which")
    def test_git_shown_as_optional_found(self, mock_which):
        """When Git is on PATH, it must appear as available=True (optional=False required)."""
        mock_which.return_value = "/usr/bin/git"
        report = dc.check_dependencies("kicad")
        git = next((d for d in report["system_deps"] if d["name"] == "Git"), None)
        assert git is not None
        assert git["available"] is True

    def test_display_name(self):
        with patch("core.dependency_checker.shutil.which", return_value=None):
            assert dc.check_dependencies("kicad")["display_name"] == "KiCad"

    def test_error_is_none(self):
        with patch("core.dependency_checker.shutil.which", return_value=None):
            assert dc.check_dependencies("kicad")["error"] is None


# ===========================================================================
# check_all_dependencies
# ===========================================================================

class TestCheckAllDependencies:

    @patch("core.dependency_checker.check_dependencies")
    def test_returns_all_tools(self, mock_check):
        mock_check.return_value = {"all_satisfied": True, "error": None}
        result = dc.check_all_dependencies()
        assert set(result.keys()) == set(dc.DEPENDENCY_MAP.keys())

    @patch("core.dependency_checker.check_dependencies")
    def test_calls_check_once_per_tool(self, mock_check):
        mock_check.return_value = {"all_satisfied": True, "error": None}
        dc.check_all_dependencies()
        assert mock_check.call_count == len(dc.DEPENDENCY_MAP)

    @patch("core.dependency_checker.check_dependencies")
    def test_returns_dict(self, mock_check):
        mock_check.return_value = {}
        assert isinstance(dc.check_all_dependencies(), dict)

    def test_both_tools_all_satisfied_no_required_deps(self):
        """
        With the corrected map, both tools have no required deps so
        check_all_dependencies must report all_satisfied=True for both.
        """
        with patch("core.dependency_checker.shutil.which", return_value=None):
            reports = dc.check_all_dependencies()
        assert reports["ngspice"]["all_satisfied"] is True
        assert reports["kicad"]["all_satisfied"] is True


# ===========================================================================
# get_missing_dependencies
# ===========================================================================

class TestGetMissingDependencies:

    def test_empty_for_ngspice_no_required_deps(self):
        """Ngspice has no required deps — missing list must always be empty."""
        missing = dc.get_missing_dependencies("ngspice")
        assert missing == []

    def test_empty_for_kicad_git_missing(self):
        """Git is optional — its absence must not appear in missing list."""
        with patch("core.dependency_checker.shutil.which", return_value=None):
            missing = dc.get_missing_dependencies("kicad")
        assert "Git" not in missing
        assert missing == []

    def test_empty_for_unknown_tool(self):
        assert dc.get_missing_dependencies("unknown_tool") == []


# ===========================================================================
# is_dependency_satisfied
# ===========================================================================

class TestIsDependencySatisfied:

    def test_true_for_ngspice_always(self):
        """Ngspice has no required deps — must always return True."""
        assert dc.is_dependency_satisfied("ngspice") is True

    def test_true_for_kicad_git_missing(self):
        """KiCad with Git missing must still return True (Git is optional)."""
        with patch("core.dependency_checker.shutil.which", return_value=None):
            assert dc.is_dependency_satisfied("kicad") is True

    def test_false_for_unknown_tool(self):
        assert dc.is_dependency_satisfied("ghost_tool") is False


# ===========================================================================
# _validate_python
# ===========================================================================

class TestValidatePython:

    def test_current_interpreter_valid(self):
        """The current interpreter must be accepted."""
        ok, note = dc._validate_python(sys.executable)
        assert ok is True
        assert note is None

    def test_windows_store_alias_rejected(self):
        """A path under WindowsApps must be rejected."""
        store = r"C:\Users\test\AppData\Local\Microsoft\WindowsApps\python3.EXE"
        ok, note = dc._validate_python(store)
        assert ok is False
        assert note is not None

    def test_windows_store_alias_case_insensitive(self):
        """Rejection must work regardless of path capitalisation."""
        store = r"C:\users\test\appdata\local\microsoft\WindowsApps\Python3.exe"
        ok, _ = dc._validate_python(store)
        assert ok is False

    def test_python2_binary_rejected(self, tmp_path):
        """A binary with 'python2' in its name must be rejected."""
        fake_py2 = str(tmp_path / "python2.7")
        ok, note = dc._validate_python(fake_py2)
        assert ok is False
        assert note is not None

    def test_python3_binary_accepted(self, tmp_path):
        """A binary with 'python3' in its name must be accepted."""
        fake_py3 = str(tmp_path / "python3.11")
        ok, note = dc._validate_python(fake_py3)
        assert ok is True
        assert note is None

    def test_plain_python_accepted_as_fallback(self, tmp_path):
        """
        A plain 'python' that is neither Store alias nor python2 must be
        accepted (modern Linux convention where python == python3).
        """
        fake_python = str(tmp_path / "python")
        ok, note = dc._validate_python(fake_python)
        assert ok is True
        assert note is None


# ===========================================================================
# _check_tool_deps (direct unit tests)
# ===========================================================================

class TestCheckToolDeps:

    @patch("core.dependency_checker.detect_tool", side_effect=_fake_detect_installed)
    def test_found_tool(self, mock_detect):
        result = dc._check_tool_deps(["ngspice"])
        assert result[0]["available"] is True
        assert result[0]["required"] is True
        assert result[0]["path"] == "/usr/bin/ngspice"

    @patch("core.dependency_checker.detect_tool", side_effect=_fake_detect_missing)
    def test_missing_tool(self, mock_detect):
        result = dc._check_tool_deps(["ngspice"])
        assert result[0]["available"] is False

    def test_empty_list(self):
        assert dc._check_tool_deps([]) == []

    @patch("core.dependency_checker.detect_tool", side_effect=_fake_detect_installed)
    def test_multiple_deps(self, mock_detect):
        result = dc._check_tool_deps(["ngspice", "kicad"])
        assert len(result) == 2


# ===========================================================================
# _check_system_deps (direct unit tests)
# ===========================================================================

class TestCheckSystemDeps:

    @patch("core.dependency_checker.shutil.which")
    def test_found_binary(self, mock_which):
        mock_which.return_value = "/usr/bin/git"
        defs = [{"name": "Git", "executables": ["git"], "required": False}]
        result = dc._check_system_deps(defs)
        assert result[0]["available"] is True
        assert result[0]["path"] == "/usr/bin/git"
        assert result[0]["executable"] == "git"

    @patch("core.dependency_checker.shutil.which", return_value=None)
    def test_missing_binary(self, mock_which):
        defs = [{"name": "Git", "executables": ["git"], "required": False}]
        result = dc._check_system_deps(defs)
        assert result[0]["available"] is False
        assert result[0]["path"] is None

    def test_empty_list(self):
        assert dc._check_system_deps([]) == []

    @patch("core.dependency_checker.shutil.which")
    def test_first_match_wins(self, mock_which):
        mock_which.side_effect = (
            lambda n: "/usr/bin/python3" if n == "python3" else None
        )
        defs = [{"name": "Python 3", "executables": ["python3", "python"],
                 "required": True}]
        result = dc._check_system_deps(defs)
        assert result[0]["executable"] == "python3"

    @patch("core.dependency_checker.shutil.which")
    def test_fallback_to_second_binary(self, mock_which):
        mock_which.side_effect = (
            lambda n: "/usr/bin/python" if n == "python" else None
        )
        defs = [{"name": "Python 3", "executables": ["python3", "python"],
                 "required": True}]
        result = dc._check_system_deps(defs)
        assert result[0]["executable"] == "python"

    def test_note_set_when_store_alias_found_but_no_fallback(self):
        """
        When all candidates are Store aliases, available must be False
        and the note must carry the rejection reason.
        """
        store = (
            r"C:\Users\test\AppData\Local\Microsoft\WindowsApps\python3.EXE"
        )
        with patch("core.dependency_checker.shutil.which", return_value=store):
            defs = [{"name": "Python 3", "executables": ["python3"],
                     "required": True}]
            result = dc._check_system_deps(defs)
        assert result[0]["available"] is False
        assert result[0]["note"] is not None

    def test_required_flag_preserved(self):
        with patch("core.dependency_checker.shutil.which", return_value=None):
            defs = [{"name": "Git", "executables": ["git"], "required": False}]
            result = dc._check_system_deps(defs)
        assert result[0]["required"] is False


# ===========================================================================
# _compute_overall_status
# ===========================================================================

class TestComputeOverallStatus:

    def test_true_when_all_available(self):
        assert dc._compute_overall_status(
            [{"required": True, "available": True}],
            [{"required": True, "available": True}],
        ) is True

    def test_false_when_required_missing(self):
        assert dc._compute_overall_status(
            [{"required": True, "available": False}], []
        ) is False

    def test_true_when_only_optional_missing(self):
        assert dc._compute_overall_status(
            [],
            [{"required": False, "available": False}],
        ) is True

    def test_true_with_empty_deps(self):
        assert dc._compute_overall_status([], []) is True


# ===========================================================================
# _list_missing
# ===========================================================================

class TestListMissing:

    def test_empty_when_all_available(self):
        assert dc._list_missing(
            [{"name": "ngspice", "required": True, "available": True}],
            [{"name": "Git",     "required": False, "available": False}],
        ) == []

    def test_includes_missing_required(self):
        missing = dc._list_missing(
            [{"name": "ngspice", "required": True, "available": False}],
            [{"name": "Python 3", "required": True, "available": False}],
        )
        assert "ngspice" in missing
        assert "Python 3" in missing

    def test_excludes_optional(self):
        assert dc._list_missing(
            [], [{"name": "Git", "required": False, "available": False}]
        ) == []

    def test_empty_inputs(self):
        assert dc._list_missing([], []) == []


# ===========================================================================
# _get_display_name
# ===========================================================================

class TestGetDisplayName:
    def test_ngspice(self):
        assert dc._get_display_name("ngspice") == "Ngspice"

    def test_kicad(self):
        assert dc._get_display_name("kicad") == "KiCad"

    def test_unknown_title_case(self):
        assert dc._get_display_name("my_tool") == "My_Tool"


# ===========================================================================
# _make_empty_report
# ===========================================================================

class TestMakeEmptyReport:

    def test_has_all_keys(self):
        report = dc._make_empty_report("t", error="oops")
        for key in ("tool_name", "display_name", "all_satisfied",
                    "checked_at", "tool_deps", "system_deps", "error"):
            assert key in report

    def test_all_satisfied_false(self):
        assert dc._make_empty_report("t")["all_satisfied"] is False

    def test_error_propagated(self):
        assert dc._make_empty_report("t", error="oops")["error"] == "oops"

    def test_empty_dep_lists(self):
        r = dc._make_empty_report("t")
        assert r["tool_deps"] == []
        assert r["system_deps"] == []
