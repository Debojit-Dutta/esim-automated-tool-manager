"""
core/updater.py
================
Checks for available updates and triggers upgrades for Ngspice and KiCad.

Design principles
-----------------
- **Version comparison via ``packaging.version``** — PEP-440 compliant; never
  manual string splitting.
- **Explicit confirmation required** — no tool is updated without the caller
  passing ``confirmed=True``.
- **Dry-run mode** — pass ``dry_run=True`` to preview the upgrade command
  without executing it.
- **Allowlist** — only tool names present in ``UPDATE_SPECS`` are accepted.
- **shell=False** everywhere — no shell injection is possible.
- **Timeouts** — every subprocess call is bounded.
- **No privilege escalation** — the module never calls ``sudo`` or ``runas``.

Update strategy
---------------
On **Windows** winget / choco are used to fetch the latest published version
and to run the upgrade command.

On **Linux** apt-get / dnf are queried for the available package version and
the standard upgrade invocation is used.

Version discovery
-----------------
``get_latest_version()`` probes the package manager for the newest available
version string without triggering an install.  The exact sub-command differs
per manager:

  winget   : ``winget show --id <pkg>`` — parses "Version:" field
  choco    : ``choco info <pkg> --limitoutput`` — parses first token after |
  apt-get  : ``apt-cache policy <pkg>`` — parses "Candidate:" field
  dnf      : ``dnf info <pkg>`` — parses "Version" field

If the latest version cannot be determined (network unavailable, PM missing),
``get_latest_version()`` returns ``None`` and the caller is informed.
"""

import platform
import re
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from packaging.version import Version, InvalidVersion

from core.config_manager import update_tool_config
from core.detector import detect_tool
from core.logger_setup import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

UPDATE_TIMEOUT_SECONDS = 600   # 10 minutes — same as installer
PM_QUERY_TIMEOUT       = 30    # seconds for version-query subprocesses
PM_PROBE_TIMEOUT       = 15    # seconds for --version probe


# ---------------------------------------------------------------------------
# Update specifications (source of truth)
# ---------------------------------------------------------------------------
#
# ``UPDATE_SPECS`` maps tool name → platform-specific upgrade commands and
# the query commands used to discover the latest available version.
#
# ``upgrade_commands``  : argv list to run the actual upgrade.
# ``query_commands``    : argv list to query the latest available version.
# ``query_parser``      : key identifying which regex parser to apply to output.

UPDATE_SPECS: Dict[str, Dict[str, Any]] = {
    "ngspice": {
        "display_name": "Ngspice",
        "upgrade_commands": {
            "winget": [
                "winget", "upgrade",
                "--id", "ngspice.ngspice",
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            "choco": ["choco", "upgrade", "ngspice", "--yes"],
            "apt-get": ["apt-get", "install", "--only-upgrade", "--yes", "ngspice"],
            "dnf": ["dnf", "upgrade", "--assumeyes", "ngspice"],
        },
        "query_commands": {
            "winget":  ["winget",  "show",   "--id",  "ngspice.ngspice", "--exact"],
            "choco":   ["choco",   "info",   "ngspice", "--limitoutput"],
            "apt-get": ["apt-cache", "policy", "ngspice"],
            "dnf":     ["dnf",     "info",   "ngspice"],
        },
        "query_parser": {
            "winget":  "winget_version",
            "choco":   "choco_version",
            "apt-get": "apt_candidate",
            "dnf":     "dnf_version",
        },
    },
    "kicad": {
        "display_name": "KiCad",
        "upgrade_commands": {
            "winget": [
                "winget", "upgrade",
                "--id", "KiCad.KiCad",
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            "choco": ["choco", "upgrade", "kicad", "--yes"],
            "apt-get": ["apt-get", "install", "--only-upgrade", "--yes", "kicad"],
            "dnf": ["dnf", "upgrade", "--assumeyes", "kicad"],
        },
        "query_commands": {
            "winget":  ["winget",  "show",   "--id",  "KiCad.KiCad", "--exact"],
            "choco":   ["choco",   "info",   "kicad", "--limitoutput"],
            "apt-get": ["apt-cache", "policy", "kicad"],
            "dnf":     ["dnf",     "info",   "kicad"],
        },
        "query_parser": {
            "winget":  "winget_version",
            "choco":   "choco_version",
            "apt-get": "apt_candidate",
            "dnf":     "dnf_version",
        },
    },
}

# Package manager detection order per platform (same as installer).
_PM_ORDER = {
    "windows": ["winget", "choco"],
    "linux":   ["apt-get", "dnf"],
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def check_for_update(tool_name: str) -> Dict[str, Any]:
    """
    Check whether a newer version of *tool_name* is available.

    Does **not** install or modify anything.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    dict with keys:
        ``tool_name``          (str)
        ``display_name``       (str)
        ``installed_version``  (str | None)  : currently installed version
        ``latest_version``     (str | None)  : newest available version
        ``update_available``   (bool)        : True if latest > installed
        ``package_manager``    (str | None)  : PM used for the query
        ``error``              (str | None)  : human-readable problem description
        ``timestamp``          (str)         : ISO-8601 UTC
    """
    if tool_name not in UPDATE_SPECS:
        log.warning("check_for_update: unknown tool '%s'.", tool_name)
        return _make_check_result(
            tool_name, tool_name,
            error=f"Unknown tool: '{tool_name}'. Supported: {list(UPDATE_SPECS.keys())}",
        )

    display_name = UPDATE_SPECS[tool_name]["display_name"]

    # ── Current installed version ────────────────────────────────────────────
    detection = detect_tool(tool_name)
    installed_version = detection.get("installed_version")

    if not detection.get("installed"):
        log.info("%s is not installed; cannot check for update.", display_name)
        return _make_check_result(
            tool_name, display_name,
            installed_version=None,
            error=f"{display_name} is not installed.",
        )

    # ── Package manager ──────────────────────────────────────────────────────
    pm_name, pm_path = _detect_package_manager()
    if pm_name is None:
        return _make_check_result(
            tool_name, display_name,
            installed_version=installed_version,
            package_manager=None,
            error="No supported package manager found.",
        )

    # ── Latest available version ─────────────────────────────────────────────
    latest_version = get_latest_version(tool_name, pm_name, pm_path)

    # ── Compare ──────────────────────────────────────────────────────────────
    update_available = _is_newer(latest_version, installed_version)

    if update_available:
        log.info(
            "%s: update available — installed=%s  latest=%s",
            display_name, installed_version, latest_version,
        )
    else:
        log.info(
            "%s: up-to-date (installed=%s, latest=%s).",
            display_name, installed_version, latest_version,
        )

    return _make_check_result(
        tool_name, display_name,
        installed_version=installed_version,
        latest_version=latest_version,
        update_available=update_available,
        package_manager=pm_name,
    )


def update_tool(
    tool_name: str,
    *,
    confirmed: bool = False,
    dry_run: bool = False,
    timeout: int = UPDATE_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """
    Update *tool_name* to the latest version using the system's package manager.

    **Safety gate:** the upgrade command is only executed when
    ``confirmed=True`` **and** ``dry_run=False``.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.
    confirmed : bool, keyword-only
        Must be ``True`` to execute the upgrade.  Defaults to ``False``.
    dry_run : bool, keyword-only
        When ``True``, return the command that *would* be run without running it.
    timeout : int, keyword-only
        Maximum seconds to wait for the package manager to finish.

    Returns
    -------
    dict with keys:
        ``tool_name``       (str)
        ``display_name``    (str)
        ``status``          (str)  : ``"dry_run"`` | ``"not_confirmed"`` |
                                     ``"success"`` | ``"not_installed"`` |
                                     ``"no_package_manager"`` | ``"failed"`` |
                                     ``"error"``
        ``command``         (list | None)
        ``package_manager`` (str | None)
        ``return_code``     (int | None)
        ``output``          (str | None)
        ``verified``        (bool)
        ``error``           (str | None)
        ``timestamp``       (str)
    """
    if tool_name not in UPDATE_SPECS:
        log.warning("update_tool: unknown tool '%s'.", tool_name)
        return _make_update_result(
            tool_name, tool_name,
            status="error",
            error=f"Unknown tool: '{tool_name}'. Supported: {list(UPDATE_SPECS.keys())}",
        )

    spec         = UPDATE_SPECS[tool_name]
    display_name = spec["display_name"]

    # ── Must be installed first ───────────────────────────────────────────────
    if not dry_run:
        detection = detect_tool(tool_name)
        if not detection.get("installed"):
            log.info(
                "%s is not installed — cannot update. Install it first.",
                display_name,
            )
            return _make_update_result(
                tool_name, display_name,
                status="not_installed",
                error=f"{display_name} is not installed. Use Install instead.",
            )

    # ── Package manager ──────────────────────────────────────────────────────
    pm_name, pm_path = _detect_package_manager()
    if pm_name is None:
        return _make_update_result(
            tool_name, display_name,
            status="no_package_manager",
            error=(
                "No supported package manager found. "
                "On Windows install winget or Chocolatey; "
                "on Linux install apt or dnf."
            ),
        )

    # ── Build upgrade command ─────────────────────────────────────────────────
    cmd = _build_upgrade_command(tool_name, pm_name, pm_path)
    if cmd is None:
        return _make_update_result(
            tool_name, display_name,
            status="error",
            package_manager=pm_name,
            error=(
                f"No upgrade command defined for '{tool_name}' "
                f"with package manager '{pm_name}'."
            ),
        )

    # ── Dry-run ───────────────────────────────────────────────────────────────
    if dry_run:
        log.info(
            "[DRY RUN] Would upgrade %s using %s: %s",
            display_name, pm_name, " ".join(cmd),
        )
        return _make_update_result(
            tool_name, display_name,
            status="dry_run",
            command=cmd,
            package_manager=pm_name,
        )

    # ── Confirmation gate ─────────────────────────────────────────────────────
    if not confirmed:
        log.warning(
            "update_tool('%s') called without confirmed=True — aborting.",
            tool_name,
        )
        return _make_update_result(
            tool_name, display_name,
            status="not_confirmed",
            command=cmd,
            package_manager=pm_name,
            error=(
                "Update requires explicit confirmation. "
                "Call update_tool(..., confirmed=True) to proceed."
            ),
        )

    # ── Execute upgrade ───────────────────────────────────────────────────────
    log.info(
        "Upgrading %s via %s: %s",
        display_name, pm_name, " ".join(cmd),
    )
    return _run_upgrade(tool_name, display_name, pm_name, cmd, timeout)


def get_latest_version(
    tool_name: str,
    pm_name: str,
    pm_path: Optional[str],
) -> Optional[str]:
    """
    Query the package manager for the latest available version of *tool_name*.

    Returns
    -------
    str or None — version string (e.g. ``"36.1"``), or ``None`` on failure.
    """
    spec = UPDATE_SPECS.get(tool_name)
    if spec is None:
        return None

    query_template = spec.get("query_commands", {}).get(pm_name)
    if query_template is None:
        return None

    cmd    = list(query_template)
    cmd[0] = pm_path if pm_path else cmd[0]

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=PM_QUERY_TIMEOUT,
        )
        output = result.stdout + "\n" + result.stderr
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError) as exc:
        log.debug("Version query for '%s' via %s failed: %s", tool_name, pm_name, exc)
        return None

    parser_key = spec.get("query_parser", {}).get(pm_name)
    return _parse_latest_version(output, parser_key)


def get_update_command(
    tool_name: str,
    package_manager: Optional[str] = None,
) -> Optional[List[str]]:
    """
    Return the upgrade command argv list for *tool_name* without executing it.

    Parameters
    ----------
    tool_name : str
    package_manager : str, optional
        Force a specific PM.  Auto-detected if omitted.

    Returns
    -------
    list of str or None.
    """
    if tool_name not in UPDATE_SPECS:
        return None

    if package_manager is None:
        pm_name, pm_path = _detect_package_manager()
        if pm_name is None:
            return None
    else:
        pm_name = package_manager
        pm_path = shutil.which(pm_name)

    return _build_upgrade_command(tool_name, pm_name, pm_path)


def check_all_updates() -> Dict[str, Any]:
    """
    Run ``check_for_update`` for every supported tool.

    Returns
    -------
    dict mapping tool_name → check_for_update result dict.
    """
    return {tool: check_for_update(tool) for tool in UPDATE_SPECS}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_platform_key() -> str:
    """Return ``"windows"`` on Windows, ``"linux"`` otherwise."""
    return "windows" if platform.system().lower() == "windows" else "linux"


def _detect_package_manager() -> tuple:
    """Find the first functional package manager on this system."""
    os_key     = _get_platform_key()
    candidates = _PM_ORDER.get(os_key, [])

    for pm_name in candidates:
        path = shutil.which(pm_name)
        if path is None:
            continue
        if _probe_package_manager(pm_name, path):
            log.debug("Updater selected PM: %s (%s)", pm_name, path)
            return pm_name, path

    return None, None


def _probe_package_manager(pm_name: str, pm_path: str) -> bool:
    """Return True if the binary runs successfully with ``--version``."""
    try:
        result = subprocess.run(
            [pm_path, "--version"],
            capture_output=True,
            text=True,
            shell=False,
            timeout=PM_PROBE_TIMEOUT,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return False


def _build_upgrade_command(
    tool_name: str,
    pm_name: str,
    pm_path: Optional[str],
) -> Optional[List[str]]:
    """Build the upgrade argv list; return None if unsupported."""
    template = UPDATE_SPECS.get(tool_name, {}).get("upgrade_commands", {}).get(pm_name)
    if template is None:
        return None
    cmd    = list(template)
    cmd[0] = pm_path if pm_path else cmd[0]
    return cmd


def _parse_latest_version(output: str, parser_key: Optional[str]) -> Optional[str]:
    """
    Extract a version string from package-manager query output.

    Dispatches on *parser_key*:

    ``"winget_version"``
        Matches ``Version:  7.4.0``
    ``"choco_version"``
        Matches ``ngspice|7.4.0|...`` (first pipe-delimited field after name)
    ``"apt_candidate"``
        Matches ``Candidate: 36+1-1``
    ``"dnf_version"``
        Matches ``Version    : 36``

    Returns the version string, or ``None`` if not found.
    """
    if not output or not parser_key:
        return None

    patterns = {
        "winget_version": r"(?i)version\s*:\s*([\d][\w.\-]+)",
        "choco_version":  r"(?m)^\S+\|([\d][\w.\-]+)",
        "apt_candidate":  r"(?i)Candidate\s*:\s*([\d][\w.\-+~:]+)",
        "dnf_version":    r"(?i)Version\s+:\s*([\d][\w.\-]+)",
    }

    pattern = patterns.get(parser_key)
    if pattern is None:
        return None

    match = re.search(pattern, output)
    if match:
        return match.group(1).strip()
    return None


def _is_newer(latest: Optional[str], installed: Optional[str]) -> bool:
    """
    Return True if *latest* is strictly greater than *installed*.

    Uses ``packaging.version.Version`` for PEP-440 compliant comparison.
    Falls back to ``False`` if either version is None or unparseable.
    """
    if latest is None or installed is None:
        return False
    try:
        return Version(latest) > Version(installed)
    except InvalidVersion:
        log.debug(
            "_is_newer: could not parse versions latest=%r installed=%r",
            latest, installed,
        )
        return False


def _run_upgrade(
    tool_name: str,
    display_name: str,
    pm_name: str,
    cmd: List[str],
    timeout: int,
) -> Dict[str, Any]:
    """Execute the upgrade command and return a structured result."""
    return_code: Optional[int] = None
    output: Optional[str]      = None

    try:
        process = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,
            timeout=timeout,
        )
        return_code = process.returncode
        output      = (process.stdout + "\n" + process.stderr).strip()

        if return_code == 0:
            log.info("%s upgraded successfully (exit code 0).", display_name)
        else:
            log.warning(
                "%s upgrade exited with code %d.\nOutput: %s",
                display_name, return_code, output[:500],
            )

    except subprocess.TimeoutExpired:
        log.error("Upgrade of %s timed out after %d seconds.", display_name, timeout)
        return _make_update_result(
            tool_name, display_name,
            status="failed",
            command=cmd,
            package_manager=pm_name,
            output=output,
            error=f"Upgrade timed out after {timeout} seconds.",
        )

    except FileNotFoundError as exc:
        log.error("Package manager binary not found: %s", exc)
        return _make_update_result(
            tool_name, display_name,
            status="error",
            command=cmd,
            package_manager=pm_name,
            error=f"Package manager not found: {exc}",
        )

    except OSError as exc:
        log.error("OS error during upgrade of %s: %s", display_name, exc)
        return _make_update_result(
            tool_name, display_name,
            status="error",
            command=cmd,
            package_manager=pm_name,
            error=f"OS error: {exc}",
        )

    # ── Post-upgrade verification ─────────────────────────────────────────────
    detection = detect_tool(tool_name)
    verified  = detection.get("installed", False)

    if verified:
        update_tool_config(tool_name, {
            "installed":         True,
            "installed_version": detection.get("installed_version"),
            "install_path":      detection.get("install_path"),
        })
        log.info(
            "%s post-upgrade verification: found at %s (version %s).",
            display_name,
            detection.get("install_path"),
            detection.get("installed_version"),
        )
    else:
        log.warning(
            "%s post-upgrade verification FAILED — tool not detectable after upgrade.",
            display_name,
        )

    status = "success" if return_code == 0 else "failed"

    return _make_update_result(
        tool_name, display_name,
        status=status,
        command=cmd,
        package_manager=pm_name,
        return_code=return_code,
        output=output,
        verified=verified,
    )


def _make_check_result(
    tool_name: str,
    display_name: str,
    installed_version: Optional[str] = None,
    latest_version: Optional[str] = None,
    update_available: bool = False,
    package_manager: Optional[str] = None,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a standardised check-for-update result dict."""
    return {
        "tool_name":         tool_name,
        "display_name":      display_name,
        "installed_version": installed_version,
        "latest_version":    latest_version,
        "update_available":  update_available,
        "package_manager":   package_manager,
        "error":             error,
        "timestamp":         datetime.now(timezone.utc).isoformat(),
    }


def _make_update_result(
    tool_name: str,
    display_name: str,
    status: str,
    command: Optional[List[str]] = None,
    package_manager: Optional[str] = None,
    return_code: Optional[int] = None,
    output: Optional[str] = None,
    verified: bool = False,
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a standardised update execution result dict."""
    return {
        "tool_name":       tool_name,
        "display_name":    display_name,
        "status":          status,
        "command":         command,
        "package_manager": package_manager,
        "return_code":     return_code,
        "output":          output,
        "verified":        verified,
        "error":           error,
        "timestamp":       datetime.now(timezone.utc).isoformat(),
    }
