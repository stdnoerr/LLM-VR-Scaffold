# Ghidra MCP Server
# Upstream MCP server: https://github.com/clearbluejar/pyghidra-mcp
# Transport: stdio (gateway uses `docker exec -i`)
#
# Provides: headless Ghidra decompilation and analysis via pyghidra/JPype.
# Ghidra projects are persisted to the ghidra-projects volume at /ghidra-projects.

FROM ubuntu:24.04

ARG GHIDRA_VERSION=12.0.4

RUN apt-get update && apt-get install -y \
    openjdk-21-jdk python3 python3-pip wget unzip ca-certificates jq git \
    && rm -rf /var/lib/apt/lists/*

# Download and install Ghidra
RUN wget \
    $(wget -q -O- -H "Accept: application/vnd.github+json" -H "X-GitHub-Api-Version: 2026-03-10" https://api.github.com/repos/NationalSecurityAgency/ghidra/releases/tags/Ghidra_${GHIDRA_VERSION}_build | jq -r --arg GHIDRA_VERSION "$GHIDRA_VERSION" '.assets[] | select(.name | test("ghidra_\($GHIDRA_VERSION)_PUBLIC.*.zip")) | .browser_download_url') \
    -O /tmp/ghidra.zip \
    && unzip -q /tmp/ghidra.zip -d /opt \
    && rm /tmp/ghidra.zip \
    && ln -s /opt/ghidra_* /opt/ghidra

# pyghidra requires GHIDRA_INSTALL_DIR to locate the Ghidra installation
ENV GHIDRA_INSTALL_DIR="/opt/ghidra"
ENV JAVA_HOME="/usr/lib/jvm/java-21-openjdk-amd64"

# Install pyghidra (Ghidra Python bridge) and the pyghidra-mcp MCP server
RUN pip3 install --break-system-packages \
    pyghidra \
    "pyghidra-mcp@git+https://github.com/clearbluejar/pyghidra-mcp.git"

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
