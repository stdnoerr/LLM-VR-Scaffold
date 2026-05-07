# AFL++ MCP Server
# Upstream MCP server: https://github.com/kevin-valerio/aflpp-mcp
# Transport: stdio (gateway uses `docker exec -i`)
# Profile: extended (opt-in)
#
# Provides: AFL++ fuzzing campaign management, corpus inspection, crash triage.
# AFL++ findings are persisted to the afl-findings volume at /findings.

FROM ubuntu:24.04

# AFL++ build dependencies
RUN apt-get update && apt-get install -y \
    build-essential git python3 python3-pip \
    cmake ninja-build \
    clang llvm lld \
    libglib2.0-dev libpixman-1-dev \
    ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

# Install Node.js 22 for the aflpp-mcp MCP server
RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# Build AFL++ from source (pinned release for reproducibility)
ARG AFLPP_VERSION=4.21c
RUN git clone --depth 1 --branch "v${AFLPP_VERSION}" \
    https://github.com/AFLplusplus/AFLplusplus.git /opt/AFLplusplus

WORKDIR /opt/AFLplusplus
RUN make distrib -j"$(nproc)" && make install
# Remove source after install to reduce layer size
RUN rm -rf /opt/AFLplusplus

# Clone, install, and build the aflpp-mcp MCP server
RUN git clone --depth 1 \
    https://github.com/kevin-valerio/aflpp-mcp.git /opt/aflpp-mcp

WORKDIR /opt/aflpp-mcp
RUN npm install && npm run build

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

# Gateway starts the MCP server via:
#   docker exec -i <container> node /opt/aflpp-mcp/dist/index.js
CMD ["sleep", "infinity"]
