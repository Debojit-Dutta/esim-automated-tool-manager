"""
core/detector.py
=================
Detects whether Ngspice and KiCad are installed on the current system,
finds their executable paths, and reads their installed version strings.

Design decisions
----------------
- Uses ``shutil.which`` as the primary detection method.  This searches
  the system PATH just like a shell would — no hardcoded paths.
- Falls back to a list of known common installation directories if
  ``shutil.which`` returns nothing (useful on Windows where EXEs may not
  be on the PATH after installation).
- Version is obtained by running the tool with its version flag and
  parsing the first line of its output.  ``subprocess`` is called with
  ``shell=False`` and a short timeout so it cannot block forever.
- All errors (tool not found, permission denied, bad output, timeout) are
  caught and logged; the function never raises to the caller.
- Returns a plain dictionary so callers (Flask routes, tests, scripts) can
  all consume the same data structure.
"""

import os
import platform
import re
import shutil
import subprocess
from typing import Any, Dict, List, Optional

from core.logger_setup import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Tool definitions
# ---------------------------------------------------------------------------

# Each entry describes one managed tool.
# ``version_commands`` is a list of [cmd, args...] lists to try in order
# until one succeeds.  This handles tools that use different flags on
# different platforms or versions.
_TOOL_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "ngspice": {
        "display_name": "Ngspice",
        # Binary names to look up with shutil.which
        "binary_names": {
            "windows": ["ngspice.exe", "ngspice"],
            "linux":   ["ngspice"],
        },
        # Common fallback directories where the binary might live if not on PATH
        "fallback_dirs": {
            "windows": [
                r"C:\Program Files\Spice64\bin",
                r"C:\Program Files (x86)\Spice\bin",
                r"C:\ngspice\bin",
            ],
            "linux": [
                "/usr/bin",
                "/usr/local/bin",
                "/opt/ngspice/bin",
            ],
        },
        # Commands to run to get the version string (tried in order).
        "version_commands": [
            ["ngspice", "--version"],
            ["ngspice", "-v"],
        ],
        # Regex to extract a version number from the command output.
        # Matches patterns like "ngspice-36", "ngspice 36.1", "36.1.0"
        "version_pattern": r"ngspice[- ]?(\d+[\.\d]*)",
    },
    "kicad": {
        "display_name": "KiCad",
        "binary_names": {
            "windows": ["kicad.exe", "kicad"],
            "linux":   ["kicad"],
        },
        "fallback_dirs": {
            "windows": [
                r"C:\Program Files\KiCad\8.0\bin",
                r"C:\Program Files\KiCad\7.0\bin",
                r"C:\Program Files\KiCad\6.0\bin",
                r"C:\Program Files\KiCad\bin",
            ],
            "linux": [
                "/usr/bin",
                "/usr/local/bin",
                "/opt/kicad/bin",
            ],
        },
        "version_commands": [
            ["kicad", "--version"],
        ],
        # KiCad outputs something like "8.0.1" or "Application: kicad 8.0.1"
        "version_pattern": r"(\d+\.\d+[\.\d]*)",
    },
}

# Subprocess timeout in seconds.  Prevents the app from hanging if a tool
# starts but never finishes printing its version.
_VERSION_TIMEOUT = 10  # seconds


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def detect_tool(tool_name: str) -> Dict[str, Any]:
    """
    Detect whether *tool_name* is installed and return a status dictionary.

    Parameters
    ----------
    tool_name : str
        One of the keys in ``_TOOL_DEFINITIONS`` — ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    dict with keys:
        - ``name``              (str)  : internal key, e.g. ``"ngspice"``
        - ``display_name``      (str)  : human-friendly name
        - ``installed``         (bool) : ``True`` if the binary was found
        - ``install_path``      (str | None) : full path to the executable
        - ``installed_version`` (str | None) : version string, e.g. ``"36.1"``
        - ``error``             (str | None) : error message if detection failed

    Example
    -------
    >>> result = detect_tool("ngspice")
    >>> print(result["installed"], result["installed_version"])
    True 36.1
    """
    if tool_name not in _TOOL_DEFINITIONS:
        log.warning("detect_tool: unknown tool '%s'.", tool_name)
        return _make_result(tool_name, tool_name, installed=False,
                            error=f"Unknown tool: '{tool_name}'")

    defn = _TOOL_DEFINITIONS[tool_name]
    display_name = defn["display_name"]

    log.info("Detecting %s…", display_name)

    # Step 1 — find the executable path
    install_path = _find_binary(tool_name, defn)

    if install_path is None:
        log.info("%s not found on this system.", display_name)
        return _make_result(tool_name, display_name, installed=False)

    log.info("%s found at: %s", display_name, install_path)

    # Step 2 — read the installed version
    version = _get_version(tool_name, defn, install_path)

    return _make_result(
        tool_name, display_name,
        installed=True,
        install_path=install_path,
        installed_version=version,
    )


def detect_all_tools() -> Dict[str, Dict[str, Any]]:
    """
    Detect all managed tools and return a combined status dictionary.

    Returns
    -------
    dict
        Keys are tool names (``"ngspice"``, ``"kicad"``).
        Values are the same dictionaries returned by :func:`detect_tool`.

    Example
    -------
    >>> results = detect_all_tools()
    >>> for name, info in results.items():
    ...     print(name, info["installed"])
    ngspice True
    kicad False
    """
    results: Dict[str, Dict[str, Any]] = {}
    for tool_name in _TOOL_DEFINITIONS:
        results[tool_name] = detect_tool(tool_name)
    return results


def get_installed_version(tool_name: str) -> Optional[str]:
    """
    Return only the version string for *tool_name*, or ``None`` if not found.

    This is a thin convenience wrapper around :func:`detect_tool` for callers
    that only need the version and already know the tool is installed.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    str or None
        Version string such as ``"36.1"`` or ``None``.
    """
    return detect_tool(tool_name).get("installed_version")


def get_install_path(tool_name: str) -> Optional[str]:
    """
    Return the filesystem path to the *tool_name* binary, or ``None``.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    str or None
        Absolute path to the executable or ``None`` if not found.
    """
    return detect_tool(tool_name).get("install_path")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_platform_key() -> str:
    """
    Return ``"windows"`` on Windows, ``"linux"`` on Linux/macOS.

    macOS is treated as Linux-like for binary name and fallback dir purposes
    (most tools install to /usr/local/bin via Homebrew).
    """
    return "windows" if platform.system().lower() == "windows" else "linux"


def _find_binary(tool_name: str, defn: Dict[str, Any]) -> Optional[str]:
    """
    Locate the tool's executable using ``shutil.which`` and fallback dirs.

    Parameters
    ----------
    tool_name : str
        Tool key (used only for logging).
    defn : dict
        The tool's entry from ``_TOOL_DEFINITIONS``.

    Returns
    -------
    str or None
        Absolute path to the executable, or ``None`` if not found anywhere.
    """
    os_key = _get_platform_key()
    binary_names: List[str] = defn["binary_names"].get(os_key, [])
    fallback_dirs: List[str] = defn["fallback_dirs"].get(os_key, [])

    # --- Primary: shutil.which searches PATH ---
    for binary in binary_names:
        path = shutil.which(binary)
        if path:
            log.debug("shutil.which found '%s' at '%s'.", binary, path)
            return path

    # --- Fallback: check known installation directories ---
    for directory in fallback_dirs:
        for binary in binary_names:
            candidate = os.path.join(directory, binary)
            if os.path.isfile(candidate):
                log.debug(
                    "Fallback search found '%s' at '%s'.", binary, candidate
                )
                return candidate

    return None


def _get_version(
    tool_name: str,
    defn: Dict[str, Any],
    install_path: str,
) -> Optional[str]:
    """
    Run the tool with its version flag and parse the version number.

    Parameters
    ----------
    tool_name : str
        Tool key (for logging).
    defn : dict
        The tool's entry from ``_TOOL_DEFINITIONS``.
    install_path : str
        Full path to the executable (used as the first element of the
        command list to avoid relying on PATH for the subprocess call).

    Returns
    -------
    str or None
        Parsed version string, or ``None`` if the version cannot be read.
    """
    version_pattern: str = defn["version_pattern"]
    version_commands: List[List[str]] = defn["version_commands"]

    for cmd_template in version_commands:
        # Replace the binary name in the command with the resolved path.
        cmd = [install_path] + cmd_template[1:]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,   # capture both stdout and stderr
                text=True,             # decode bytes to str automatically
                shell=False,           # never use shell=True (security)
                timeout=_VERSION_TIMEOUT,
            )
            # Some tools print version to stderr (e.g. older ngspice builds).
            output = (result.stdout + "\n" + result.stderr).strip()
            version = _parse_version(output, version_pattern)
            if version:
                log.debug("Version for %s: %s", tool_name, version)
                return version

        except FileNotFoundError:
            log.warning(
                "Cannot run version command for %s — binary not found: %s",
                tool_name, cmd[0],
            )

        except subprocess.TimeoutExpired:
            log.warning(
                "Version command timed out for %s (command: %s).",
                tool_name, " ".join(cmd),
            )

        except OSError as exc:
            log.warning(
                "OS error running version command for %s: %s", tool_name, exc
            )

    log.warning("Could not determine version for %s.", tool_name)
    return None


def _parse_version(output: str, pattern: str) -> Optional[str]:
    """
    Extract a version string from *output* using *pattern*.

    Parameters
    ----------
    output : str
        Combined stdout + stderr from the version command.
    pattern : str
        A regex pattern with one capturing group for the version number.

    Returns
    -------
    str or None
        The first match of the capturing group, or ``None``.

    Example
    -------
    >>> _parse_version("ngspice-36 : Circuit level simulation program", r"ngspice[- ]?(\\d+[\\.]\\d*)")
    '36'
    """
    match = re.search(pattern, output, re.IGNORECASE)
    if match:
        return match.group(1)
    return None


def _make_result(
    name: str,
    display_name: str,
    installed: bool,
    install_path: Optional[str] = None,
    installed_version: Optional[str] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Build and return a standardised result dictionary.

    All callers within this module should use this helper so that the
    returned structure is always consistent.

    Parameters
    ----------
    name : str
        Internal tool key.
    display_name : str
        Human-readable name.
    installed : bool
        Whether the tool binary was found.
    install_path : str, optional
        Path to the executable.
    installed_version : str, optional
        Parsed version string.
    error : str, optional
        Error message if something went wrong.

    Returns
    -------
    dict
    """
    return {
        "name": name,
        "display_name": display_name,
        "installed": installed,
        "install_path": install_path,
        "installed_version": installed_version,
        "error": error,
    }
