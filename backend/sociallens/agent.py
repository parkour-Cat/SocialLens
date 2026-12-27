"""Plugin-first setup and diagnostics for local Agent clients."""
from __future__ import annotations

from pathlib import Path

from . import __version__, agent_service as service

HINTS = {
    "offline": "Start the local service with sociallens agent start, using the same port.",
    "conflict": "The port is occupied or returned an unexpected response. Check the extension address.",
    "timeout": "The local service is not responding. Check the port and retry.",
    "denied": "Check local service permissions. Do not share credentials.",
    "version_mismatch": "Use matching versions of the extension and local service. Preserve user data.",
    "extension_version_mismatch": "Check versions in all open browser profiles and reload matching extensions.",
    "extension_offline": "Open the browser extension and choose Check again. Verify its local port.",
    "extension_missing_actions": "Update or reload the extension, then check again.",
    "unmanaged": "This service was started elsewhere. Use its original launcher to stop it.",
    "busy": "There are active jobs. Wait for them to finish before stopping.",
    "start_failed": "Could not launch the installed backend. Check installation and data directory permissions.",
    "start_timeout": "Startup has not completed. Check again before starting another service.",
    "stop_failed": "Unable to confirm shutdown. Check the service before retrying.",
    "client_missing": "The chosen Agent CLI was not found. Check PATH or use --client other for manual settings.",
    "client_conflict": "The existing sociallens MCP entry differs or is disabled. Inspect it before making changes.",
    "client_error": "Could not verify the selected Agent's settings. Check CLI version, configuration and write permissions.",
    "manual_setup": "Add the returned server and skills in your Agent. Verify status and list_platforms after reconnecting.",
    "not_configured": "Run sociallens agent setup for the selected client and port.",
    "skills_missing": "Reinstall a matching release with bundled skills.",
    "skills_outdated": "Run sociallens agent setup for this client to refresh unchanged SocialLens skills.",
    "skill_conflict": "An existing skill differs. Keep user changes and review the individual skill states before retrying.",
}


def run_agent(action: str, port: int, client: str | None, skills: list[Path], eager: bool = False) -> dict:
    if action == "stop":
        server = service.stop(port)
    elif action == "check":
        server = service.probe(port)
    else:
        server = service.ensure_running(port)
    data = {"server": server, "installed_version": __version__}
    error = None
    if action == "stop":
        if server["state"] != "offline":
            error = "stop_failed" if server["state"] == "ready" else server["state"]
    elif server["state"] != "ready":
        error = server["state"]
    elif action == "check" and server["extension"]["state"] != "ready":
        error = "extension_" + server["extension"]["state"]
    if client and (action == "check" or (action == "setup" and not error)):
        from .agent_clients import configure

        agent = configure(client, port, skills, install=action == "setup", eager=eager)
        data["agent"] = agent
        if not error and agent["state"] != "configured":
            error = agent["state"]
        if agent["state"] == "configured":
            data["next"] = "Reconnect the Agent if needed. Call status, list_platforms and get_skill_example in that session to verify."
    if action in ("setup", "check"):
        data["browser_ready"] = server.get("extension", {}).get("state") == "ready" and server["state"] == "ready"
    report = {"success": not error, "data": data}
    if error:
        report["error"] = {"code": error, "message": HINTS[error]}
    return report
