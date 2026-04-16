# LLDB MCP Server
# Upstream MCP server: https://github.com/stass/lldb-mcp  (pip: lldb-mcp-server)
# Transport: stdio (gateway uses `docker exec -i`)
#
# Provides: LLDB-based debugging — compatible with Swift, C++, Objective-C binaries.
# Requires SYS_PTRACE capability and seccomp:unconfined (set in docker-compose.yml).

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    lldb python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

# Install the lldb-mcp MCP server
RUN pip3 install --break-system-packages lldb-mcp-server

WORKDIR /work

# Gateway starts the MCP server via:
#   docker exec -i <container> lldb-mcp-server
CMD ["sleep", "infinity"]
