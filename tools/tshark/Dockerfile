# tshark MCP Server
# Custom FastMCP server wrapping tshark CLI for headless packet analysis.
# Transport: stdio (gateway uses `docker exec -i`)
# Profile: extended (opt-in)

FROM ubuntu:24.04

# DEBIAN_FRONTEND=noninteractive avoids the tshark group-access prompt
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y \
    tshark python3 python3-pip \
    && rm -rf /var/lib/apt/lists/*

RUN pip3 install --break-system-packages "mcp[cli]"

COPY tshark_mcp_server.py /app/tshark_mcp_server.py

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
