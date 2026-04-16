# angr MCP Server
# Upstream MCP server: https://github.com/karimodm/angrMCP
# Transport: stdio (gateway uses `docker exec -i`)
# Profile: extended (opt-in)
#
# Provides: symbolic execution, binary analysis, CFG exploration via angr.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    python3 python3-pip git ca-certificates \
    build-essential libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# Clone the angrMCP repository and install its dependencies
RUN git clone --depth 1 https://github.com/karimodm/angrMCP.git /opt/angrMCP

WORKDIR /opt/angrMCP

# angr and its dependencies (claripy, cle, archinfo, etc.)
RUN pip3 install --break-system-packages -r requirements.txt

WORKDIR /work

# Gateway starts the MCP server via: docker exec -i <container> python3 /opt/angrMCP/server.py
CMD ["sleep", "infinity"]
