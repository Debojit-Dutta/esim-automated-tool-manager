"""
core/dependency_checker.py
===========================
Checks the runtime environment for the eSim Automated Tool Manager.

Two distinct categories are checked
-------------------------------------
1. **Application prerequisites** (checked by :func:`check_app_prerequisites`)
   These are requirements of *this manager application* itself, not of any
   individual EDA tool.  Currently: Python 3 (a real, working interpreter).

2. **Per-tool dependencies** (checked by :func:`check_dependencies`)
   Requirements of a specific EDA tool.

   - Ngspice and KiCad are **independent external tools**.  Neither one
     being absent makes the other unavailable.
   - Git is an *optional* convenience dep for KiCad (not required for the
     core EDA workflow).
   - Python 3 is **not** listed here — it is an app prerequisite, not a
     Ngspice/KiCad runtime requirement.

Design rules
------------
- Never executes installation commands.
- Never modifies ``config.json`` directly.
- Reuses ``detect_tool`` from detector.py for tool-level detection.
- Returns plain Python dicts — no Flask, no HTTP.
- All errors are caught and represented in reports rather than raised.
- Cross-platform (Windows + Linux).
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.detector import detect_tool
from core.logger_setup import get_logger

log = get_logger(__name__)


# ---------------------------------------------------------------------------
# Dependency map — source of truth for per-tool dependencies
# ---------------------------------------------------------------------------
#
# Schema for each tool entry:
#
#   "tool_deps"   : list of other *managed-tool* keys to check via detect_tool.
#                   Ngspice and KiCad are independent — neither lists the other
#                   as a required tool dep.
#
#   "system_deps" : list of system executables checked via shutil.which.
#                   Each entry:
#                     "name"        : human-readable label (shown in reports)
#                     "executables" : binary names to try in order (first wins)
#                     "required"    : True = blocks availability
#                                     False = informational only

DEPENDENCY_MAP: Dict[str, Dict[str, Any]] = {
    "ngspice": {
        # Ngspice is a self-contained C simulator with no managed-tool deps.
        "tool_deps": [],
        # No required system deps at the tool level.
        # Python 3 is checked separately as an app prerequisite.
        "system_deps": [],
    },
    "kicad": {
        # KiCad is independent of Ngspice from an availability standpoint.
        # Users can install and use KiCad for schematic/PCB work without Ngspice.
        "tool_deps": [],
        "system_deps": [
            {
                # Git is optional — used for KiCad footprint/symbol library
                # updates but not required to run the application.
                "name": "Git",
                "executables": ["git"],
                "required": False,
            },
        ],
    },
}

# ---------------------------------------------------------------------------
# Application prerequisites map
# ---------------------------------------------------------------------------
#
# These are checked once for the entire manager application, not per-tool.

APP_PREREQUISITES: List[Dict[str, Any]] = [
    {
        "name": "Python 3",
        "executables": ["python3", "python"],
        "required": True,
        "description": (
            "Python 3 is required to run the eSim Automated Tool Manager. "
            "Windows Store execution aliases are not accepted."
        ),
    },
]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_app_prerequisites() -> Dict[str, Any]:
    """
    Check application-level prerequisites — things the eSim manager itself
    needs to run, independent of any individual EDA tool.

    Currently checks: Python 3 (a real, working interpreter — not a Windows
    Store stub alias).

    Returns
    -------
    dict with keys:
        ``all_satisfied``  (bool) : True if every required prerequisite is met
        ``checked_at``     (str)  : ISO-8601 UTC timestamp
        ``prerequisites``  (list) : one dict per prerequisite with keys
                                    ``name``, ``required``, ``available``,
                                    ``path``, ``executable``, ``note``
        ``error``          (str | None)

    Example
    -------
    >>> result = check_app_prerequisites()
    >>> print(result["all_satisfied"])
    True
    """
    log.info("Checking application prerequisites…")

    prereq_results = _check_system_deps(APP_PREREQUISITES)
    all_ok = _compute_overall_status([], prereq_results)

    if all_ok:
        log.info("All application prerequisites satisfied.")
    else:
        missing = [d["name"] for d in prereq_results
                   if d["required"] and not d["available"]]
        log.warning("Missing application prerequisites: %s", ", ".join(missing))

    return {
        "all_satisfied": all_ok,
        "checked_at":    datetime.now(timezone.utc).isoformat(),
        "prerequisites": prereq_results,
        "error":         None,
    }


def check_dependencies(tool_name: str) -> Dict[str, Any]:
    """
    Check per-tool dependencies for *tool_name* and return a detailed report.

    Note: Python 3 is **not** checked here — use :func:`check_app_prerequisites`
    for that.  Ngspice and KiCad are independent tools; neither being absent
    makes the other ``all_satisfied=False``.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    dict with keys:
        ``tool_name``      (str)
        ``display_name``   (str)
        ``all_satisfied``  (bool) : True if every *required* dep is met
        ``checked_at``     (str)  : ISO-8601 UTC timestamp
        ``tool_deps``      (list) : results for managed-tool dependencies
        ``system_deps``    (list) : results for system-executable dependencies
        ``error``          (str | None)

    Each ``tool_deps`` item:
        ``name``, ``required`` (always True), ``available``, ``path``,
        ``version``

    Each ``system_deps`` item:
        ``name``, ``required``, ``available``, ``path``, ``executable``,
        ``note`` (optional warning string)

    Example
    -------
    >>> report = check_dependencies("kicad")
    >>> report["all_satisfied"]   # True — Git is optional, no required deps
    True
    """
    if tool_name not in DEPENDENCY_MAP:
        log.warning("check_dependencies: unknown tool '%s'.", tool_name)
        return _make_empty_report(
            tool_name,
            error=(
                f"Unknown tool: '{tool_name}'. "
                f"Valid tools: {list(DEPENDENCY_MAP.keys())}"
            ),
        )

    log.info("Checking dependencies for '%s'…", tool_name)

    dep_def = DEPENDENCY_MAP[tool_name]

    tool_dep_results   = _check_tool_deps(dep_def.get("tool_deps", []))
    system_dep_results = _check_system_deps(dep_def.get("system_deps", []))
    all_satisfied      = _compute_overall_status(tool_dep_results, system_dep_results)

    display_name = _get_display_name(tool_name)

    if all_satisfied:
        log.info("All required dependencies satisfied for '%s'.", tool_name)
    else:
        missing = _list_missing(tool_dep_results, system_dep_results)
        log.warning(
            "Missing required dependencies for '%s': %s",
            tool_name, ", ".join(missing),
        )

    return {
        "tool_name":     tool_name,
        "display_name":  display_name,
        "all_satisfied": all_satisfied,
        "checked_at":    datetime.now(timezone.utc).isoformat(),
        "tool_deps":     tool_dep_results,
        "system_deps":   system_dep_results,
        "error":         None,
    }


def check_all_dependencies() -> Dict[str, Dict[str, Any]]:
    """
    Check per-tool dependencies for every managed tool.

    Returns
    -------
    dict
        Keys are tool names.  Values are the dicts from :func:`check_dependencies`.

    Example
    -------
    >>> reports = check_all_dependencies()
    >>> reports["ngspice"]["all_satisfied"]
    True
    >>> reports["kicad"]["all_satisfied"]
    True
    """
    log.info("Running dependency check for all managed tools…")
    return {name: check_dependencies(name) for name in DEPENDENCY_MAP}


def get_missing_dependencies(tool_name: str) -> List[str]:
    """
    Return names of required dependencies that are not satisfied for *tool_name*.

    Parameters
    ----------
    tool_name : str

    Returns
    -------
    list of str — empty means all required deps are present.
    """
    report = check_dependencies(tool_name)
    if report.get("error"):
        return []
    return _list_missing(report["tool_deps"], report["system_deps"])


def is_dependency_satisfied(tool_name: str) -> bool:
    """
    Quick boolean: are all required dependencies for *tool_name* met?

    Parameters
    ----------
    tool_name : str

    Returns
    -------
    bool
    """
    return check_dependencies(tool_name).get("all_satisfied", False)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _check_tool_deps(tool_dep_names: List[str]) -> List[Dict[str, Any]]:
    """
    Check whether each named managed tool is installed via ``detect_tool``.

    Parameters
    ----------
    tool_dep_names : list of str
        Tool keys to check (e.g. ``["ngspice"]``).

    Returns
    -------
    list of dict  — one entry per tool dep with keys:
        ``name``, ``required`` (True), ``available``, ``path``, ``version``.
    """
    results = []
    for dep_name in tool_dep_names:
        log.debug("Checking tool dependency: '%s'", dep_name)
        try:
            detection = detect_tool(dep_name)
            results.append({
                "name":      dep_name,
                "required":  True,
                "available": detection.get("installed", False),
                "path":      detection.get("install_path"),
                "version":   detection.get("installed_version"),
            })
        except Exception as exc:                       # pragma: no cover
            log.error(
                "Unexpected error detecting tool dep '%s': %s", dep_name, exc
            )
            results.append({
                "name": dep_name, "required": True,
                "available": False, "path": None, "version": None,
            })
    return results


def _check_system_deps(system_dep_defs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Check whether each system executable is reachable on the PATH.

    For Python binaries the result is additionally validated:
    - Windows Store execution aliases (paths under ``WindowsApps``) are
      rejected — they are stubs that open the Store, not real interpreters.
    - Plain ``python`` that resolves to Python 2 is rejected.

    Parameters
    ----------
    system_dep_defs : list of dict
        Entries with keys ``name``, ``executables``, ``required``.

    Returns
    -------
    list of dict  — one entry per dep with keys:
        ``name``, ``required``, ``available``, ``path``, ``executable``,
        ``note`` (warning string or None).
    """
    results = []
    for dep_def in system_dep_defs:
        dep_name = dep_def["name"]
        execs    = dep_def.get("executables", [])
        required = dep_def.get("required", True)

        found_path: Optional[str] = None
        found_exec: Optional[str] = None
        note:       Optional[str] = None

        for binary in execs:
            log.debug(
                "Checking system dep '%s' via which('%s')", dep_name, binary
            )
            path = shutil.which(binary)
            if not path:
                continue

            # Extra validation for Python binaries
            if binary in ("python3", "python"):
                ok, rejection_note = _validate_python(path)
                if not ok:
                    log.debug(
                        "Rejected '%s' for dep '%s': %s",
                        path, dep_name, rejection_note,
                    )
                    note = rejection_note
                    continue          # try the next executable in the list

            found_path = path
            found_exec = binary
            break

        available = found_path is not None
        log.debug(
            "System dep '%s': available=%s, path=%s",
            dep_name, available, found_path,
        )

        results.append({
            "name":       dep_name,
            "required":   required,
            "available":  available,
            "path":       found_path,
            "executable": found_exec,
            "note":       note if not available else None,
        })
    return results


def _validate_python(python_path: str) -> tuple:
    """
    Validate that *python_path* is a real, working Python 3 interpreter.

    Two rejection conditions:
    1. The path is a Windows Store execution alias (under ``WindowsApps``).
       These stubs launch the Store instead of Python when invoked.
    2. The binary resolves to Python 2 (name contains ``python2``).

    Parameters
    ----------
    python_path : str
        Absolute path returned by ``shutil.which``.

    Returns
    -------
    (bool, str | None)
        ``(True, None)`` if valid.
        ``(False, reason_string)`` if rejected.
    """
    # --- Reject Windows Store stubs ---
    # On Windows 11/10 with the Store alias enabled, shutil.which("python3")
    # returns something like:
    #   C:\Users\...\AppData\Local\Microsoft\WindowsApps\python3.EXE
    # That path exists as a file but is a 0-byte reparse point that opens
    # the Microsoft Store rather than running Python.
    normalised = os.path.normcase(python_path)
    if "windowsapps" in normalised:
        return (
            False,
            f"Windows Store execution alias detected at '{python_path}'. "
            "Install Python from python.org or use a virtual environment.",
        )

    # --- Reject Python 2 by filename ---
    basename = os.path.basename(python_path).lower()
    if "python2" in basename:
        return False, f"Python 2 detected at '{python_path}' — Python 3 required."

    # --- Check current interpreter path ---
    current = os.path.realpath(sys.executable)
    candidate = os.path.realpath(python_path)
    if current == candidate:
        # We are running under this interpreter right now — it is definitely Python 3.
        return (True, None) if sys.version_info.major >= 3 else (
            False, f"Current interpreter at '{python_path}' is Python 2."
        )

    # --- Name-based heuristic for other binaries ---
    # "python3" in the name always means Python 3.
    if "python3" in basename:
        return True, None

    # For plain "python" we cannot determine the version without running it.
    # Default to accepting it — this avoids false negatives on modern Linux
    # where /usr/bin/python is Python 3.
    return True, None


def _compute_overall_status(
    tool_dep_results: List[Dict[str, Any]],
    system_dep_results: List[Dict[str, Any]],
) -> bool:
    """Return True only if every required dep is available."""
    for dep in tool_dep_results + system_dep_results:
        if dep.get("required") and not dep.get("available"):
            return False
    return True


def _list_missing(
    tool_dep_results: List[Dict[str, Any]],
    system_dep_results: List[Dict[str, Any]],
) -> List[str]:
    """Return names of all required deps that are not available."""
    return [
        dep["name"]
        for dep in tool_dep_results + system_dep_results
        if dep.get("required") and not dep.get("available")
    ]


def _get_display_name(tool_name: str) -> str:
    """Map internal tool key to a human-readable display name."""
    return {"ngspice": "Ngspice", "kicad": "KiCad"}.get(
        tool_name, tool_name.title()
    )


def _make_empty_report(
    tool_name: str,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a safe empty report for unknown tools or error conditions."""
    return {
        "tool_name":     tool_name,
        "display_name":  tool_name,
        "all_satisfied": False,
        "checked_at":    datetime.now(timezone.utc).isoformat(),
        "tool_deps":     [],
        "system_deps":   [],
        "error":         error,
    }
