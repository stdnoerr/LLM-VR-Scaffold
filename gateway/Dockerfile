# Security-Toolkit MCP Gateway
# =============================
# Custom multi-backend MCP gateway. Replaces docker/mcp-gateway because that
# image opens a fresh stdio session against each backend per JSON-RPC call,
# which discards in-process state and breaks every interactive backend
# (jadx, gdb, lldb, codeql, ghidra, radare2, angr, frida).
#
# This gateway keeps one persistent TCP connection to each tool container's
# bridge for the gateway's lifetime, so backend MCP server processes stay
# alive and module-level state survives across calls.
#
# No Docker socket required — backend connections go to mcp-<name>:4444 over
# the compose network.

FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir \
        mcp \
        uvicorn \
        starlette \
        pyyaml

COPY server.py /app/server.py

EXPOSE 8811

CMD ["python3", "/app/server.py"]
