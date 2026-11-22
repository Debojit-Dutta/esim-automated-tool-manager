/* ========================================
   eSim Automated Tool Manager
   Dashboard JavaScript
======================================== */

// API endpoints
const API = {
    status: "/api/tools/status",
    check: "/api/tools/check/",
    install: "/api/tools/install/",
    update: "/api/tools/update/",
    logs: "/api/logs?lines=100",
    logStream: "/api/logs/stream"
};


// Current action information
let currentAction = null;
let notificationTimer = null;


// ========================================
// API Helper
// ========================================

async function apiRequest(url, options = {}) {

    const response = await fetch(url, {
        headers: {
            "Content-Type": "application/json"
        },
        ...options
    });

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Something went wrong.");
    }

    return data;
}


// ========================================
// Notification System
// ========================================

function showNotification(message, type = "info") {

    const notification = document.getElementById("notification");
    const messageElement = document.getElementById("notification-message");

    messageElement.textContent = message;

    notification.classList.add("show");

    if (type === "success") {
        notification.style.background = "#15803d";
    } else if (type === "error") {
        notification.style.background = "#b91c1c";
    } else {
        notification.style.background = "#1e293b";
    }

    clearTimeout(notificationTimer);

    notificationTimer = setTimeout(() => {
        notification.classList.remove("show");
    }, 5000);
}


// ========================================
// System Status
// ========================================

function updateSystemStatus(online, message) {

    const dot = document.getElementById("system-status-dot");
    const text = document.getElementById("system-status-text");

    dot.style.background = online ? "#16a34a" : "#dc2626";

    text.textContent = message;
}


// ========================================
// Dependency Formatting
// ========================================

function formatDependencies(dependencies) {

    if (!dependencies) {
        return "No dependency information";
    }

    const messages = [];

    if (dependencies.all_satisfied === true) {
        messages.push("All required dependencies satisfied");
    } else if (dependencies.all_satisfied === false) {
        messages.push("Some required dependencies are missing");
    }

    const systemDeps = dependencies.system_deps || [];

    systemDeps.forEach(dep => {

        const name = dep.name || "Unknown";

        if (dep.available) {
            messages.push(`${name}: Available`);
        } else if (dep.required) {
            messages.push(`${name}: Missing (Required)`);
        } else {
            messages.push(`${name}: Not installed (Optional)`);
        }
    });

    const toolDeps = dependencies.tool_deps || [];

    toolDeps.forEach(dep => {

        const name = dep.name || dep.tool_name || "Unknown";

        const available =
            dep.available ??
            dep.installed ??
            dep.satisfied;

        if (available === true) {
            messages.push(`${name}: Available`);
        } else if (available === false) {
            messages.push(`${name}: Missing`);
        } else {
            messages.push(`${name}: Status unknown`);
        }
    });

    return messages.length
        ? messages.join(" | ")
        : "No dependencies required";
}

// ========================================
// Load Tool Status
// ========================================

async function loadToolStatus() {

    try {

        updateSystemStatus(true, "Connecting to backend...");

        const data = await apiRequest(API.status);

        const tools = data.tools;

        let installedCount = 0;
        let missingCount = 0;

        ["ngspice", "kicad"].forEach(toolName => {

            const tool = tools[toolName];

            if (!tool) {
                return;
            }

            updateToolCard(toolName, tool);

            if (tool.installed) {
                installedCount++;
            } else {
                missingCount++;
            }

        });

        document.getElementById("total-tools").textContent =
            Object.keys(tools).length;

        document.getElementById("installed-tools").textContent =
            installedCount;

        document.getElementById("missing-tools").textContent =
            missingCount;

        updateSystemStatus(true, "Backend Connected");

    } catch (error) {

        console.error("Status loading error:", error);

        updateSystemStatus(false, "Backend Connection Failed");

        showNotification(
            "Unable to load tool status: " + error.message,
            "error"
        );
    }
}


// ========================================
// Update Individual Tool Card
// ========================================

function updateToolCard(toolName, tool) {

    const status = document.getElementById(`${toolName}-status`);
    const version = document.getElementById(`${toolName}-version`);
    const path = document.getElementById(`${toolName}-path`);
    const dependencies = document.getElementById(
        `${toolName}-dependencies`
    );

    const installButton = document.querySelector(
        `[data-action="install"][data-tool="${toolName}"]`
    );

    const updateButton = document.querySelector(
        `[data-action="update"][data-tool="${toolName}"]`
    );

    if (tool.installed) {

        status.textContent = "Installed";
        status.className = "status-badge status-installed";

        version.textContent = tool.installed_version || "Unknown";
        path.textContent = tool.install_path || "Not available";

        installButton.disabled = true;
        updateButton.disabled = false;

    } else {

        status.textContent = "Not Installed";
        status.className = "status-badge status-missing";

        version.textContent = "Not installed";
        path.textContent = "Not available";

        installButton.disabled = false;
        updateButton.disabled = true;
    }

    dependencies.textContent = formatDependencies(
        tool.dependencies
    );
}


// ========================================
// Check Individual Tool
// ========================================

async function checkTool(toolName) {

    try {

        showNotification(`Checking ${toolName}...`);

        const data = await apiRequest(
            API.check + toolName
        );

        updateToolCard(toolName, data);

        showNotification(
            `${data.display_name || toolName} status checked successfully.`,
            "success"
        );

        await loadToolStatus();

    } catch (error) {

        console.error("Tool check error:", error);

        showNotification(
            "Check failed: " + error.message,
            "error"
        );
    }
}


// ========================================
// Action Dialog
// ========================================

const actionDialog = document.getElementById("action-dialog");

function openActionDialog(toolName, action) {

    currentAction = {
        toolName: toolName,
        action: action
    };

    const title = document.getElementById("dialog-title");
    const message = document.getElementById("dialog-message");

    const preview = document.getElementById("command-preview");
    const commandText = document.getElementById("command-text");

    const previewButton = document.getElementById("preview-action");
    const confirmButton = document.getElementById("confirm-action");

    preview.hidden = true;
    commandText.textContent = "";

    previewButton.disabled = false;
    confirmButton.disabled = false;

    if (action === "install") {

        title.textContent = `Install ${toolName}`;

        message.textContent =
            `You are about to install ${toolName}. ` +
            `Preview the command first, or explicitly confirm installation.`;

        confirmButton.textContent = "Confirm Installation";

    } else {

        title.textContent = `Update ${toolName}`;

        message.textContent =
            `You are about to update ${toolName}. ` +
            `Preview the command first, or explicitly confirm the update.`;

        confirmButton.textContent = "Confirm Update";
    }

    actionDialog.showModal();
}


// ========================================
// Dry Run Preview
// ========================================

async function previewAction() {

    if (!currentAction) {
        return;
    }

    const { toolName, action } = currentAction;

    const button = document.getElementById("preview-action");
    const preview = document.getElementById("command-preview");
    const commandText = document.getElementById("command-text");

    button.disabled = true;
    button.textContent = "Preparing Preview...";

    try {

        const data = await apiRequest(
            API[action] + toolName,
            {
                method: "POST",
                body: JSON.stringify({
                    dry_run: true
                })
            }
        );

        if (data.command) {

            const command = Array.isArray(data.command)
                ? data.command.join(" ")
                : String(data.command);

            commandText.textContent = command;

        } else {

            commandText.textContent =
                data.error || "No command preview available.";
        }

        preview.hidden = false;

        if (data.error) {
            showNotification(data.error, "error");
        } else {
            showNotification(
                "Dry-run preview generated. No changes were made.",
                "success"
            );
        }

    } catch (error) {

        console.error("Preview error:", error);

        commandText.textContent = error.message;
        preview.hidden = false;

        showNotification(
            "Unable to generate preview: " + error.message,
            "error"
        );

    } finally {

        button.disabled = false;
        button.textContent = "Preview Only";
    }
}


// ========================================
// Confirm Install / Update
// ========================================

async function confirmAction() {

    if (!currentAction) {
        return;
    }

    const { toolName, action } = currentAction;

    const button = document.getElementById("confirm-action");

    const actionName = action === "install"
        ? "installation"
        : "update";

    const confirmed = window.confirm(
        `Are you sure you want to proceed with ${actionName} of ${toolName}?\n\n` +
        "This will execute the package manager command on your system."
    );

    if (!confirmed) {
        return;
    }

    button.disabled = true;
    button.textContent = "Processing...";

    try {

        const data = await apiRequest(
            API[action] + toolName,
            {
                method: "POST",
                body: JSON.stringify({
                    confirmed: true
                })
            }
        );

        actionDialog.close();

        const status = data.status;

        if (status === "success" && data.verified) {

            showNotification(
                `${toolName} ${actionName} completed and verified.`,
                "success"
            );

        } else if (status === "already_installed") {

            showNotification(
                `${toolName} is already installed.`,
                "info"
            );

        } else if (status === "not_installed") {

            showNotification(
                `${toolName} is not installed. Install it first.`,
                "error"
            );

        } else {

            showNotification(
                data.error || `${actionName} result: ${status || "Unknown"}`,
                "error"
            );
        }

        await loadToolStatus();
        await loadLogs();

    } catch (error) {

        console.error("Action error:", error);

        showNotification(
            `${actionName} failed: ${error.message}`,
            "error"
        );

    } finally {

        button.disabled = false;

        button.textContent = action === "install"
            ? "Confirm Installation"
            : "Confirm Update";
    }
}


// ========================================
// Load Recent Logs
// ========================================

function addLogLine(line, prepend = false) {

    const container = document.getElementById("logs-container");

    const placeholder = document.getElementById("logs-placeholder");

    if (placeholder) {
        placeholder.remove();
    }

    const logElement = document.createElement("div");

    logElement.className = "log-line";
    logElement.textContent = line;

    if (prepend) {
        container.prepend(logElement);
    } else {
        container.appendChild(logElement);
    }

    // Keep the latest 200 log entries
    while (container.children.length > 200) {
        container.removeChild(container.lastChild);
    }
}


async function loadLogs() {

    try {

        const data = await apiRequest(API.logs);

        const container = document.getElementById("logs-container");

        container.innerHTML = "";

        if (!data.lines || data.lines.length === 0) {

            const placeholder = document.createElement("div");

            placeholder.className = "log-placeholder";
            placeholder.textContent = "No activity logs available.";

            container.appendChild(placeholder);

            return;
        }

        data.lines.forEach(line => {
            addLogLine(line);
        });

        container.scrollTop = container.scrollHeight;

    } catch (error) {

        console.error("Log loading error:", error);

        const container = document.getElementById("logs-container");

        container.textContent = "Unable to load activity logs.";
    }
}


// ========================================
// Live Log Streaming
// ========================================

function startLiveLogs() {

    if (!("EventSource" in window)) {

        console.warn("This browser does not support EventSource.");

        return;
    }

    const eventSource = new EventSource(API.logStream);

    eventSource.onmessage = function (event) {

        if (event.data) {
            addLogLine(event.data);

            const container = document.getElementById("logs-container");

            container.scrollTop = container.scrollHeight;
        }
    };

    eventSource.onerror = function (error) {

        console.error("Live log connection interrupted:", error);
    };
}


// ========================================
// Event Listeners
// ========================================

document.addEventListener("DOMContentLoaded", function () {

    // Initial dashboard loading
    loadToolStatus();
    loadLogs();

    // Start live log streaming
    startLiveLogs();

    // Refresh button
    document.getElementById("refresh-btn")
        .addEventListener("click", async function () {

            await loadToolStatus();
            await loadLogs();

            showNotification(
                "Dashboard refreshed successfully.",
                "success"
            );
        });


    // Tool action buttons
    document.querySelectorAll("[data-action]").forEach(button => {

        button.addEventListener("click", function () {

            const action = this.dataset.action;
            const toolName = this.dataset.tool;

            if (action === "check") {

                checkTool(toolName);

            } else {

                openActionDialog(toolName, action);
            }
        });
    });


    // Preview button
    document.getElementById("preview-action")
        .addEventListener("click", previewAction);


    // Confirm button
    document.getElementById("confirm-action")
        .addEventListener("click", confirmAction);


    // Cancel button
    document.getElementById("cancel-action")
        .addEventListener("click", function () {

            actionDialog.close();
            currentAction = null;
        });


    // Close notification
    document.getElementById("close-notification")
        .addEventListener("click", function () {

            document.getElementById("notification")
                .classList.remove("show");
        });

});