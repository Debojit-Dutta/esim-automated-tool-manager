# eSim Automated Tool Manager

<p align="center">
  <strong>A Web-Based Automated Tool Management System for eSim</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.9%2B-blue?logo=python" alt="Python">
  <img src="https://img.shields.io/badge/Flask-3.x-black?logo=flask" alt="Flask">
  <img src="https://img.shields.io/badge/Frontend-HTML%20%7C%20CSS%20%7C%20JavaScript-orange" alt="Frontend">
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-green" alt="Platform">
  <img src="https://img.shields.io/badge/Tests-358%20Passed-brightgreen" alt="Tests">
</p>

---

## Overview

**eSim Automated Tool Manager** is a web-based application developed to simplify the installation, detection, dependency checking, and update management of essential external tools required by [eSim](https://esim.fossee.in/), the open-source Electronic Design Automation (EDA) platform developed by FOSSEE, IIT Bombay.

eSim depends on external software such as **Ngspice** and **KiCad**. Managing these tools manually can be time-consuming, particularly when dealing with different operating systems, package managers, software versions, and dependencies.

This project provides a centralized web dashboard that helps users manage these tools through a simple and organized interface.

## Key Features

- **Automatic Tool Detection:** Detects whether Ngspice and KiCad are installed on the system.
- **Dependency Checker:** Checks required and optional dependencies.
- **Installation Manager:** Supports installation through available system package managers.
- **Update Manager:** Checks for available updates and manages update operations.
- **Dry-Run Mode:** Previews installation and update commands without executing them.
- **Configuration Management:** Maintains tool configuration and installation information.
- **Web Dashboard:** Provides a centralized interface for managing supported tools.
- **Real-Time Logging:** Displays application activity through a live log panel.
- **Cross-Platform Support:** Supports Windows and Linux package managers.

## Supported Tools

| Tool | Description |
|---|---|
| Ngspice | Open-source circuit simulation program |
| KiCad | Electronic Design Automation software for schematic capture and PCB design |

## Supported Platforms

| Operating System | Package Manager | Priority |
|---|---|---|
| Windows 11 | Winget | Primary |
| Windows | Chocolatey | Fallback |
| Ubuntu / Debian | APT / APT-GET | Primary |
| Fedora / RHEL | DNF | Primary |

Package manager availability depends on the operating system and local environment.

## Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Backend Framework | Flask |
| Frontend | HTML5, CSS3, Vanilla JavaScript |
| Configuration | JSON |
| Logging | Python Logging |
| Log Rotation | RotatingFileHandler |
| Process Execution | Python Subprocess |
| Version Comparison | Packaging |
| Testing | Pytest |

## Project Architecture

The application follows a modular architecture that separates the core business logic from the Flask API and frontend components.

```text
                 USER
                   |
                   v
             WEB DASHBOARD
             HTML / CSS / JS
                   |
                   v
              FLASK SERVER
                   |
          -------------------
          |        |        |
          v        v        v
       TOOLS     LOGS   DASHBOARD
        API       API     ROUTE
          |
          v
       CORE MODULES
          |
    ---------------------
    |        |          |
    v        v          v
 Detector Installer  Updater
    |        |          |
    v        v          v
 Dependency Config   Package
 Checker   Manager   Managers
          |
          v
       CONFIG.JSON
```

## Project Structure

```text
esim-automated-tool-manager/
│
├── app.py
├── config.json
├── requirements.txt
├── README.md
│
├── core/
│   ├── __init__.py
│   ├── config_manager.py
│   ├── dependency_checker.py
│   ├── detector.py
│   ├── installer.py
│   ├── logger_setup.py
│   └── updater.py
│
├── routes/
│   ├── __init__.py
│   ├── dashboard.py
│   ├── logs_api.py
│   └── tools_api.py
│
├── templates/
│   └── index.html
│
├── static/
│   ├── css/
│   ├── icons/
│   └── js/
│
├── tests/
│   ├── __init__.py
│   ├── test_api.py
│   ├── test_config_manager.py
│   ├── test_dependency_checker.py
│   ├── test_detector.py
│   ├── test_installer.py
│   ├── test_logger_setup.py
│   └── test_updater.py
│
├── docs/
│   ├── api_reference.md
│   ├── architecture.md
│   └── user_guide.md
│
└── logs/
```

## Installation and Setup

### Prerequisites

- Python 3.9 or higher.
- pip package manager.
- Git (for cloning the repository).
- Windows or a supported Linux distribution.

### 1. Clone the Repository

```bash
git clone https://github.com/Debojit-Dutta/esim-automated-tool-manager.git
```

Navigate into the project directory:

```bash
cd esim-automated-tool-manager
```

Alternatively, download the repository as a ZIP file and extract it.

### 2. Create a Virtual Environment

**Windows:**

```cmd
python -m venv venv
```

**Linux:**

```bash
python3 -m venv venv
```

### 3. Activate the Virtual Environment

**Windows Command Prompt:**

```cmd
venv\Scripts\activate
```

**Windows PowerShell:**

```powershell
.\venv\Scripts\Activate.ps1
```

**Linux:**

```bash
source venv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Run the Application

```bash
python app.py
```

### 6. Open the Dashboard

Open your browser and visit:

```text
http://127.0.0.1:5000
```

The eSim Automated Tool Manager dashboard should now be available.

## API Documentation

The application provides REST API endpoints for tool management and log monitoring.

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | Displays the main dashboard |
| `/api/tools/status` | GET | Retrieves the status of all managed tools |
| `/api/tools/check/<name>` | GET | Checks an individual tool and its dependencies |
| `/api/tools/install/<name>` | POST | Handles installation of a specified tool |
| `/api/tools/update/<name>` | POST | Handles updating a specified tool |
| `/api/logs` | GET | Retrieves recent application log entries |
| `/api/logs/stream` | GET | Streams live logs using Server-Sent Events (SSE) |

## Installation and Update Safety

The application incorporates safety mechanisms to prevent unintended system modifications.

- **Dry-Run Mode:** Previews commands without executing them.
- **Explicit Confirmation:** Actual installation and update operations require confirmation.
- **Tool Allowlisting:** Only predefined supported tools can be managed.
- **Command Safety:** Uses Python's `subprocess` with `shell=False`.
- **No Arbitrary Commands:** Does not accept arbitrary commands through API requests.
- **No Automatic Privilege Escalation:** Does not automatically request administrator privileges.

## Testing

The project uses **Pytest** for automated unit and integration testing.

Run the complete test suite:

```bash
python -m pytest -W error
```

### Test Coverage

The test suite covers:

- API functionality and error handling.
- Configuration management.
- Dependency checking.
- Tool detection.
- Installation functionality.
- Logging configuration.
- Update functionality.

**Latest recorded test result: 358 tests passed.**

## Future Improvements

Potential future enhancements include:

- Adding support for more EDA tools.
- Improving automatic version discovery.
- Providing detailed installation diagnostics.
- Enhancing configuration management.
- Improving dashboard visualization and monitoring.
- Expanding automated test coverage.

## Author

**Debojit Dutta**

Data Science Student  
Dr. B.C. Roy Engineering College

- GitHub: [@Debojit-Dutta](https://github.com/Debojit-Dutta)
- Project Repository: [eSim Automated Tool Manager](https://github.com/Debojit-Dutta/esim-automated-tool-manager)

---

<p align="center">
  Developed as part of the <strong>eSim Semester Long Internship – Autumn 2026</strong>.
</p>