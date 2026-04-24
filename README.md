# Security Analysis MCP Toolkit

A Dockerized scaffold that fronts every major security-analysis tool behind a **single MCP endpoint**. The gateway is the official [`docker/mcp-gateway`](https://github.com/docker/mcp-gateway) image in *static mode* — every tool is a long-lived Compose service, and the gateway talks to it via TCP over the Compose network (no per-session `docker exec`, no Docker-daemon round-trips).

```
┌─────────────────────────────────────────────────────────────────┐
│  LLM Client (Claude / Copilot / Cursor)                         │
│  connects to http://localhost:8811/mcp                          │
└────────────────────────┬────────────────────────────────────────┘
                         │  MCP Streamable HTTP
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│  docker/mcp-gateway  :8811   (--static --catalog=catalog.yaml)  │
└─┬────────┬────────┬────────┬────────┬────────┬────────┬─────────┘
  │        │        │        │        │        │        │
  │      socat STDIO ⇄ TCP:mcp-<tool>:4444  (on the mcp-net)      │
  ▼        ▼        ▼        ▼        ▼        ▼        ▼
mcp-codeql  mcp-ghidra  mcp-gdb  mcp-lldb  …  mcp-binutils
 │           │           │        │               │
 └─ docker-mcp-bridge :4444 (from docker/mcp-gateway image)
    spawns the real MCP server over stdio per session
                    ↕  shared volume: /work  ↕
          (your binaries, source code, firmware go here)
```

Each tool container's entrypoint is `docker-mcp-bridge`, a tiny Go binary from the gateway image mounted at `/docker-mcp/misc/docker-mcp-bridge` via a Compose image-backed volume. It listens on `:4444` and spawns the real stdio MCP server once per client session. The gateway connects with `socat STDIO TCP:mcp-<tool>:4444`.

---

## Tools

| # | Category | Tool | Upstream MCP Server | Notes |
|---|---|---|---|---|
| 1 | Static Analysis | **CodeQL** | [JordyZomer/codeql-mcp](https://github.com/JordyZomer/codeql-mcp) | Includes CodeQL CLI |
| 2 | Static Analysis | **Semgrep** | [Szowesgad/mcp-server-semgrep](https://github.com/Szowesgad/mcp-server-semgrep) | Third-party wrapper around the OSS `semgrep` CLI (the official `semgrep/mcp` package was deprecated, and `semgrep mcp` is Pro-only) |
| 3 | Reverse Engineering | **Ghidra** | [clearbluejar/pyghidra-mcp](https://github.com/clearbluejar/pyghidra-mcp) | Fully headless via pyghidra/JPype |
| 4 | Reverse Engineering | **IDA Pro** | [blacktop/ida-mcp-rs](https://github.com/blacktop/ida-mcp-rs) | Opt-in `--profile ida`, requires license |
| 5 | Reverse Engineering | **Radare2** | [radareorg/radare2-mcp](https://github.com/radareorg/radare2-mcp) | Via `r2pm -r r2mcp` |
| 6 | Reverse Engineering | **angr** | [karimodm/angrMCP](https://github.com/karimodm/angrMCP) | Symbolic execution, opt-in `--profile extended` |
| 7 | Debugger | **GDB** | [Ipiano/gdb-mcp](https://github.com/Ipiano/gdb-mcp) | Python (MCP SDK), 22 tools — sessions, threads/frames, breakpoints, stepping, registers, memory |
| 8 | Debugger | **LLDB** | [stass/lldb-mcp](https://github.com/stass/lldb-mcp) | Python server, pip: lldb-mcp-server |
| 9 | Dynamic Analysis | **Frida** | Custom FastMCP | frida-tools wrapper, opt-in `--profile extended` |
| 10 | Dynamic Analysis | **tshark** | Custom FastMCP | Wireshark CLI wrapper, opt-in `--profile extended` |
| 11 | Fuzzing | **AFL++** | [kevin-valerio/aflpp-mcp](https://github.com/kevin-valerio/aflpp-mcp) | Includes AFL++ from source, opt-in `--profile extended` |
| 12 | Utilities | **Binutils/checksec** | Custom FastMCP | readelf, objdump, checksec, nm, strings, ldd, size |

---

## Prerequisites

- **Docker Engine** 24+ and **Docker Compose** v2.34+ (required for `type: image` volumes)
- ~8 GB disk for default core tools; ~20 GB if building all profiles
- *(IDA Pro profile)* A licensed IDA Pro installation on the host

---

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/stdnoerr/LLM-VR-Scaffold.git
cd LLM-VR-Scaffold

# 2. Create environment config
cp .env.example .env
# Edit .env if you want a custom WORKSPACE_PATH

# 3. Create the workspace directory
mkdir -p _workspace
# Drop your target binaries, firmware, or source trees here

# 4. Build and start the core tools
docker compose up -d --build

# 5. Check the gateway has picked up the tool backends
docker compose logs gateway | tail -30
```

The MCP gateway is now available at **`http://localhost:8811/mcp`**.

---

## Using Profiles

Docker Compose profiles let you opt in to additional heavier tools:

```bash
# Extended tools: frida, aflpp, tshark, angr
docker compose --profile extended up -d

# IDA Pro (requires IDA_INSTALL_PATH in .env)
docker compose --profile ida up -d

# All tools at once
docker compose --profile extended --profile ida up -d

# Tear everything down
docker compose --profile extended --profile ida down
```

---

## Connecting LLM Clients

All clients point to the same gateway URL: `http://localhost:8811/mcp`

### Claude Desktop

Copy `configs/claude_desktop_config.json` into your Claude Desktop config:

```bash
# macOS
cp configs/claude_desktop_config.json \
   ~/Library/Application\ Support/Claude/claude_desktop_config.json

# Linux
cp configs/claude_desktop_config.json \
   ~/.config/Claude/claude_desktop_config.json

# Windows (PowerShell)
Copy-Item configs\claude_desktop_config.json `
  "$env:APPDATA\Claude\claude_desktop_config.json"
```

Or merge the `mcpServers` key into your existing config:

```json
{
  "mcpServers": {
    "security-toolkit": {
      "type": "streamable-http",
      "url": "http://localhost:8811/mcp"
    }
  }
}
```

### Claude Code

Claude Code reads MCP servers from a project-level `.mcp.json` file (committed alongside your code) or from your user-level `~/.claude.json`.

**Option 1 — project-level (recommended for per-repo use):**

```bash
# Copy into the root of the repo you are analysing
cp configs/claude_code_config.json /path/to/your/project/.mcp.json
```

**Option 2 — user-level (available in every Claude Code session):**

```bash
# Merge into ~/.claude.json (create the file if it doesn't exist)
cp configs/claude_code_config.json ~/.claude.json
```

Or add it via the Claude Code CLI:

```bash
claude mcp add --transport http security-toolkit http://localhost:8811/mcp
```

Streamable-HTTP clients (Claude Desktop, Cursor) should use the same URL with `"type": "streamable-http"` — this is the newer MCP transport the gateway serves natively.

The config content (`configs/claude_code_config.json`):

```json
{
  "mcpServers": {
    "security-toolkit": {
      "type": "http",
      "url": "http://localhost:8811/mcp"
    }
  }
}
```

### GitHub Copilot CLI / VS Code

Copy or merge `configs/copilot_config.json` into your VS Code settings
(`settings.json`) or the Copilot CLI config:

```json
{
  "mcp": {
    "servers": {
      "security-toolkit": {
        "type": "http",
        "url": "http://localhost:8811/mcp"
      }
    }
  }
}
```

### Cursor

Copy or merge `configs/cursor_config.json` into Cursor's MCP settings
(`~/.cursor/mcp.json` or via **Settings → MCP**):

```json
{
  "mcpServers": {
    "security-toolkit": {
      "type": "streamable-http",
      "url": "http://localhost:8811/mcp"
    }
  }
}
```

---

## Checking the Gateway

`docker/mcp-gateway` prints one line per backend at startup. To see what's connected:

```bash
docker compose logs gateway | tail -40
```

You'll see `> <tool>: (N tools)` for every reachable backend and `Can't start <tool>: ...` for any backend whose service isn't running (e.g. extended/ida profiles not active). That's expected — the gateway keeps serving the backends that did come up.

---

## IDA Pro Setup

IDA Pro requires a manual build step after first startup because `ida-mcp-rs` must link against your licensed `idalib`:

```bash
# 1. Point IDA_INSTALL_PATH at your host IDA Pro directory in .env
echo 'IDA_INSTALL_PATH=/path/to/your/ida-pro' >> .env

# 2. Start the IDA Pro service (still a sibling of the gateway)
docker compose --profile ida up -d mcp-ida-pro

# 3. Compile ida-mcp-rs inside the running container
docker compose exec mcp-ida-pro /usr/local/bin/build-ida-mcp.sh

# 4. Restart so the bridge picks up the new binary
docker compose restart mcp-ida-pro gateway
```

The compiled binary lives inside the container's writable layer; you only need to repeat step 3 after rebuilding the image.

---

## Adding Your Own Tools

1. **Create a tool directory** under `tools/`:
   ```
   tools/my-tool/
   ├── Dockerfile
   └── my_tool_mcp_server.py   # if custom
   ```

2. **Write the Dockerfile** (base: `ubuntu:24.04`). Install your tool plus its MCP server and keep `CMD ["sleep", "infinity"]` as a fallback — the real entrypoint is supplied by Compose.

3. **Add the service** to `docker-compose.yml`. Every tool follows the same template:
   ```yaml
   mcp-my-tool:
     build: ./tools/my-tool
     entrypoint: ["/docker-mcp/misc/docker-mcp-bridge", "python3", "/app/my_tool_mcp_server.py"]
     volumes:
       - workspace:/work
       - *bridge-volume
     labels:
       <<: *mcp-labels
       docker-mcp-name: my-tool
     networks:
       - mcp-net
     init: true
     restart: unless-stopped
   ```
   The gateway connects to `mcp-my-tool:4444` over the Compose network — the service name is the DNS name.

4. **Add an entry** in `configs/catalog.yaml`:
   ```yaml
   my-tool:
     title: My Tool
     type: server
     image: security-toolkit/my-tool:local
     description: What my tool does
   ```
   In static mode the `image:` field is informational; the actual container is the Compose service.

5. **Enable the server** by adding `my-tool` to the `--servers=…` list in the `gateway` service's `command:`.

6. **Rebuild + restart**:
   ```bash
   docker compose up -d --build mcp-my-tool
   docker compose restart gateway
   ```

---

## Directory Structure

```
.
├── docker-compose.yml          # Gateway + one mcp-<tool> service per backend
├── .env.example                # Environment variable template
├── configs/
│   ├── catalog.yaml            # Custom catalog consumed by docker/mcp-gateway
│   ├── claude_desktop_config.json
│   ├── claude_code_config.json
│   ├── copilot_config.json
│   └── cursor_config.json
├── tools/
│   ├── codeql/Dockerfile
│   ├── semgrep/Dockerfile
│   ├── ghidra/Dockerfile
│   ├── ida-pro/Dockerfile
│   ├── radare2/Dockerfile
│   ├── angr/Dockerfile
│   ├── gdb/Dockerfile
│   ├── lldb/Dockerfile
│   ├── frida/
│   │   ├── Dockerfile
│   │   └── frida_mcp_server.py
│   ├── aflpp/Dockerfile
│   ├── tshark/
│   │   ├── Dockerfile
│   │   └── tshark_mcp_server.py
│   └── binutils/
│       ├── Dockerfile
│       └── binutils_mcp_server.py
└── README.md
```

---

## Troubleshooting

### Gateway logs `Can't start <tool>: failed to connect: calling "initialize": EOF`

The gateway couldn't reach the backend on `mcp-<tool>:4444`. Either the service isn't running (common for `extended`/`ida` profiles), or the MCP server inside the container is crashing. Check the tool's own logs:

```bash
docker compose logs mcp-<tool>
```

### `Image mount is an experimental feature`

This is a harmless warning from Docker Compose when it mounts the gateway image into each tool container via `type: image`. Requires Compose v2.34+.

### Workspace files not visible inside containers

`WORKSPACE_PATH` in `.env` must point to an existing directory:

```bash
mkdir -p _workspace          # or set WORKSPACE_PATH to your actual target dir
docker compose down -v && docker compose up -d
```

(The `-v` drops the bind-mount mapping; otherwise Compose may reuse a stale definition.)

### GDB / LLDB fail to attach

These debuggers require `SYS_PTRACE` and `seccomp:unconfined`, already set on `mcp-gdb` and `mcp-lldb`. If attachment still fails, verify your Docker daemon's default seccomp profile allows ptrace:

```bash
docker info | grep -A5 "Security Options"
```

### Build takes too long (GDB, AFL++, IDA Pro)

These images compile from source (Rust / C). Builds are cached in Docker's layer cache, so subsequent `up -d` commands are fast.


---

## Security Considerations

- **Container isolation**: each tool runs in its own container with minimal filesystem access. Only `/work` and tool-specific volumes are shared.
- **No Docker socket in tool containers**: unlike the previous custom gateway, only the `docker/mcp-gateway` service ever needs Docker socket access — and in static mode even it doesn't require one for normal operation (it only runs `socat` against a network address). The tool containers don't touch the daemon at all.
- **Privileged containers**: `mcp-frida` runs with `privileged: true` for process instrumentation. Do not expose its port outside `mcp-net`.
- **Debugger capabilities**: `mcp-gdb` and `mcp-lldb` have `SYS_PTRACE` and `seccomp:unconfined`. Restrict network egress if analyzing untrusted binaries.
- **IDA Pro**: the IDA Pro container mounts your host IDA installation read-only. Never share the container with untrusted parties.
- **Workspace volume**: everything under `_workspace/` (or `WORKSPACE_PATH`) is visible to every tool. Don't stash credentials there.
- **Localhost-only gateway**: the gateway listens on `0.0.0.0:8811` inside its container and is published to `127.0.0.1:8811` on the host by default. If you change the publish address, also set `MCP_GATEWAY_AUTH_TOKEN` in the gateway service environment to require a bearer token.