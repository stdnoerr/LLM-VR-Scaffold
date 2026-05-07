# IDA Pro MCP Server
# Upstream MCP server: https://github.com/blacktop/ida-mcp-rs
# Transport: stdio (gateway uses `docker exec -i`)
# Profile: ida (opt-in only)
#
# IMPORTANT — Prerequisites:
#   1. A valid IDA Pro installation on the host.
#   2. Set IDA_INSTALL_PATH in your .env file (default: /opt/ida-pro).
#   3. The IDA Pro directory is mounted read-only into the container at /opt/ida-pro.
#   4. After `docker compose --profile ida up -d`, build the ida-mcp-rs binary:
#        docker exec security-toolkit-ida-pro-1 /usr/local/bin/build-ida-mcp.sh
#   5. The built binary is cached inside the container; restart is not required.
#
# IDA Pro databases are persisted to the ida-databases volume at /ida-databases.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    curl git build-essential ca-certificates \
    libssl-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install the Rust toolchain (required to build ida-mcp-rs)
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
    | sh -s -- -y --default-toolchain stable --profile minimal

ENV PATH="/root/.cargo/bin:${PATH}"

# Clone the ida-mcp-rs source code
ARG IDA_MCP_RS_REF=main
RUN git clone --depth 1 --branch "${IDA_MCP_RS_REF}" \
    https://github.com/blacktop/ida-mcp-rs.git /opt/ida-mcp-rs

# Build helper script — run this after mounting your IDA Pro installation
RUN printf '#!/bin/bash\nset -e\necho "Building ida-mcp-rs against IDA at ${IDA_DIR}..."\ncd /opt/ida-mcp-rs\nIDALIB="${IDA_DIR}" cargo build --release\necho "Done: /opt/ida-mcp-rs/target/release/ida-mcp"\n' \
    > /usr/local/bin/build-ida-mcp.sh \
    && chmod +x /usr/local/bin/build-ida-mcp.sh

# IDA Pro directory is volume-mounted from the host at runtime
ENV IDA_DIR=/opt/ida-pro

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
# python3 isn't otherwise required for ida-mcp-rs but the bridge needs it;
# add a minimal interpreter just for the bridge.
RUN apt-get update && apt-get install -y --no-install-recommends python3-minimal \
    && rm -rf /var/lib/apt/lists/*
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
