"""
core/installer.py
==================
Manages installation of Ngspice and KiCad on Windows and Linux.

Design principles
-----------------
- **Explicit confirmation required** — no tool is installed without the caller
  passing ``confirmed=True``.  Flask routes will ask the user via the dashboard;
  direct callers must do the same.
- **Dry-run mode** — pass ``dry_run=True`` to preview the exact command that
  *would* be executed, without touching the system.
- **Allowlist** — only tool names present in ``INSTALL_SPECS`` are accepted.
  Arbitrary command injection is impossible.
- **shell=False** everywhere — argument lists are passed directly to the OS.
- **Timeouts** — every subprocess call has a configurable timeout so the app
  can never hang indefinitely.
- **No privilege escalation** — the module never calls ``sudo``, ``runas``, or
  any equivalent.  The user is responsible for running the process with the
  required privileges.
- **Post-install verification** — after a successful run, ``detect_tool`` from
  ``core.detector`` is called to confirm the tool is now detectable.
- **Config sync** — ``update_tool_config`` from ``core.config_manager`` is called
  to persist the new installation state.

Supported package managers
--------------------------
Platform   | Primary  | Fallback
-----------+----------+---------
Windows    | winget   | choco (Chocolatey)
Linux apt  | apt-get  | —
Linux dnf  | dnf      | —
"""

import platform
import shutil
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from core.config_manager import get_tool_config, update_tool_config
from core.detector import detect_tool
from core.logger_setup import get_logger

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Default timeout (seconds) for the installation subprocess.
# Most package managers finish within a few minutes; we allow 10 minutes
# to cover slow networks or large packages.
INSTALL_TIMEOUT_SECONDS = 600  # 10 minutes

# Timeout for the package-manager availability check (shutil.which + probe run)
PM_PROBE_TIMEOUT = 15  # seconds


# ---------------------------------------------------------------------------
# Installation specifications (source of truth)
# ---------------------------------------------------------------------------
#
# INSTALL_SPECS maps each supported tool name to platform-specific commands.
#
# Package IDs used here are the official, verified IDs for each manager:
#   winget  : verified against winget search
#   choco   : verified against chocolatey.org
#   apt-get : standard Debian/Ubuntu package names
#   dnf     : standard Fedora/RHEL package names
#
# Each platform entry is a list of strings — the full argv to pass to
# subprocess.run (the binary path will be substituted at runtime for the
# first element).

INSTALL_SPECS: Dict[str, Dict[str, Any]] = {
    "ngspice": {
        "display_name": "Ngspice",
        "commands": {
            "winget": [
                "winget", "install",
                "--id", "ngspice.ngspice",
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            "choco": [
                "choco", "install", "ngspice", "--yes",
            ],
            "apt-get": [
                "apt-get", "install", "--yes", "ngspice",
            ],
            "dnf": [
                "dnf", "install", "--assumeyes", "ngspice",
            ],
        },
    },
    "kicad": {
        "display_name": "KiCad",
        "commands": {
            "winget": [
                "winget", "install",
                "--id", "KiCad.KiCad",
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
            ],
            "choco": [
                "choco", "install", "kicad", "--yes",
            ],
            "apt-get": [
                "apt-get", "install", "--yes", "kicad",
            ],
            "dnf": [
                "dnf", "install", "--assumeyes", "kicad",
            ],
        },
    },
}

# Package manager detection order per platform.
# The first available manager on the system is used.
_PM_ORDER = {
    "windows": ["winget", "choco"],
    "linux":   ["apt-get", "dnf"],
}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def install_tool(
    tool_name: str,
    *,
    confirmed: bool = False,
    dry_run: bool = False,
    timeout: int = INSTALL_TIMEOUT_SECONDS,
) -> Dict[str, Any]:
    """
    Install *tool_name* using the appropriate package manager.

    **Safety gate:** the installation command is only executed when
    ``confirmed=True`` **and** ``dry_run=False``.  Any other combination
    returns a preview or an error without touching the system.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.  Any other value is rejected immediately.
    confirmed : bool, keyword-only
        Must be ``True`` to execute the installation.  Defaults to ``False``
        so that accidental calls are always safe.
    dry_run : bool, keyword-only
        When ``True``, return the command that *would* be run without executing
        it.  Useful for previewing or testing.  Overrides ``confirmed``.
    timeout : int, keyword-only
        Maximum seconds to wait for the package manager to finish.

    Returns
    -------
    dict with keys:
        ``tool_name``       (str)
        ``display_name``    (str)
        ``status``          (str)  : one of
                                     ``"dry_run"``       — preview only
                                     ``"not_confirmed"`` — gate not passed
                                     ``"success"``       — installed OK
                                     ``"already_installed"`` — skipped
                                     ``"no_package_manager"`` — PM not found
                                     ``"failed"``        — PM returned error
                                     ``"error"``         — unexpected exception
        ``command``         (list | None) : the argv list that was (or would be) run
        ``package_manager`` (str | None)  : PM name used
        ``return_code``     (int | None)  : process exit code (if executed)
        ``output``          (str | None)  : combined stdout + stderr
        ``verified``        (bool)        : did detect_tool confirm success?
        ``error``           (str | None)  : human-readable error description
        ``timestamp``       (str)         : ISO-8601 UTC

    Example
    -------
    >>> result = install_tool("ngspice", dry_run=True)
    >>> print(result["status"])
    dry_run
    >>> print(result["command"])
    ['winget', 'install', '--id', 'ngspice.ngspice', ...]
    """
    # ── Allowlist check ──────────────────────────────────────────────────────
    if tool_name not in INSTALL_SPECS:
        log.warning("install_tool: unknown tool '%s'.", tool_name)
        return _make_result(
            tool_name, tool_name,
            status="error",
            error=(
                f"Unknown tool: '{tool_name}'. "
                f"Supported tools: {list(INSTALL_SPECS.keys())}"
            ),
        )

    spec         = INSTALL_SPECS[tool_name]
    display_name = spec["display_name"]

    # ── Already installed? ───────────────────────────────────────────────────
    if not dry_run:
        detection = detect_tool(tool_name)
        if detection.get("installed"):
            log.info(
                "%s is already installed (version %s at %s). Skipping.",
                display_name,
                detection.get("installed_version"),
                detection.get("install_path"),
            )
            return _make_result(
                tool_name, display_name,
                status="already_installed",
                verified=True,
            )

    # ── Select package manager ───────────────────────────────────────────────
    pm_name, pm_path = _detect_package_manager()

    if pm_name is None:
        log.error(
            "No supported package manager found on this system. "
            "Cannot install %s.", display_name
        )
        return _make_result(
            tool_name, display_name,
            status="no_package_manager",
            error=(
                "No supported package manager found. "
                "On Windows install winget or Chocolatey; "
                "on Linux install apt or dnf."
            ),
        )

    # ── Build the command ────────────────────────────────────────────────────
    cmd = _build_command(tool_name, pm_name, pm_path)
    if cmd is None:
        return _make_result(
            tool_name, display_name,
            status="error",
            package_manager=pm_name,
            error=(
                f"No install command defined for tool '{tool_name}' "
                f"with package manager '{pm_name}'."
            ),
        )

    # ── Dry-run: preview only ─────────────────────────────────────────────────
    if dry_run:
        log.info(
            "[DRY RUN] Would install %s using %s: %s",
            display_name, pm_name, " ".join(cmd),
        )
        return _make_result(
            tool_name, display_name,
            status="dry_run",
            command=cmd,
            package_manager=pm_name,
        )

    # ── Confirmation gate ────────────────────────────────────────────────────
    if not confirmed:
        log.warning(
            "install_tool('%s') called without confirmed=True — aborting.",
            tool_name,
        )
        return _make_result(
            tool_name, display_name,
            status="not_confirmed",
            command=cmd,
            package_manager=pm_name,
            error=(
                "Installation requires explicit confirmation. "
                "Call install_tool(..., confirmed=True) to proceed."
            ),
        )

    # ── Execute installation ─────────────────────────────────────────────────
    log.info(
        "Installing %s via %s: %s",
        display_name, pm_name, " ".join(cmd),
    )
    return _run_installation(tool_name, display_name, pm_name, cmd, timeout)


def get_install_command(
    tool_name: str,
    package_manager: Optional[str] = None,
) -> Optional[List[str]]:
    """
    Return the install command argv list for *tool_name* without executing it.

    Useful for displaying to the user before asking for confirmation.

    Parameters
    ----------
    tool_name : str
        ``"ngspice"`` or ``"kicad"``.
    package_manager : str, optional
        Force a specific package manager name (``"winget"``, ``"choco"``,
        ``"apt-get"``, ``"dnf"``).  If omitted, the system's available PM
        is detected automatically.

    Returns
    -------
    list of str or None
        The full argv list, or ``None`` if the tool or PM is not supported.

    Example
    -------
    >>> cmd = get_install_command("ngspice")
    >>> print(" ".join(cmd))
    winget install --id ngspice.ngspice --exact ...
    """
    if tool_name not in INSTALL_SPECS:
        return None

    if package_manager is None:
        pm_name, pm_path = _detect_package_manager()
        if pm_name is None:
            return None
    else:
        pm_name = package_manager
        pm_path = shutil.which(pm_name)

    return _build_command(tool_name, pm_name, pm_path)


def list_supported_tools() -> List[str]:
    """
    Return the list of tool names that this installer can handle.

    Returns
    -------
    list of str — currently ``["ngspice", "kicad"]``.
    """
    return list(INSTALL_SPECS.keys())


def get_available_package_manager() -> Optional[str]:
    """
    Return the name of the first supported package manager found on this system.

    Returns
    -------
    str or None  — e.g. ``"winget"`` or ``"apt-get"``, or ``None`` if none found.
    """
    name, _ = _detect_package_manager()
    return name


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _get_platform_key() -> str:
    """Return ``"windows"`` on Windows, ``"linux"`` on all other platforms."""
    return "windows" if platform.system().lower() == "windows" else "linux"


def _detect_package_manager() -> tuple:
    """
    Find the first supported package manager on this system.

    Searches the platform's preferred order (see ``_PM_ORDER``).  For each
    candidate, ``shutil.which`` is used to locate the binary; if found, a
    quick ``--version`` probe verifies it is functional.

    Returns
    -------
    (str, str) or (None, None)
        ``(pm_name, pm_binary_path)`` or ``(None, None)`` if none found.
    """
    os_key    = _get_platform_key()
    candidates = _PM_ORDER.get(os_key, [])

    for pm_name in candidates:
        path = shutil.which(pm_name)
        if path is None:
            log.debug("Package manager '%s' not found on PATH.", pm_name)
            continue

        # Quick probe: run with --version to confirm it is executable.
        if _probe_package_manager(pm_name, path):
            log.info("Selected package manager: %s (%s)", pm_name, path)
            return pm_name, path

        log.debug("Package manager '%s' found but probe failed.", pm_name)

    return None, None


def _probe_package_manager(pm_name: str, pm_path: str) -> bool:
    """
    Confirm a package manager binary is functional by running it with
    ``--version``.

    Parameters
    ----------
    pm_name : str
        Human-readable name for logging.
    pm_path : str
        Full path to the binary.

    Returns
    -------
    bool
        ``True`` if the process exits with return code 0.
    """
    try:
        result = subprocess.run(
            [pm_path, "--version"],
            capture_output=True,
            text=True,
            shell=False,
            timeout=PM_PROBE_TIMEOUT,
        )
        return result.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
        log.debug("PM probe failed for '%s': %s", pm_name, exc)
        return False


def _build_command(
    tool_name: str,
    pm_name: str,
    pm_path: Optional[str],
) -> Optional[List[str]]:
    """
    Build the install command argv list for *tool_name* using *pm_name*.

    The first element of the template command (the binary name) is replaced
    with the full resolved path so the subprocess call does not depend on PATH.

    Parameters
    ----------
    tool_name : str
    pm_name : str
    pm_path : str or None
        Full path to the PM binary.  If ``None``, the template name is kept.

    Returns
    -------
    list of str or None
    """
    spec     = INSTALL_SPECS.get(tool_name, {})
    template = spec.get("commands", {}).get(pm_name)
    if template is None:
        return None

    # Replace the first element (binary name) with the resolved path.
    cmd    = list(template)                  # copy — never mutate the spec
    cmd[0] = pm_path if pm_path else cmd[0]
    return cmd


def _run_installation(
    tool_name: str,
    display_name: str,
    pm_name: str,
    cmd: List[str],
    timeout: int,
) -> Dict[str, Any]:
    """
    Execute the installation command and return a structured result.

    After the subprocess finishes (regardless of exit code), ``detect_tool``
    is called to verify whether the tool is now detectable, and
    ``update_tool_config`` is called to persist the new state.

    Parameters
    ----------
    tool_name : str
    display_name : str
    pm_name : str
    cmd : list of str
    timeout : int

    Returns
    -------
    dict  — same structure as :func:`install_tool`
    """
    return_code: Optional[int] = None
    output: Optional[str]      = None

    try:
        process = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            shell=False,          # never shell=True
            timeout=timeout,
        )
        return_code = process.returncode
        output      = (process.stdout + "\n" + process.stderr).strip()

        if return_code == 0:
            log.info("%s installed successfully (exit code 0).", display_name)
        else:
            log.warning(
                "%s installation exited with code %d.\nOutput: %s",
                display_name, return_code, output[:500],
            )

    except subprocess.TimeoutExpired:
        log.error(
            "Installation of %s timed out after %d seconds.",
            display_name, timeout,
        )
        return _make_result(
            tool_name, display_name,
            status="failed",
            command=cmd,
            package_manager=pm_name,
            return_code=None,
            output=output,
            error=f"Installation timed out after {timeout} seconds.",
        )

    except FileNotFoundError as exc:
        log.error("Package manager binary not found: %s", exc)
        return _make_result(
            tool_name, display_name,
            status="error",
            command=cmd,
            package_manager=pm_name,
            error=f"Package manager not found: {exc}",
        )

    except OSError as exc:
        log.error("OS error during installation of %s: %s", display_name, exc)
        return _make_result(
            tool_name, display_name,
            status="error",
            command=cmd,
            package_manager=pm_name,
            error=f"OS error: {exc}",
        )

    # ── Post-install verification ────────────────────────────────────────────
    detection = detect_tool(tool_name)
    verified  = detection.get("installed", False)

    if verified:
        # Persist the new state to config.json.
        update_tool_config(tool_name, {
            "installed":         True,
            "installed_version": detection.get("installed_version"),
            "install_path":      detection.get("install_path"),
        })
        log.info(
            "%s post-install verification: found at %s (version %s).",
            display_name,
            detection.get("install_path"),
            detection.get("installed_version"),
        )
    else:
        log.warning(
            "%s post-install verification FAILED — tool not detectable after install.",
            display_name,
        )

    # Determine final status from exit code and verification.
    if return_code == 0 and verified:
        status = "success"
    elif return_code == 0 and not verified:
        # PM reported success but tool still not found (e.g. PATH not updated).
        status = "success"   # be optimistic; user may need to restart shell
    else:
        status = "failed"

    return _make_result(
        tool_name, display_name,
        status=status,
        command=cmd,
        package_manager=pm_name,
        return_code=return_code,
        output=output,
        verified=verified,
    )


def _make_result(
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
    """
    Build and return a standardised result dictionary.

    All callers within this module must use this helper so the returned
    structure is always consistent regardless of which code path was taken.
    """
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
