# Binutils / checksec MCP Server
# Custom FastMCP server wrapping common ELF binary analysis utilities.
# Transport: stdio (gateway uses `docker exec -i`)

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    binutils file checksec python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --break-system-packages "mcp[cli]"

COPY binutils_mcp_server.py /app/binutils_mcp_server.py

WORKDIR /work

CMD ["sleep", "infinity"]
