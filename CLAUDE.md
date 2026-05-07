# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

A Dockerized scaffold that fronts a dozen-plus security-analysis tools (CodeQL, Semgrep, Ghidra, IDA Pro, Radare2, angr, JADX, GDB, LLDB, Frida, AFL++, tshark, binutils) behind **one** Streamable-HTTP MCP endpoint at `http://localhost:8811/mcp`. The gateway is a small custom Python aggregator (`gateway/server.py`) that holds one persistent TCP connection per backend for its lifetime — backend MCP server processes stay alive across calls, so module-level state (jadx-loaded APKs, gdb sessions, ghidra projects, codeql databases, etc.) survives. Every tool is a long-lived Compose service named `mcp-<tool>`. There is no application logic to build or test — the repo is compose + a set of tool-container Dockerfiles + a custom catalog + the gateway.

## Common commands

```bash
# Bring up the core stack (gateway + non-profile tools)
docker compose up -d --build

# Opt-in profiles
docker compose --profile extended up -d     # frida, aflpp, tshark, angr
docker compose --profile ida up -d          # IDA Pro (needs IDA_INSTALL_PATH in .env)

# Quick backend-health look — every reachable tool prints "> <tool>: (N tools)"
docker compose logs gateway | tail -40

# Reload gateway after editing configs/catalog.yaml
docker compose restart gateway

# Rebuild a single tool
docker compose up -d --build mcp-<tool>

# Shell into a tool container
docker exec -it security-toolkit-mcp-<tool>-1 bash

# Drive the gateway by hand (streamable HTTP initialize → tools/list)
curl -sD - http://localhost:8811/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
# The response header `mcp-session-id:` is the session — reuse it for subsequent POSTs.
```

Prereqs: workspace dir must exist before `up` — `mkdir -p _workspace` (or whatever `WORKSPACE_PATH` points to in `.env`). Copy `.env.example` → `.env` on first setup.

## Architecture

Three layers, and the boundaries between them matter:

1. **Tool containers** (`tools/<name>/Dockerfile`, service name `mcp-<name>`). Each installs its tool + MCP server. At runtime, the Compose entrypoint is `["python3", "/usr/local/bin/bridge", "<stdio-mcp-cmd>", "<args>..."]`. `bridge` is `bridge/bridge.py` — a ~110-LOC asyncio TCP↔stdio splicer baked into each image at build time via `COPY --from=bridge bridge.py /usr/local/bin/bridge` plus compose's `build.additional_contexts: { bridge: ./bridge }`. It listens on `TCP:4444` inside the container and spawns the real MCP server over stdio on each accepted connection. Per-service extras (volumes, `SYS_PTRACE`, `privileged: true` for Frida, `seccomp:unconfined`, profiles) live on the individual Compose service, independent of the gateway.

   The bridge replaced the upstream `docker-mcp-bridge` Go binary (which was mounted from the `docker/mcp-gateway` image via a Compose `type: image` volume). That mechanism kept breaking when `docker/mcp-gateway:latest` got re-pulled — old containers held a digest that became dangling, surfacing as `[FATAL tini] exec /docker-mcp/misc/docker-mcp-bridge failed: No such file or directory`. Baking our own bridge into each image kills that whole class of failure: there is no runtime image-mount, and no dependency on `docker/mcp-gateway` at all.

2. **Gateway** (custom Python, `gateway/server.py`, service name `gateway`). At startup it opens **one persistent TCP connection per backend** to `mcp-<name>:4444`, runs the MCP `initialize` handshake once, calls `tools/list`, and builds an in-memory `tool_name → backend` registry. `tools/call` requests forward over the persistent connection, so the spawned MCP server process keeps running and any module-level state it sets (jadx `_state["apk_path"]`, gdb session dicts, codeql registered databases, ghidra current project, radare2 opened files) survives across calls. The gateway speaks Streamable-HTTP MCP on `:8811/mcp` (both `/mcp` and `/mcp/` work — Starlette's auto-redirect is suppressed). Backend processes are *shared across LLM clients*, so two simultaneous Claude Code sessions see each other's state — single-operator usage assumed; revisit if multi-tenant becomes a need.

   Why custom and not `docker/mcp-gateway`: the official image opens a fresh socat-stdio session per JSON-RPC request, killing the backend process between calls. That makes interactive backends (debuggers, decompilers, anything with a load/use cycle) non-functional. We previously had a Node custom gateway that worked similarly to this one (commit `914f7f7` deleted it for "official tooling"); this Python rewrite restores that property without putting the docker socket back in the gateway.

3. **Catalog** (`configs/catalog.yaml`). Lists every backend the gateway should serve. The `image:` field is informational — the Compose service is what actually runs. The *entry name* (e.g. `binutils`) is used to build the DNS target `mcp-binutils:4444`, so the Compose service MUST be named `mcp-<entryName>`. Tool-name collisions across backends are resolved via `configs/tools.yaml` (per-server whitelist; backends not mentioned are unfiltered, first-seen-wins for any leftover collisions with a warning logged).

Key invariants to preserve when making changes:
- **Service name = DNS name**: the gateway hardcodes `mcp-<catalogEntry>:4444`. Renaming a service without updating the catalog (or vice versa) silently breaks that backend. Keep the three in lockstep: catalog entry name, Compose service name (`mcp-<name>`), and the `SERVERS=…` env var on the gateway service.
- **Labels**: every tool service carries `docker-mcp=true`, `docker-mcp-tool-type=mcp`, `docker-mcp-name=<name>`, `docker-mcp-transport=stdio`. The `x-mcp-labels` YAML anchor + per-service `docker-mcp-name` override provides this. The labels are what Docker-ecosystem tooling uses to find our containers.
- **Compose version**: `build.additional_contexts` (used to source `bridge.py` from `./bridge` into each tool image) requires Compose v2.17+ with BuildKit. That's standard on Docker 23.0+.
- **No docker socket anywhere**: neither tool containers nor the gateway need `/var/run/docker.sock`. Backend reachability is purely TCP over the Compose network.
- **Stateful backends rely on a single persistent connection**. If the gateway loses a backend connection (container restart, network blip), it doesn't currently auto-reconnect — restart the gateway (`docker compose restart gateway`) to recover. Backend state is lost in that case.

## Adding a new tool backend

1. Create `tools/<name>/Dockerfile`. Base on `ubuntu:24.04`, install the tool + its MCP server. Add `COPY --from=bridge bridge.py /usr/local/bin/bridge` near the end (before `WORKDIR /work`). Make sure `python3` is in the image (it almost always is for MCP servers; if not, add `python3-minimal`). End with `CMD ["sleep", "infinity"]` (fallback; real entrypoint comes from Compose).
2. Add a `mcp-<name>` service to `docker-compose.yml`:
   ```yaml
   mcp-<name>:
     build:
       context: ./tools/<name>
       additional_contexts:
         bridge: ./bridge
     entrypoint: ["python3", "/usr/local/bin/bridge", "<stdio-cmd>", "<args>..."]
     volumes: [workspace:/work]
     labels:
       <<: *mcp-labels
       docker-mcp-name: <name>
     networks: [mcp-net]
     init: true
     restart: unless-stopped
   ```
   Use `profiles: [extended]` for opt-in tools.
3. Add an entry in `configs/catalog.yaml` under `registry:`. Minimum fields: `title`, `type: server`, `image`, `description`. The `image:` is informational; the Compose service is what runs.
4. Append `<name>` to the `SERVERS=…` env on the gateway service.
5. `docker compose up -d --build mcp-<name> && docker compose restart gateway`.
6. Verify with `docker compose logs gateway | tail -40` (look for `> <name>: (N tools)`).

Custom FastMCP servers (`tools/binutils/binutils_mcp_server.py`, `tools/frida/frida_mcp_server.py`, `tools/tshark/tshark_mcp_server.py`) share a convention: paths are resolved relative to `/work` with traversal rejection (see `_resolve()` in binutils). Follow that pattern when adding custom servers so user-supplied paths can't escape the workspace.

## Things that trip people up

- **Changing `configs/catalog.yaml`** needs only `docker compose restart gateway` — the catalog is bind-mounted read-only at runtime. Changing the `SERVERS=…` env on the gateway service needs a full recreate (`docker compose up -d --force-recreate gateway`).
- **`_workspace/` ownership**: Compose bind-mounts it with the UID/GID of the first container that touches it. If the dir is owned by root after the first `up`, you can't write to it from the host — create files from inside a tool container (`docker exec mcp-binutils cp /bin/ls /work/sample`) or chown on the host.
- **IDA Pro**: container starts fine without the ida-mcp binary, but the bridge will fail on first client connection. After `docker compose --profile ida up -d mcp-ida-pro`, run `docker compose exec mcp-ida-pro /usr/local/bin/build-ida-mcp.sh` once, then restart that service.
- **Upstream MCP servers sometimes default to SSE/HTTP, not stdio**. `codeql-mcp`'s `server.py` hardcodes `mcp.run(host=..., port=...)` which is SSE; the codeql Dockerfile `sed`s that to plain `mcp.run()` *and* strips `version=` / `enable_sse=` from the `FastMCP(...)` call (both were removed upstream). If you add a new upstream server and `docker compose logs mcp-<name>` shows HTTP listener startup, it needs a similar patch.
- **GDB backend swapped from Rust to Python**. Originally used `pansila/mcp_server_gdb` (Rust), which had a strict init-handshake state machine that rejected `tools/list` arriving before it finished processing `notifications/initialized` — docker/mcp-gateway pipelines those messages with no pause, so the backend never exposed its tools through the gateway. Replaced with [`Ipiano/gdb-mcp`](https://github.com/Ipiano/gdb-mcp) (Python, official MCP SDK stdio handshake, 22 tools). Invocation changed from `/opt/mcp_server_gdb/target/release/mcp-server-gdb` to `python3 -m gdb_mcp`.
- **Semgrep backend is a third-party wrapper**. The official `semgrep/mcp` package (`semgrep-mcp` on PyPI) was deprecated upstream — recent releases publish only a `deprecation_notice` stub. Its replacement — the `semgrep mcp` subcommand inside the main semgrep CLI — is gated behind Semgrep Pro (proprietary engine). We use [`Szowesgad/mcp-server-semgrep`](https://github.com/Szowesgad/mcp-server-semgrep) (Node, shells out to OSS `semgrep` CLI). The published npm tarball @1.0.0 is broken (`@modelcontextprotocol/sdk` is in devDependencies, so `npm install -g` ships an unresolvable import), so the Dockerfile clones the repo and runs `npm install && npm run build` instead. Invocation: `node /opt/mcp-server-semgrep/build/index.js`.
- **JADX backend is a custom FastMCP wrapper, not an upstream MCP**. The upstream options were: (a) [`Qtty/jadx-mcp-server`](https://github.com/Qtty/jadx-mcp-server) — Spring-AI Java app, no published releases, needs a ~10-min Maven build every clean build; (b) zinja-coder's + mobilehackinglab's — require a running jadx-gui instance (not headless-friendly). Neither fits the scaffolding. Instead, `tools/jadx/jadx_mcp_server.py` is a FastMCP server (same pattern as `binutils_mcp_server.py`) that shells to the pre-built JADX CLI (from `skylot/jadx` releases, bundled under `tools/jadx/vendor/jadx.zip`) for Java decompilation + resources + manifest, and to `baksmali.jar` (bundled) for smali output. It exposes the same 14-tool surface as Qtty (`load_apk`, `get_all_classes`, `get_class_source`, `get_android_manifest`, `get_exported_components`, `get_smali_of_class`, etc.). Build is ~1 min (no Maven). To refresh the vendored binaries, re-download them into `tools/jadx/vendor/` and rebuild — `jadx_mcp_server.py` is version-agnostic. Invocation: `python3 /app/jadx_mcp_server.py`.
- **Tool names are NOT prefixed**. The gateway exposes each backend's tools under their original names. Name collisions across backends are resolved via `configs/tools.yaml`: per-server whitelist, only listed tools are exposed; servers not mentioned stay unfiltered, with a "first seen wins + warning logged" fallback for any leftover collisions. Currently resolves `decompile_function/rename_function/set_comment/set_function_prototype` → ghidra, and `list_exports/list_imports` → radare2 (dropping frida + ghidra duplicates). Changes to that file need `docker compose restart gateway`; changes to `SERVERS=…` on the gateway service need `--force-recreate`.
- **Bridge updates**: `bridge/bridge.py` is baked into each tool image at build time. After editing it, rebuild every affected tool image (`docker compose build` rebuilds all). Cache stays valid for tool-specific COPYs because the bridge layer is intentionally placed last in each Dockerfile.
