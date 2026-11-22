"""
tests/test_config_manager.py
=============================
Unit tests for core/config_manager.py.

Tests verify:
- load_config creates a default config when config.json is missing.
- load_config reads an existing valid JSON file.
- load_config handles malformed JSON gracefully (backs up, uses default).
- save_config writes data to disk correctly.
- save_config returns False on write errors.
- get_tool_config returns the correct tool section.
- get_tool_config returns None for unknown tools.
- update_tool_config merges updates into the config and persists them.
- update_tool_config returns False for unknown tool names.
- get_all_tools returns the full tools dict.
"""

import json
import os
import tempfile
import pytest
from unittest.mock import patch, MagicMock

import core.config_manager as cm


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """
    Point config_manager at a fresh temp file for every test.
    This prevents tests from reading or writing the real config.json.
    """
    temp_config = tmp_path / "config.json"
    monkeypatch.setattr(cm, "CONFIG_FILE", str(temp_config))
    yield temp_config


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _write_config(path, data):
    """Write a dict to path as JSON (helper for tests)."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


# ---------------------------------------------------------------------------
# Tests: load_config
# ---------------------------------------------------------------------------

class TestLoadConfig:

    def test_creates_default_when_file_missing(self, isolated_config):
        """When config.json does not exist, a default config must be created."""
        assert not isolated_config.exists()
        cfg = cm.load_config()
        assert isinstance(cfg, dict)
        assert "tools" in cfg
        assert "ngspice" in cfg["tools"]
        assert "kicad" in cfg["tools"]
        # The file must now exist on disk.
        assert isolated_config.exists()

    def test_reads_existing_valid_json(self, isolated_config):
        """load_config must return the contents of a valid existing config."""
        data = {"app": {"version": "2.0.0"}, "tools": {"ngspice": {"installed": True}}}
        _write_config(isolated_config, data)

        cfg = cm.load_config()
        assert cfg["app"]["version"] == "2.0.0"
        assert cfg["tools"]["ngspice"]["installed"] is True

    def test_handles_malformed_json(self, isolated_config):
        """load_config must recover gracefully from invalid JSON."""
        # Write deliberately broken JSON.
        isolated_config.write_text("{ this is not valid JSON !!!", encoding="utf-8")

        cfg = cm.load_config()

        # Must return a valid default config, not raise.
        assert isinstance(cfg, dict)
        assert "tools" in cfg

        # A backup file must have been created.
        backup = str(isolated_config) + ".bak"
        assert os.path.exists(backup)

    def test_handles_oserror(self, isolated_config, monkeypatch):
        """load_config must return default config if the file cannot be opened."""
        # Create a valid file first so os.path.exists returns True.
        _write_config(isolated_config, {"tools": {}})

        # Patch open to raise OSError.
        def bad_open(*args, **kwargs):
            raise OSError("Permission denied")

        monkeypatch.setattr("builtins.open", bad_open)

        cfg = cm.load_config()
        assert isinstance(cfg, dict)
        # The default config must have the expected tools.
        assert "tools" in cfg


# ---------------------------------------------------------------------------
# Tests: save_config
# ---------------------------------------------------------------------------

class TestSaveConfig:

    def test_saves_dict_to_disk(self, isolated_config):
        """save_config must write the dict to config.json as valid JSON."""
        data = {"key": "value", "number": 42}
        result = cm.save_config(data)

        assert result is True
        assert isolated_config.exists()

        with open(isolated_config, "r", encoding="utf-8") as fh:
            loaded = json.load(fh)

        assert loaded["key"] == "value"
        assert loaded["number"] == 42

    def test_returns_false_on_write_error(self, isolated_config, monkeypatch):
        """save_config must return False and not raise on OSError."""
        # Patch tempfile.mkstemp to raise an OSError.
        def bad_mkstemp(*args, **kwargs):
            raise OSError("Disk full")

        monkeypatch.setattr("tempfile.mkstemp", bad_mkstemp)

        result = cm.save_config({"key": "value"})
        assert result is False

    def test_produces_valid_json(self, isolated_config):
        """The saved file must always be parseable as JSON."""
        data = {
            "tools": {
                "ngspice": {"installed": True, "version": "36.1"},
                "kicad": {"installed": False, "version": None},
            }
        }
        cm.save_config(data)

        with open(isolated_config, "r", encoding="utf-8") as fh:
            parsed = json.load(fh)

        assert parsed["tools"]["ngspice"]["version"] == "36.1"
        assert parsed["tools"]["kicad"]["version"] is None


# ---------------------------------------------------------------------------
# Tests: get_tool_config
# ---------------------------------------------------------------------------

class TestGetToolConfig:

    def test_returns_known_tool_config(self, isolated_config):
        """get_tool_config must return the dict for a known tool."""
        cfg = cm.get_tool_config("ngspice")
        assert cfg is not None
        assert cfg["display_name"] == "Ngspice"

    def test_returns_none_for_unknown_tool(self, isolated_config):
        """get_tool_config must return None for a tool key that does not exist."""
        cfg = cm.get_tool_config("not_a_real_tool")
        assert cfg is None

    def test_kicad_config_contains_expected_keys(self, isolated_config):
        """The KiCad config must contain the required fields."""
        cfg = cm.get_tool_config("kicad")
        assert cfg is not None
        for key in ("display_name", "installed", "installed_version", "install_path"):
            assert key in cfg, f"Missing key: {key}"


# ---------------------------------------------------------------------------
# Tests: update_tool_config
# ---------------------------------------------------------------------------

class TestUpdateToolConfig:

    def test_updates_existing_tool(self, isolated_config):
        """update_tool_config must persist the new values to config.json."""
        result = cm.update_tool_config(
            "ngspice",
            {"installed": True, "installed_version": "36.1", "install_path": "/usr/bin/ngspice"}
        )
        assert result is True

        # Reload from disk and verify.
        cfg = cm.load_config()
        ngspice = cfg["tools"]["ngspice"]
        assert ngspice["installed"] is True
        assert ngspice["installed_version"] == "36.1"
        assert ngspice["install_path"] == "/usr/bin/ngspice"

    def test_last_checked_is_set(self, isolated_config):
        """update_tool_config must set last_checked to an ISO-8601 timestamp."""
        cm.update_tool_config("kicad", {"installed": False})
        cfg = cm.load_config()
        last_checked = cfg["tools"]["kicad"]["last_checked"]
        assert last_checked is not None
        # Basic check: ISO-8601 strings contain 'T' separating date and time.
        assert "T" in last_checked

    def test_returns_false_for_unknown_tool(self, isolated_config):
        """update_tool_config must return False for an unknown tool name."""
        result = cm.update_tool_config("ghost_tool", {"installed": True})
        assert result is False

    def test_does_not_overwrite_unrelated_keys(self, isolated_config):
        """update_tool_config must only change the specified keys."""
        # First set a value we want to keep.
        cm.update_tool_config("ngspice", {"install_path": "/usr/bin/ngspice"})

        # Then update a different key.
        cm.update_tool_config("ngspice", {"installed_version": "37.0"})

        cfg = cm.load_config()
        ngspice = cfg["tools"]["ngspice"]
        # The original value must still be there.
        assert ngspice["install_path"] == "/usr/bin/ngspice"
        # And the new value must be present.
        assert ngspice["installed_version"] == "37.0"


# ---------------------------------------------------------------------------
# Tests: get_all_tools
# ---------------------------------------------------------------------------

class TestGetAllTools:

    def test_returns_dict_with_all_tools(self, isolated_config):
        """get_all_tools must return a dict containing ngspice and kicad."""
        tools = cm.get_all_tools()
        assert isinstance(tools, dict)
        assert "ngspice" in tools
        assert "kicad" in tools

    def test_accepts_preloaded_config(self, isolated_config):
        """get_all_tools accepts a pre-loaded config dict (avoids disk read)."""
        preloaded = {"tools": {"ngspice": {"installed": True}, "kicad": {"installed": False}}}
        tools = cm.get_all_tools(config=preloaded)
        assert tools["ngspice"]["installed"] is True
        assert tools["kicad"]["installed"] is False

    def test_returns_empty_dict_on_malformed_config(self):
        """get_all_tools returns {} when config has no 'tools' key."""
        tools = cm.get_all_tools(config={"app": {}})
        assert tools == {}
