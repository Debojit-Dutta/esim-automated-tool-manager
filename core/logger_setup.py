"""
core/logger_setup.py
=====================
Centralised logging configuration for the eSim Automated Tool Manager.

How it works
------------
- All modules call ``get_logger(__name__)`` to get their own logger.
- The first call sets up two handlers:
    1. RotatingFileHandler  → writes to  logs/esim_tool_manager.log
    2. StreamHandler        → prints to the console (stdout)
- Subsequent calls for the **same** logger name return the existing logger
  unchanged, so no duplicate log lines are produced.

Log format example
------------------
    2026-11-21 08:00:01,234 | INFO     | core.detector    | Tool ngspice detected at /usr/bin/ngspice
"""

import logging
import os
from logging.handlers import RotatingFileHandler

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Directory where log files are stored (relative to this file's package root).
# Using an absolute path so the logger works regardless of the working directory.
_THIS_DIR   = os.path.dirname(os.path.abspath(__file__))   # …/core/
_PROJECT_ROOT = os.path.dirname(_THIS_DIR)                  # …/esim-tool-manager/
LOGS_DIR    = os.path.join(_PROJECT_ROOT, "logs")
LOG_FILE    = os.path.join(LOGS_DIR, "esim_tool_manager.log")

# A single log line is at most 1 MB; keep 3 backup files → max 4 MB on disk.
LOG_MAX_BYTES    = 1 * 1024 * 1024   # 1 MB
LOG_BACKUP_COUNT = 3

# Log format: timestamp | level (padded) | module name | message
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_logger(name: str, level: int = logging.INFO) -> logging.Logger:
    """
    Return a configured ``logging.Logger`` for the given *name*.

    Parameters
    ----------
    name : str
        Typically pass ``__name__`` so the logger is named after the module.
        Example: ``get_logger(__name__)`` inside ``core/detector.py`` creates
        a logger called ``core.detector``.

    level : int, optional
        Minimum log level (default ``logging.INFO``).
        Pass ``logging.DEBUG`` to see detailed diagnostic output.

    Returns
    -------
    logging.Logger
        A fully configured logger.  If this logger already has handlers
        (i.e. ``get_logger`` was called before with the same name), the
        existing logger is returned as-is to prevent duplicate log lines.

    Example
    -------
    >>> from core.logger_setup import get_logger
    >>> log = get_logger(__name__)
    >>> log.info("Application started")
    >>> log.error("Something went wrong: %s", str(exc))
    """

    logger = logging.getLogger(name)

    # Guard: if this logger already has handlers, return it immediately.
    # This prevents duplicate entries when the same module is imported
    # multiple times (e.g. during testing).
    if logger.handlers:
        return logger

    logger.setLevel(level)

    formatter = logging.Formatter(fmt=LOG_FORMAT, datefmt=DATE_FORMAT)

    # ── Handler 1: Rotating file ───────────────────────────────────────────
    _ensure_logs_dir()
    file_handler = RotatingFileHandler(
        filename=LOG_FILE,
        maxBytes=LOG_MAX_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # ── Handler 2: Console (stdout) ────────────────────────────────────────
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # Prevent log records from bubbling up to the root logger, which would
    # cause them to be printed a second time if the root logger is configured.
    logger.propagate = False

    return logger


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _ensure_logs_dir() -> None:
    """
    Create the ``logs/`` directory if it does not already exist.

    This is called automatically by ``get_logger`` before the file handler
    is attached, so callers never need to create the directory manually.
    """
    os.makedirs(LOGS_DIR, exist_ok=True)
