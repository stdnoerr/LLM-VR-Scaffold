# LLDB MCP Server
# Upstream: https://github.com/stass/lldb-mcp
# Transport: stdio (docker-mcp-bridge invokes `python3 /opt/lldb-mcp/lldb_mcp.py`)
#
# Upstream distributes lldb_mcp.py as a single script, not an installable
# package. The PyPI `lldb-mcp-server` wheel is a different, unrelated project.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    lldb python3 python3-pip git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --break-system-packages "mcp[cli]"

RUN git clone --depth 1 https://github.com/stass/lldb-mcp.git /opt/lldb-mcp

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
