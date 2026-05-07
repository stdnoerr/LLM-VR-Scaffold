# angr MCP Server
# Upstream: https://github.com/karimodm/angrMCP
# Transport: stdio (docker-mcp-bridge invokes `python3 -m angr_mcp`)
# Profile: extended (opt-in)

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    python3 python3-pip git ca-certificates \
    build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

RUN git clone --depth 1 https://github.com/karimodm/angrMCP.git /opt/angrMCP

# Upstream's pyproject.toml declares `packages = ["angr_mcp"]`, which skips
# the `angr_mcp.server` subpackage — breaking `python3 -m angr_mcp`.  Patch
# to include all nested packages before installing.
# Upstream's pyproject.toml declares `packages = ["angr_mcp"]`, which skips
# every subpackage (utils, server, server.taint_engine).  Switch to find-all.
RUN sed -i 's|packages = \["angr_mcp"\]|packages = {find = {include = ["angr_mcp*"]}}|' \
        /opt/angrMCP/pyproject.toml \
    && pip3 install --break-system-packages /opt/angrMCP

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
