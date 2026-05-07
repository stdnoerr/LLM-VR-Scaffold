# GDB MCP Server
# Upstream: https://github.com/Ipiano/gdb-mcp
# Transport: stdio (docker-mcp-bridge invokes `python3 -m gdb_mcp`)
#
# Replaces the earlier Rust pansila/mcp_server_gdb server, which rejected
# tools/list when the `notifications/initialized` handshake hadn't been
# fully processed yet (timing-sensitive bug with docker/mcp-gateway).  The
# Python server here uses the official MCP SDK's stdio handshake, which is
# tested for MCP protocol compliance.
#
# Exposes 22 tools — session mgmt, thread/frame nav, breakpoints, execution
# control, data inspection.  See TOOLS.md in the upstream repo.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    gdb gdb-multiarch \
    python3 python3-pip git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install from source so we pin to a known-good commit.
ARG GDB_MCP_REF=master
RUN git clone --depth 1 --branch "${GDB_MCP_REF}" \
        https://github.com/Ipiano/gdb-mcp.git /opt/gdb-mcp \
    && pip3 install --break-system-packages /opt/gdb-mcp

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
