# Radare2 MCP Server
# Upstream: https://github.com/radareorg/radare2-mcp
# Transport: stdio (docker-mcp-bridge invokes `r2pm -r r2mcp`)
#
# r2mcp is built from source by r2pm and linked against radare2 + pkg-config.
# We pass `--` with `pipefail -o errexit` equivalent logic by asserting the
# binary ended up on disk — `r2pm -ci` swallows build errors on its own.

FROM ubuntu:24.04

# r2mcp links against r_core (from radare2-dev) and libxxhash (separate pkg).
# Ubuntu 24.04 doesn't ship a radare2-dev, so we install r2 from source with
# the dev headers alongside.
RUN apt-get update && apt-get install -y \
    python3 python3-pip git curl ca-certificates \
    build-essential pkg-config libxxhash-dev \
    && rm -rf /var/lib/apt/lists/*

# Install radare2 + headers from source.  Note: `sys/install.sh` installs as
# symlinks into the build dir, so deleting /tmp/radare2 afterwards would break
# the install — we use `make install` instead.
ARG R2_VERSION=6.1.4
RUN git clone --depth 1 --branch "${R2_VERSION}" https://github.com/radareorg/radare2.git /tmp/radare2 \
    && cd /tmp/radare2 \
    && ./configure --prefix=/usr/local \
    && make -j"$(nproc)" \
    && make install \
    && ldconfig \
    && rm -rf /tmp/radare2 /root/.cache

# `-U` seeds/refreshes the package database, then `-ci` does a clean install.
RUN r2pm -U \
    && r2pm -ci r2mcp \
    && test -x /root/.local/share/radare2/prefix/bin/r2mcp

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
