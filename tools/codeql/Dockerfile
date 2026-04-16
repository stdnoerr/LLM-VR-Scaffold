# CodeQL MCP Server
# Upstream MCP server: https://github.com/JordyZomer/codeql-mcp
# Transport: stdio (gateway uses `docker exec -i`)
#
# Provides: CodeQL static analysis with full CodeQL CLI support.
# The CodeQL database volume is mounted at /codeql-dbs.

FROM ubuntu:24.04

ARG CODEQL_VERSION=2.20.4

RUN apt-get update && apt-get install -y \
    python3 python3-pip git wget unzip ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Download and install the CodeQL CLI bundle from GitHub releases
RUN wget -q \
    "https://github.com/github/codeql-action/releases/download/codeql-bundle-v${CODEQL_VERSION}/codeql-bundle-linux64.tar.gz" \
    -O /tmp/codeql-bundle.tar.gz \
    && tar -xzf /tmp/codeql-bundle.tar.gz -C /opt \
    && rm /tmp/codeql-bundle.tar.gz

ENV PATH="/opt/codeql:${PATH}"

# Install the codeql-mcp MCP server
RUN pip3 install --break-system-packages \
    "codeql-mcp @ git+https://github.com/JordyZomer/codeql-mcp.git"

WORKDIR /work

# Container stays alive; gateway docker-execs `python3 -m codeql_mcp` on demand
CMD ["sleep", "infinity"]
