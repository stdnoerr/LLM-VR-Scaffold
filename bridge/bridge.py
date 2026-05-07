"""
docker-mcp-bridge replacement
=============================
A tiny TCP-to-stdio splicer: listens on :4444, and on each accepted
connection spawns the wrapped command with stdin/stdout connected to
the socket. State in the wrapped process persists for the lifetime of
the connection — our gateway holds one persistent connection per
backend, so each tool's MCP server stays alive across calls.

Replaces docker/mcp-gateway's `docker-mcp-bridge` Go binary, which used
to be mounted via a Compose `type: image` volume — that mechanism kept
breaking when the upstream image was re-pulled (stale image-digest
references → "/docker-mcp/misc/docker-mcp-bridge: No such file or
directory" on container restart).  By baking this script into each
tool image we drop both the runtime image-volume and the
docker/mcp-gateway dependency.

Usage (in compose entrypoints):
    ["python3", "/usr/local/bin/bridge", "<cmd>", "<args>...]
"""

from __future__ import annotations

import asyncio
import os
import sys

PORT = int(os.getenv("BRIDGE_PORT", "4444"))
CHUNK = 65536


async def _pump(read_fn, write_obj, close_fn) -> None:
    try:
        while True:
            data = await read_fn(CHUNK)
            if not data:
                return
            write_obj.write(data)
            drain = getattr(write_obj, "drain", None)
            if drain is not None:
                await drain()
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        try:
            close_fn()
        except Exception:
            pass


async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, cmd: list[str]) -> None:
    peer = writer.get_extra_info("peername")
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            # stderr inherits the bridge's stderr, so backend logs surface
            # via `docker logs <container>`.
        )
    except Exception as exc:
        print(f"[bridge] {peer} spawn failed: {exc!r}", file=sys.stderr, flush=True)
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass
        return

    print(f"[bridge] {peer} connected, child pid={proc.pid}", file=sys.stderr, flush=True)

    sock_to_proc = _pump(reader.read, proc.stdin, proc.stdin.close)
    proc_to_sock = _pump(proc.stdout.read, writer, writer.close)

    try:
        await asyncio.gather(sock_to_proc, proc_to_sock, return_exceptions=True)
    finally:
        if proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
            except ProcessLookupError:
                pass
        try:
            if not writer.is_closing():
                writer.close()
                await writer.wait_closed()
        except Exception:
            pass
        print(
            f"[bridge] {peer} disconnected, child exit={proc.returncode}",
            file=sys.stderr,
            flush=True,
        )


async def main() -> None:
    if len(sys.argv) < 2:
        print("usage: bridge <command> [args...]", file=sys.stderr)
        sys.exit(2)

    cmd = sys.argv[1:]

    server = await asyncio.start_server(
        lambda r, w: handle(r, w, cmd),
        host="0.0.0.0",
        port=PORT,
    )
    print(
        f"[bridge] listening on 0.0.0.0:{PORT} -> {' '.join(cmd)}",
        file=sys.stderr,
        flush=True,
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
