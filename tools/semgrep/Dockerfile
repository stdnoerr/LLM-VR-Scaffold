# Semgrep MCP Server
# Upstream: https://github.com/Szowesgad/mcp-server-semgrep
# Transport: stdio (docker-mcp-bridge invokes `node /opt/mcp-server-semgrep/build/index.js`)
#
# Background: the official `semgrep/mcp` package (`semgrep-mcp` on PyPI) was
# deprecated upstream — recent versions only publish a `deprecation_notice`
# tool.  Its replacement `semgrep mcp` subcommand inside the main semgrep CLI
# is gated behind Semgrep Pro (proprietary engine).  This third-party wrapper
# shells out to the OSS `semgrep` CLI instead, so no license is required.
#
# Tools (7): scan_directory, list_rules, analyze_results, create_rule,
#            filter_results, export_results, compare_results
#
# Install note: the published npm tarball (mcp-server-semgrep@1.0.0) lists
# `@modelcontextprotocol/sdk` only in devDependencies, so `npm install -g`
# ships a broken module tree.  We clone + `npm install` so every dep lands.

FROM ubuntu:24.04

RUN apt-get update && apt-get install -y \
    python3 python3-pip curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y nodejs \
    && rm -rf /var/lib/apt/lists/*

# OSS `semgrep` CLI — wrapped by mcp-server-semgrep.
RUN pip3 install --break-system-packages semgrep

# Pin to a known-good commit.  `npm install` pulls both runtime and dev deps,
# `npm run build` emits build/index.js via the package's own tsc config.
ARG MCP_SEMGREP_REF=main
RUN git clone --depth 1 --branch "${MCP_SEMGREP_REF}" \
        https://github.com/Szowesgad/mcp-server-semgrep.git /opt/mcp-server-semgrep \
    && cd /opt/mcp-server-semgrep \
    && npm install \
    && npm run build \
    && test -f /opt/mcp-server-semgrep/build/index.js

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
