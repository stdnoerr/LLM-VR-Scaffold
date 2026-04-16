# Radare2 MCP Server
# Upstream MCP server: https://github.com/radareorg/radare2-mcp
# Transport: stdio via r2pm (gateway uses `docker exec -i`)
#
# Provides: radare2 binary analysis, disassembly, scripting.
# r2mcp is installed via r2pm (radare2's package manager) and started with `r2pm -r r2mcp`.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    radare2 python3 python3-pip git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Update the r2pm package index and install the r2mcp plugin
RUN r2pm update && r2pm -ci r2mcp

WORKDIR /work

# Gateway starts the MCP server via: docker exec -i <container> r2pm -r r2mcp
CMD ["sleep", "infinity"]
