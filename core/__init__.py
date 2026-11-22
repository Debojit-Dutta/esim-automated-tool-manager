"""
core/__init__.py
-----------------
Marks the `core` directory as a Python package.

The core package contains all business logic modules that are
completely independent of Flask:

  - detector.py          → tool detection & version reading
  - installer.py         → tool installation via package managers
  - updater.py           → update checking and applying
  - dependency_checker.py → dependency validation
  - config_manager.py    → config.json read/write
  - logger_setup.py      → logging configuration
"""
