"""
core/config_manager.py
=======================
Reads and writes the project's ``config.json`` file.

Responsibilities
----------------
- Load ``config.json`` from disk into a Python dictionary.
- Save an updated dictionary back to disk safely (write to a temp file
  first, then rename, so a crash never corrupts the existing config).
- Build and return a sensible default config when the file is absent or
  the JSON is malformed.
- Provide helpers to read or update a single tool's section.

This module is completely independent of Flask — it can be imported and
used in scripts, tests, and the web application alike.
"""

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from core.logger_setup import get_logger

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_THIS_DIR     = os.path.dirname(os.path.abspath(__file__))   # …/core/
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)                   # project root
CONFIG_FILE   = os.path.join(_PROJECT_ROOT, "config.json")

log = get_logger(__name__)

# ---------------------------------------------------------------------------
# Default configuration
# ---------------------------------------------------------------------------

def _build_default_config() -> Dict[str, Any]:
    """
    Return a fresh default configuration dictionary.

    This is used when ``config.json`` does not exist yet or cannot be parsed.
    The structure mirrors the layout described in the approved architecture.

    Returns
    -------
    dict
        A complete default config with metadata for Ngspice and KiCad.
    """
    return {
        "_comment": "Auto-managed by config_manager.py. Edit manually only if necessary.",
        "app": {
            "version": "1.0.0",
            "log_level": "INFO",
            "log_max_bytes": 1_048_576,   # 1 MB
            "log_backup_count": 3,
        },
        "tools": {
            "ngspice": {
                "display_name": "Ngspice",
                "description": "Open-source mixed-level/mixed-signal circuit simulator.",
                "homepage": "https://ngspice.sourceforge.io/",
                "install_commands": {
                    "windows":   ["winget", "install", "--id", "ngspice.ngspice", "-e", "--silent"],
                    "linux_apt": ["sudo", "apt-get", "install", "-y", "ngspice"],
                    "linux_dnf": ["sudo", "dnf", "install", "-y", "ngspice"],
                },
                "update_commands": {
                    "windows":   ["winget", "upgrade", "--id", "ngspice.ngspice", "-e", "--silent"],
                    "linux_apt": ["sudo", "apt-get", "upgrade", "-y", "ngspice"],
                    "linux_dnf": ["sudo", "dnf", "upgrade", "-y", "ngspice"],
                },
                "version_flag": "--version",
                "binary_names": {"windows": "ngspice.exe", "linux": "ngspice"},
                "dependencies": ["python3"],
                "installed": False,
                "installed_version": None,
                "install_path": None,
                "last_checked": None,
            },
            "kicad": {
                "display_name": "KiCad",
                "description": "Open-source EDA suite for schematic capture and PCB layout.",
                "homepage": "https://www.kicad.org/",
                "install_commands": {
                    "windows":   ["winget", "install", "--id", "KiCad.KiCad", "-e", "--silent"],
                    "linux_apt": ["sudo", "apt-get", "install", "-y", "kicad"],
                    "linux_dnf": ["sudo", "dnf", "install", "-y", "kicad"],
                },
                "update_commands": {
                    "windows":   ["winget", "upgrade", "--id", "KiCad.KiCad", "-e", "--silent"],
                    "linux_apt": ["sudo", "apt-get", "upgrade", "-y", "kicad"],
                    "linux_dnf": ["sudo", "dnf", "upgrade", "-y", "kicad"],
                },
                "version_flag": "--version",
                "binary_names": {"windows": "kicad.exe", "linux": "kicad"},
                "dependencies": ["python3", "ngspice"],
                "installed": False,
                "installed_version": None,
                "install_path": None,
                "last_checked": None,
            },
        },
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_config() -> Dict[str, Any]:
    """
    Load ``config.json`` from disk and return it as a Python dictionary.

    If the file does not exist, a default config is created and saved first.
    If the file contains invalid JSON, a warning is logged, the broken file
    is backed up, and the default config is used.

    Returns
    -------
    dict
        The full application configuration.

    Example
    -------
    >>> from core.config_manager import load_config
    >>> cfg = load_config()
    >>> print(cfg["tools"]["ngspice"]["installed"])
    False
    """
    if not os.path.exists(CONFIG_FILE):
        log.info("config.json not found — creating default configuration.")
        default = _build_default_config()
        save_config(default)
        return default

    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        log.debug("config.json loaded successfully.")
        return data

    except json.JSONDecodeError as exc:
        # Back up the corrupted file so the user can inspect it.
        backup_path = CONFIG_FILE + ".bak"
        shutil.copy2(CONFIG_FILE, backup_path)
        log.warning(
            "config.json contains invalid JSON (%s). "
            "Backed up to %s and using default config.",
            exc,
            backup_path,
        )
        default = _build_default_config()
        save_config(default)
        return default

    except OSError as exc:
        log.error("Cannot read config.json: %s. Using default config.", exc)
        return _build_default_config()


def save_config(data: Dict[str, Any]) -> bool:
    """
    Write *data* to ``config.json`` using an atomic safe-write pattern.

    The function writes to a temporary file in the same directory first,
    then renames it over the real config file.  This ensures that a crash
    or power failure during the write cannot leave a half-written (corrupt)
    config file behind.

    Parameters
    ----------
    data : dict
        The full configuration dictionary to persist.

    Returns
    -------
    bool
        ``True`` if the file was saved successfully, ``False`` otherwise.

    Example
    -------
    >>> cfg = load_config()
    >>> cfg["tools"]["ngspice"]["installed"] = True
    >>> save_config(cfg)
    True
    """
    config_dir = os.path.dirname(CONFIG_FILE)
    os.makedirs(config_dir, exist_ok=True)

    try:
        # Write to a sibling temp file first.
        fd, tmp_path = tempfile.mkstemp(dir=config_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
                fh.write("\n")  # trailing newline — good practice
        except Exception:
            # Make sure the file descriptor is closed before we try to remove.
            try:
                os.close(fd)
            except OSError:
                pass
            os.remove(tmp_path)
            raise

        # Atomic rename: replaces config.json in one OS operation.
        shutil.move(tmp_path, CONFIG_FILE)
        log.debug("config.json saved successfully.")
        return True

    except OSError as exc:
        log.error("Failed to save config.json: %s", exc)
        return False


def get_tool_config(tool_name: str) -> Optional[Dict[str, Any]]:
    """
    Return the configuration dictionary for a single tool.

    Parameters
    ----------
    tool_name : str
        The tool key as it appears in ``config.json["tools"]``.
        Example: ``"ngspice"`` or ``"kicad"``.

    Returns
    -------
    dict or None
        The tool's config dict, or ``None`` if the tool key does not exist.

    Example
    -------
    >>> cfg = get_tool_config("ngspice")
    >>> print(cfg["display_name"])
    Ngspice
    """
    cfg = load_config()
    tool_cfg = cfg.get("tools", {}).get(tool_name)
    if tool_cfg is None:
        log.warning("get_tool_config: unknown tool '%s'.", tool_name)
    return tool_cfg


def update_tool_config(tool_name: str, updates: Dict[str, Any]) -> bool:
    """
    Merge *updates* into the config entry for *tool_name* and save.

    Only the keys present in *updates* are changed; other keys in the
    tool's section are left untouched.  The ``last_checked`` timestamp is
    set automatically to the current UTC time.

    Parameters
    ----------
    tool_name : str
        The tool key, e.g. ``"ngspice"`` or ``"kicad"``.
    updates : dict
        A partial dictionary of fields to update.
        Example: ``{"installed": True, "installed_version": "36.1", "install_path": "/usr/bin/ngspice"}``

    Returns
    -------
    bool
        ``True`` on success, ``False`` if the tool key was not found or
        the save failed.

    Example
    -------
    >>> update_tool_config("ngspice", {"installed": True, "installed_version": "36.1"})
    True
    """
    cfg = load_config()
    tools = cfg.get("tools", {})

    if tool_name not in tools:
        log.warning("update_tool_config: unknown tool '%s' — no update applied.", tool_name)
        return False

    tools[tool_name].update(updates)
    # Always stamp the last-checked time in ISO-8601 UTC format.
    tools[tool_name]["last_checked"] = datetime.now(timezone.utc).isoformat()

    return save_config(cfg)


def get_all_tools(config: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Return the ``tools`` section of the configuration.

    Parameters
    ----------
    config : dict, optional
        An already-loaded config dict.  If omitted, the config is loaded
        from disk.  Pass an existing dict to avoid a redundant disk read.

    Returns
    -------
    dict
        The ``tools`` mapping (may be empty if the config is malformed).

    Example
    -------
    >>> for name, info in get_all_tools().items():
    ...     print(name, info["installed"])
    ngspice False
    kicad False
    """
    if config is None:
        config = load_config()
    return config.get("tools", {})
