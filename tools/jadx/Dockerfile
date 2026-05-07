# JADX MCP Server
# ================================
# Custom FastMCP server wrapping the pre-built JADX CLI + baksmali.
# Tool surface mirrors Qtty/jadx-mcp-server (14 tools) but without pulling
# the Spring-AI Java build — so `docker compose build mcp-jadx` takes ~1 min
# instead of ~10 min of Maven dep resolution.
#
# Vendored binaries under ./vendor/:
#   jadx.zip     — skylot/jadx v1.5.5 CLI bundle
#                  (https://github.com/skylot/jadx/releases)
#   baksmali.jar — baksmali 2.5.2 for smali output from classes*.dex
#                  (https://bitbucket.org/JesusFreke/smali/downloads)
#
# To refresh: re-download those two files into ./vendor/ and rebuild.  The
# wrapper itself (jadx_mcp_server.py) is backend-version-agnostic.
#
# Tools: load_apk, get_all_classes, get_class_source, get_methods_of_class,
#        get_fields_of_class, get_method_by_name, search_method_by_name,
#        get_exported_components, get_android_manifest,
#        get_main_activity_class, get_all_resource_file_names,
#        get_resource_file, get_smali_of_class, get_smali_of_method.

FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        openjdk-21-jre-headless \
        python3 python3-pip \
        unzip \
        ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# FastMCP (Python MCP SDK) — same version every other custom backend in this
# scaffolding uses.
RUN pip3 install --break-system-packages --no-cache-dir mcp

# Unpack the pre-built JADX CLI.  The zip root is `jadx-<version>/`; we strip
# that so the launcher lands at /opt/jadx/bin/jadx regardless of version.
COPY vendor/jadx.zip /tmp/jadx.zip
RUN mkdir -p /opt/jadx \
    && unzip -q /tmp/jadx.zip -d /opt/jadx \
    && rm /tmp/jadx.zip \
    && chmod +x /opt/jadx/bin/jadx /opt/jadx/bin/jadx-gui \
    && test -x /opt/jadx/bin/jadx \
    && test -f /opt/jadx/lib/jadx-*-all.jar

COPY vendor/baksmali.jar /opt/baksmali.jar

COPY jadx_mcp_server.py /app/jadx_mcp_server.py

# bridge.py: TCP↔stdio splicer; gateway connects on :4444.
COPY --from=bridge bridge.py /usr/local/bin/bridge

WORKDIR /work

CMD ["sleep", "infinity"]
