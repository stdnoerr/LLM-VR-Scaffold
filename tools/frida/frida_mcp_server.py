"""
Frida MCP Server
================
Custom FastMCP server wrapping frida-tools for dynamic binary instrumentation.

Tools:
  list_devices          — enumerate Frida-accessible devices
  list_processes        — enumerate running processes on a device
  attach_and_run_script — attach to a running process and inject a Frida JS script
  spawn_and_instrument  — spawn a program and instrument it from startup
  list_exports          — enumerate exported symbols from a module in a process
  list_imports          — enumerate imported symbols from a module in a process

The container must be run with `privileged: true` to allow ptrace-based
instrumentation of other processes.

Gateway invocation:
  docker exec -i security-toolkit-frida-1 python3 /app/frida_mcp_server.py
"""

import json
import time
from typing import Optional

import frida
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("frida-server")


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _get_device(device_id: str) -> frida.core.Device:
    """Resolve a Frida device by ID, or return the local device for 'local'."""
    if device_id == "local":
        return frida.get_local_device()
    return frida.get_device(device_id)


def _collect_messages(script: frida.core.Script, wait: float = 2.0) -> list:
    """Attach an on-message handler, load the script, wait, then return messages."""
    messages = []

    def on_message(msg, _data):
        if msg["type"] == "send":
            messages.append(msg.get("payload"))
        elif msg["type"] == "error":
            messages.append({"error": msg.get("description", "unknown error")})

    script.on("message", on_message)
    script.load()
    time.sleep(wait)
    return messages


# ─────────────────────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def list_devices() -> str:
    """List all Frida-accessible devices (local system, USB, remote)."""
    try:
        devices = frida.enumerate_devices()
        return json.dumps(
            [{"id": d.id, "name": d.name, "type": str(d.type)} for d in devices],
            indent=2,
        )
    except Exception as exc:
        return f"Error: {exc}"


@mcp.tool()
def list_processes(device_id: str = "local") -> str:
    """
    List all running processes on the specified Frida device.

    device_id: Frida device ID (default 'local' for the host system).
    """
    try:
        device = _get_device(device_id)
        procs = device.enumerate_processes()
        return json.dumps(
            [{"pid": p.pid, "name": p.name} for p in sorted(procs, key=lambda p: p.pid)],
            indent=2,
        )
    except Exception as exc:
        return f"Error: {exc}"


@mcp.tool()
def attach_and_run_script(
    target: str,
    script: str,
    device_id: str = "local",
    wait_seconds: float = 2.0,
) -> str:
    """
    Attach to a running process and inject a Frida JavaScript script.

    target:       PID (integer as string) or process name.
    script:       Frida JavaScript source. Use send() to return data.
    device_id:    Frida device ID (default 'local').
    wait_seconds: Seconds to wait for script output (default 2.0).
    """
    try:
        device = _get_device(device_id)
        pid = int(target) if target.isdigit() else target

        session = device.attach(pid)
        s = session.create_script(script)
        messages = _collect_messages(s, wait=wait_seconds)
        s.unload()
        session.detach()

        return (
            json.dumps(messages, indent=2)
            if messages
            else "Script completed (no send() output)"
        )
    except Exception as exc:
        return f"Error: {exc}"


@mcp.tool()
def spawn_and_instrument(
    program: str,
    script: str,
    args: Optional[list] = None,
    device_id: str = "local",
    wait_seconds: float = 3.0,
) -> str:
    """
    Spawn a program and instrument it from the very first instruction.

    program:      Path to the executable.
    script:       Frida JavaScript source injected before the main thread resumes.
    args:         Optional list of command-line arguments for the program.
    device_id:    Frida device ID (default 'local').
    wait_seconds: Seconds to wait for script output (default 3.0).
    """
    try:
        device = _get_device(device_id)
        pid = device.spawn([program] + (args or []))
        session = device.attach(pid)
        s = session.create_script(script)
        messages = _collect_messages(s, wait=0)  # load before resume
        device.resume(pid)
        time.sleep(wait_seconds)
        s.unload()
        session.detach()
        device.kill(pid)

        return (
            json.dumps(messages, indent=2)
            if messages
            else "Spawn and instrument completed (no send() output)"
        )
    except Exception as exc:
        return f"Error: {exc}"


@mcp.tool()
def list_exports(
    target: str,
    module_name: Optional[str] = None,
    device_id: str = "local",
) -> str:
    """
    List exported symbols from a module in a running process.

    target:      PID (integer as string) or process name.
    module_name: Specific module to inspect; defaults to the main executable module.
    device_id:   Frida device ID (default 'local').
    """
    try:
        device = _get_device(device_id)
        pid = int(target) if target.isdigit() else target
        session = device.attach(pid)

        js_mod = json.dumps(module_name) if module_name else "Process.enumerateModules()[0].name"
        s = session.create_script(f"""
            const modName = {js_mod};
            const exports = Module.enumerateExports(modName);
            send(exports.map(e => ({{name: e.name, address: e.address, type: e.type}})));
        """)
        messages = _collect_messages(s, wait=1.0)
        s.unload()
        session.detach()

        return json.dumps(messages[0] if messages else [], indent=2)
    except Exception as exc:
        return f"Error: {exc}"


@mcp.tool()
def list_imports(
    target: str,
    module_name: Optional[str] = None,
    device_id: str = "local",
) -> str:
    """
    List imported symbols for a module in a running process.

    target:      PID (integer as string) or process name.
    module_name: Specific module to inspect; defaults to the main executable module.
    device_id:   Frida device ID (default 'local').
    """
    try:
        device = _get_device(device_id)
        pid = int(target) if target.isdigit() else target
        session = device.attach(pid)

        js_mod = json.dumps(module_name) if module_name else "Process.enumerateModules()[0].name"
        s = session.create_script(f"""
            const modName = {js_mod};
            const imports = Module.enumerateImports(modName);
            send(imports.map(i => ({{name: i.name, module: i.module, address: i.address, type: i.type}})));
        """)
        messages = _collect_messages(s, wait=1.0)
        s.unload()
        session.detach()

        return json.dumps(messages[0] if messages else [], indent=2)
    except Exception as exc:
        return f"Error: {exc}"


if __name__ == "__main__":
    mcp.run(transport="stdio")
