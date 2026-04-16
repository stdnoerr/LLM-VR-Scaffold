# GDB MCP Server
# Upstream MCP server: https://github.com/pansila/mcp_server_gdb
# Transport: stdio (gateway uses `docker exec -i`)
#
# Provides: GDB-based dynamic debugging — breakpoints, stepping, memory inspection.
# Requires SYS_PTRACE capability and seccomp:unconfined (set in docker-compose.yml).

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    gdb gdb-multiarch \
    curl git build-essential ca-certificates \
    libssl-dev pkg-config \
    && rm -rf /var/lib/apt/lists/*

# Install Rust to build mcp_server_gdb
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
    | sh -s -- -y --default-toolchain stable --profile minimal

ENV PATH="/root/.cargo/bin:${PATH}"

# Clone and build the GDB MCP server
ARG MCP_SERVER_GDB_REF=main
RUN git clone --depth 1 --branch "${MCP_SERVER_GDB_REF}" \
    https://github.com/pansila/mcp_server_gdb.git /opt/mcp_server_gdb

WORKDIR /opt/mcp_server_gdb
RUN cargo build --release

WORKDIR /work

# Gateway starts the MCP server via:
#   docker exec -i <container> /opt/mcp_server_gdb/target/release/mcp-server-gdb
CMD ["sleep", "infinity"]
