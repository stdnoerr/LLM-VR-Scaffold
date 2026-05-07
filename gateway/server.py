"""
Security-Toolkit MCP Gateway
============================
Custom multi-backend MCP gateway. Replaces docker/mcp-gateway in this stack.

Why this exists
---------------
docker/mcp-gateway in static mode opens a fresh stdio session against the
backend on every JSON-RPC request (socat per-call) — the backend MCP server
process therefore exits between calls and any in-process state is lost.
That breaks every interactive backend in this scaffolding (jadx load_apk →
get_class_source, gdb start_session → continue, codeql register_database →
evaluate_query, ghidra import_binary → decompile_function, etc.).

This gateway holds *one persistent TCP connection per backend* (lazy-opened
on first use, kept alive for the gateway's lifetime). The bridge in each
tool container spawns the real MCP server process exactly once on that
first connect; subsequent JSON-RPC frames reuse the same connection, so
module-level state in the backend persists across calls.

Trade-off vs. per-LLM-session isolation: one Claude Code at a time sees
clean state; if two LLM clients connect concurrently they share the same
backend processes (and therefore the same backend state). Acceptable for
single-operator workflows; revisit if multi-tenant becomes a need.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
from pathlib import Path
from typing import Any

import yaml
import uvicorn

from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
import mcp.types as t


CATALOG_PATH = "/mcp/catalog.yaml"
TOOLS_CONFIG_PATH = "/mcp/tools.yaml"
BACKEND_PORT = 4444
BACKEND_CALL_TIMEOUT = 600.0
BACKEND_INIT_TIMEOUT = 30.0
# StreamReader.readline() default is 64 KiB; a single MCP response line from
# Ghidra decompilation, ghidra/codeql query results, etc. routinely exceeds
# that. Without this, readline raises ValueError("...chunk longer than
# limit...") and we drop the backend connection mid-stream. 64 MiB covers
# any realistic single response.
BACKEND_BUF_LIMIT = 64 * 1024 * 1024

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("gateway")


# ─────────────────────────────────────────────────────────────────────────────
# Backend client — line-delimited JSON-RPC over a long-lived TCP connection
# to the bridge inside each tool container (mcp-<name>:4444).
# ─────────────────────────────────────────────────────────────────────────────


class BackendClient:
    def __init__(self, name: str, host: str, port: int = BACKEND_PORT):
        self.name = name
        self.host = host
        self.port = port
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future] = {}
        self._read_task: asyncio.Task | None = None
        self._send_lock = asyncio.Lock()
        self._closed = False

    async def connect(self) -> None:
        self._reader, self._writer = await asyncio.open_connection(
            self.host, self.port, limit=BACKEND_BUF_LIMIT,
        )
        self._read_task = asyncio.create_task(self._read_loop(), name=f"reader-{self.name}")

    async def _read_loop(self) -> None:
        assert self._reader is not None
        try:
            while True:
                line = await self._reader.readline()
                if not line:
                    return
                try:
                    msg = json.loads(line)
                except Exception as e:
                    log.warning("[%s] malformed line: %r (%s)", self.name, line[:120], e)
                    continue
                msg_id = msg.get("id")
                if msg_id is not None and msg_id in self._pending:
                    fut = self._pending.pop(msg_id)
                    if not fut.done():
                        fut.set_result(msg)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("[%s] reader exited: %r", self.name, e)
        finally:
            self._closed = True
            for fut in list(self._pending.values()):
                if not fut.done():
                    fut.set_exception(ConnectionError(f"backend {self.name} disconnected"))
            self._pending.clear()

    async def _send(self, msg: dict) -> None:
        if self._writer is None or self._closed:
            raise ConnectionError(f"backend {self.name} is not connected")
        line = (json.dumps(msg) + "\n").encode()
        async with self._send_lock:
            self._writer.write(line)
            await self._writer.drain()

    async def request(self, method: str, params: Any = None, *, timeout: float = BACKEND_CALL_TIMEOUT) -> dict:
        req_id = self._next_id
        self._next_id += 1
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        loop = asyncio.get_running_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending[req_id] = fut
        await self._send(msg)
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending.pop(req_id, None)

    async def notify(self, method: str, params: Any = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        await self._send(msg)

    async def initialize(self) -> None:
        await self.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "security-toolkit-gateway", "version": "1.0.0"},
            },
            timeout=BACKEND_INIT_TIMEOUT,
        )
        await self.notify("notifications/initialized")

    async def close(self) -> None:
        self._closed = True
        if self._read_task and not self._read_task.done():
            self._read_task.cancel()
            with contextlib.suppress(BaseException):
                await self._read_task
        if self._writer is not None:
            self._writer.close()
            with contextlib.suppress(BaseException):
                await self._writer.wait_closed()


# ─────────────────────────────────────────────────────────────────────────────
# Tool registry — built once at startup by polling each backend.
# ─────────────────────────────────────────────────────────────────────────────


class Registry:
    def __init__(self) -> None:
        self.tool_to_backend: dict[str, str] = {}
        self.tools: list[t.Tool] = []
        self.clients: dict[str, BackendClient] = {}

    async def populate(self, backends: dict[str, str], allowed: dict[str, set[str]]) -> None:
        log.info("Connecting to %d backends...", len(backends))
        for name, host in backends.items():
            client = BackendClient(name, host)
            try:
                await asyncio.wait_for(client.connect(), timeout=10.0)
                await client.initialize()
                resp = await client.request("tools/list", {})
            except Exception as e:
                log.warning("  ! %s: %r — skipping", name, e)
                with contextlib.suppress(BaseException):
                    await client.close()
                continue

            tools = (resp.get("result") or {}).get("tools") or []
            whitelist = allowed.get(name)
            registered = 0
            for tool in tools:
                tname = tool.get("name")
                if not tname:
                    continue
                if whitelist is not None and tname not in whitelist:
                    continue
                if tname in self.tool_to_backend:
                    log.warning(
                        "  ⚠ tool name collision: %r from %s dropped (already from %s); "
                        "add it to configs/tools.yaml to suppress",
                        tname, name, self.tool_to_backend[tname],
                    )
                    continue
                self.tool_to_backend[tname] = name
                self.tools.append(t.Tool(
                    name=tname,
                    description=tool.get("description") or "",
                    inputSchema=tool.get("inputSchema") or {"type": "object", "properties": {}},
                ))
                registered += 1
            self.clients[name] = client
            log.info("  > %s: %d tools, %d registered", name, len(tools), registered)
        log.info("Total: %d tools across %d backends", len(self.tools), len(self.clients))

    async def close_all(self) -> None:
        for c in self.clients.values():
            with contextlib.suppress(BaseException):
                await c.close()


# ─────────────────────────────────────────────────────────────────────────────
# Config loading
# ─────────────────────────────────────────────────────────────────────────────


def load_config() -> tuple[dict[str, str], dict[str, set[str]]]:
    """Returns (backends_to_connect, allowed_tool_whitelist)."""
    with open(CATALOG_PATH) as f:
        catalog = yaml.safe_load(f) or {}
    backends: dict[str, str] = {}
    for name in (catalog.get("registry") or {}).keys():
        backends[name] = f"mcp-{name}"

    allowed: dict[str, set[str]] = {}
    if Path(TOOLS_CONFIG_PATH).exists():
        with open(TOOLS_CONFIG_PATH) as f:
            cfg = yaml.safe_load(f) or {}
        for backend, lst in cfg.items():
            if isinstance(lst, list):
                allowed[backend] = set(lst)

    env_servers = os.getenv("SERVERS", "").strip()
    if env_servers:
        keep = {s.strip() for s in env_servers.split(",") if s.strip()}
        backends = {k: v for k, v in backends.items() if k in keep}

    return backends, allowed


# ─────────────────────────────────────────────────────────────────────────────
# Content-block conversion: backend dict-form → SDK ContentBlock types.
# ─────────────────────────────────────────────────────────────────────────────


def _convert_content(blocks: Any) -> list[Any]:
    if not isinstance(blocks, list):
        return [t.TextContent(type="text", text=str(blocks))]
    out: list[Any] = []
    for b in blocks:
        if not isinstance(b, dict):
            out.append(t.TextContent(type="text", text=str(b)))
            continue
        kind = b.get("type")
        if kind == "text":
            out.append(t.TextContent(type="text", text=b.get("text", "")))
        elif kind == "image":
            out.append(t.ImageContent(
                type="image",
                data=b.get("data", ""),
                mimeType=b.get("mimeType", "application/octet-stream"),
            ))
        else:
            out.append(t.TextContent(type="text", text=json.dumps(b)))
    return out


# ─────────────────────────────────────────────────────────────────────────────
# Server wiring
# ─────────────────────────────────────────────────────────────────────────────


def build_server(registry: Registry) -> Server:
    server: Server = Server("security-toolkit-gateway")

    @server.list_tools()
    async def _list_tools() -> list[t.Tool]:
        return list(registry.tools)

    @server.call_tool()
    async def _call_tool(name: str, arguments: dict | None) -> list[Any]:
        backend_name = registry.tool_to_backend.get(name)
        if backend_name is None:
            raise ValueError(f"unknown tool: {name}")
        client = registry.clients.get(backend_name)
        if client is None or client._closed:
            raise ConnectionError(f"backend {backend_name} not available")

        resp = await client.request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        if "error" in resp:
            err = resp["error"]
            msg = err.get("message", "") if isinstance(err, dict) else str(err)
            raise RuntimeError(f"{backend_name} returned JSON-RPC error: {msg}")

        result = resp.get("result") or {}
        content = _convert_content(result.get("content", []))
        if result.get("isError"):
            text = "\n".join(c.text for c in content if isinstance(c, t.TextContent)) or "(no detail)"
            raise RuntimeError(f"{backend_name}/{name}: {text}")
        return content

    return server


async def amain() -> None:
    backends, allowed = load_config()
    log.info("Configured backends: %s", list(backends.keys()))

    registry = Registry()
    await registry.populate(backends, allowed)

    server = build_server(registry)
    session_manager = StreamableHTTPSessionManager(app=server)

    # ASGI app: bare-bones routing. Starlette's Mount canonicalizes paths and
    # 307-redirects /mcp → /mcp/, which surprises strict MCP clients; we
    # accept both forms here directly.
    async def asgi_app(scope, receive, send):
        kind = scope["type"]
        if kind == "lifespan":
            async with session_manager.run():
                log.info("Gateway ready on http://0.0.0.0:8811/mcp")
                while True:
                    message = await receive()
                    if message["type"] == "lifespan.startup":
                        await send({"type": "lifespan.startup.complete"})
                    elif message["type"] == "lifespan.shutdown":
                        log.info("Shutting down — closing backend connections")
                        await registry.close_all()
                        await send({"type": "lifespan.shutdown.complete"})
                        return
            return
        if kind == "http":
            path = scope.get("path", "").rstrip("/")
            if path == "/mcp":
                await session_manager.handle_request(scope, receive, send)
                return
            await send({
                "type": "http.response.start",
                "status": 404,
                "headers": [(b"content-type", b"text/plain")],
            })
            await send({"type": "http.response.body", "body": b"Not found. MCP endpoint: /mcp\n"})
            return

    config = uvicorn.Config(asgi_app, host="0.0.0.0", port=8811, log_level="info", access_log=False)
    await uvicorn.Server(config).serve()


if __name__ == "__main__":
    asyncio.run(amain())
