# Frida MCP Server
# Custom FastMCP server wrapping frida-tools for dynamic instrumentation.
# Transport: stdio (gateway uses `docker exec -i`)
# Profile: extended (opt-in)
#
# Requires privileged: true in docker-compose.yml for process instrumentation.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

# frida-tools: Frida CLI + Python bindings
# mcp[cli]: FastMCP framework
RUN pip3 install --break-system-packages frida-tools "mcp[cli]"

COPY frida_mcp_server.py /app/frida_mcp_server.py

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
