"""
tests/test_logger_setup.py
===========================
Unit tests for core/logger_setup.py.

Tests verify:
- get_logger returns a Logger instance.
- Calling get_logger twice with the same name returns the same object
  without adding duplicate handlers.
- The logger writes to a file and to the console.
- The logs/ directory is created automatically.
- The log format contains the expected fields.
"""

import logging
import os
import sys
import tempfile
import pytest

# ---------------------------------------------------------------------------
# We patch the module-level constants before importing get_logger so that
# tests write to a temporary directory, not to the real logs/ folder.
# ---------------------------------------------------------------------------
import core.logger_setup as logger_module


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_log_dir(tmp_path, monkeypatch):
    """
    Redirect all log output to a temporary directory for each test.

    ``autouse=True`` means this fixture is applied to every test in this
    file automatically — no need to list it as a parameter.
    """
    tmp_logs = tmp_path / "logs"
    tmp_log_file = tmp_logs / "esim_tool_manager.log"

    monkeypatch.setattr(logger_module, "LOGS_DIR", str(tmp_logs))
    monkeypatch.setattr(logger_module, "LOG_FILE", str(tmp_log_file))

    # Remove any previously added handlers on loggers created in other tests
    # to prevent state from leaking between test functions.
    yield

    # Clean up: properly close then remove every handler on every logger
    # created during the test.  Calling handler.close() before clearing
    # ensures the RotatingFileHandler flushes its buffer and closes the
    # underlying file, preventing ResourceWarning on Python 3.13+.
    for name, lgr in list(logging.Logger.manager.loggerDict.items()):
        if isinstance(lgr, logging.Logger):
            for handler in list(lgr.handlers):
                handler.close()
            lgr.handlers.clear()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestGetLogger:
    """Tests for the get_logger() function."""

    def test_returns_logger_instance(self):
        """get_logger() must return a logging.Logger object."""
        log = logger_module.get_logger("test.returns_logger")
        assert isinstance(log, logging.Logger)

    def test_logger_name_matches(self):
        """The returned logger must have the name passed to get_logger()."""
        log = logger_module.get_logger("test.name_check")
        assert log.name == "test.name_check"

    def test_no_duplicate_handlers(self):
        """
        Calling get_logger() twice with the same name must not add a second
        pair of handlers.
        """
        log1 = logger_module.get_logger("test.no_duplicates")
        handler_count_first = len(log1.handlers)

        log2 = logger_module.get_logger("test.no_duplicates")
        handler_count_second = len(log2.handlers)

        # Both calls must return the exact same object.
        assert log1 is log2
        # Handler count must not have grown on the second call.
        assert handler_count_first == handler_count_second

    def test_has_exactly_two_handlers(self):
        """
        A freshly created logger must have exactly 2 handlers:
        one RotatingFileHandler and one StreamHandler.
        """
        from logging.handlers import RotatingFileHandler

        log = logger_module.get_logger("test.two_handlers")
        assert len(log.handlers) == 2

        handler_types = {type(h) for h in log.handlers}
        assert RotatingFileHandler in handler_types
        assert logging.StreamHandler in handler_types

    def test_propagation_disabled(self):
        """
        Logger propagation must be disabled so records don't reach the
        root logger and cause duplicate console output.
        """
        log = logger_module.get_logger("test.propagation")
        assert log.propagate is False

    def test_default_level_is_info(self):
        """The default logging level must be INFO."""
        log = logger_module.get_logger("test.default_level")
        assert log.level == logging.INFO

    def test_custom_level_debug(self):
        """Passing level=logging.DEBUG must set the logger level to DEBUG."""
        log = logger_module.get_logger("test.debug_level", level=logging.DEBUG)
        assert log.level == logging.DEBUG

    def test_logs_dir_created_automatically(self, tmp_path):
        """
        The logs/ directory must be created by get_logger() even when it
        does not exist yet.
        """
        new_logs_dir = tmp_path / "brand_new_logs"
        # Confirm the directory does not exist before calling get_logger.
        assert not new_logs_dir.exists()

        logger_module.LOGS_DIR = str(new_logs_dir)
        logger_module.LOG_FILE = str(new_logs_dir / "esim_tool_manager.log")

        logger_module.get_logger("test.creates_dir")

        assert new_logs_dir.is_dir()

    def test_writes_to_log_file(self, tmp_path):
        """
        A message logged at INFO level must appear in the log file.
        """
        logs_dir = tmp_path / "file_write_logs"
        log_file  = logs_dir / "esim_tool_manager.log"

        logger_module.LOGS_DIR = str(logs_dir)
        logger_module.LOG_FILE = str(log_file)

        log = logger_module.get_logger("test.writes_to_file")
        log.info("Hello from test_writes_to_log_file")

        # Flush all handlers to ensure the message is on disk.
        for handler in log.handlers:
            handler.flush()

        assert log_file.exists()
        content = log_file.read_text(encoding="utf-8")
        assert "Hello from test_writes_to_log_file" in content

    def test_log_format_contains_expected_fields(self, tmp_path):
        """
        A written log line must contain timestamp, level, module name,
        and the message.
        """
        logs_dir = tmp_path / "format_test_logs"
        log_file  = logs_dir / "esim_tool_manager.log"

        logger_module.LOGS_DIR = str(logs_dir)
        logger_module.LOG_FILE = str(log_file)

        log = logger_module.get_logger("test.format_check")
        log.warning("FORMAT_TEST_MARKER")

        for handler in log.handlers:
            handler.flush()

        content = log_file.read_text(encoding="utf-8")
        assert "WARNING" in content
        assert "test.format_check" in content
        assert "FORMAT_TEST_MARKER" in content


class TestEnsureLogsDir:
    """Tests for the _ensure_logs_dir() helper."""

    def test_creates_missing_directory(self, tmp_path):
        """_ensure_logs_dir() must create the directory if absent."""
        target = tmp_path / "auto_created"
        logger_module.LOGS_DIR = str(target)
        assert not target.exists()
        logger_module._ensure_logs_dir()
        assert target.is_dir()

    def test_idempotent_when_directory_exists(self, tmp_path):
        """_ensure_logs_dir() must not raise if the directory already exists."""
        target = tmp_path / "already_there"
        target.mkdir()
        logger_module.LOGS_DIR = str(target)
        logger_module._ensure_logs_dir()   # must not raise
        assert target.is_dir()
