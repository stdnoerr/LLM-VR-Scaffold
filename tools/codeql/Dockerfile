# CodeQL MCP Server
# Upstream: https://github.com/JordyZomer/codeql-mcp
# Transport: stdio (docker-mcp-bridge invokes `python3 /opt/codeql-mcp/server.py`)
#
# The upstream server.py hardcodes `mcp.run(host="0.0.0.0", port=8000)` which
# starts an SSE listener. We patch it to plain `mcp.run()` so FastMCP falls
# back to stdio — the only transport the bridge can read.

FROM ubuntu:24.04

ARG CODEQL_VERSION=2.25.2

RUN apt-get update && apt-get install -y \
    python3 python3-pip git wget unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN wget -q \
    "https://github.com/github/codeql-action/releases/download/codeql-bundle-v${CODEQL_VERSION}/codeql-bundle-linux64.tar.gz" \
    -O /tmp/codeql-bundle.tar.gz \
    && tar -xzf /tmp/codeql-bundle.tar.gz -C /opt \
    && rm /tmp/codeql-bundle.tar.gz

ENV PATH="/opt/codeql:${PATH}"

RUN git clone --depth 1 https://github.com/JordyZomer/codeql-mcp.git /opt/codeql-mcp \
    && pip3 install --break-system-packages -r /opt/codeql-mcp/requirements.txt \
    && sed -i -E \
        -e 's|FastMCP\("CodeQL", version="1\.0\.0", enable_sse=True\)|FastMCP("CodeQL")|' \
        -e 's|mcp\.run\(host="0\.0\.0\.0", port=8000\)|mcp.run()|' \
        /opt/codeql-mcp/server.py

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.  Sourced from
# the `bridge` named build context (build.additional_contexts in compose).
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

# Entrypoint is supplied by docker-compose.yml via docker-mcp-bridge;
# this fallback keeps the image usable for manual `docker run` inspection.
CMD ["sleep", "infinity"]
