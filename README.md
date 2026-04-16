# Security Analysis MCP Toolkit

A production-ready, Dockerized scaffold that connects every major security analysis tool to any MCP-compatible LLM client (Claude Desktop, GitHub Copilot, Cursor) through a **single HTTP endpoint**.

```
┌─────────────────────────────────────────────────────────────────┐
│  LLM Client (Claude / Copilot / Cursor)                        │
│  connects to http://localhost:8000/mcp                          │
└────────────────────────┬────────────────────────────────────────┘
                         │  MCP Streamable HTTP
                         ▼
┌─────────────────────────────────────────────────────────────────┐
│  MCP Gateway  :8000                                             │
│  Aggregates all backends. Prefixes tools: codeql__*, gdb__*, …  │
└──┬──────┬──────┬──────┬──────┬──────┬──────┬──────┬────────────┘
   │      │      │      │      │      │      │      │
   │ stdio (docker exec -i)                         │ docker run -i
   ▼      ▼      ▼      ▼      ▼      ▼      ▼      ▼
codeql  ghidra  gdb   lldb  radare2 binutils …   semgrep
                                                 (spawned fresh
                                                  per session)
                    ↕  shared volume: /work  ↕
          (your binaries, source code, firmware go here)
```

Each tool runs in its own container with its own MCP server. The gateway connects to each via `docker exec -i` (stdio transport) and exposes everything as one aggregated HTTP endpoint.

---

## Tools

| # | Category | Tool | Upstream MCP Server | Notes |
|---|---|---|---|---|
| 1 | Static Analysis | **CodeQL** | [JordyZomer/codeql-mcp](https://github.com/JordyZomer/codeql-mcp) | Includes CodeQL CLI |
| 2 | Static Analysis | **Semgrep** | [ghcr.io/semgrep/mcp](https://github.com/semgrep/mcp) | Official image, spawned per session |
| 3 | Reverse Engineering | **Ghidra** | [clearbluejar/pyghidra-mcp](https://github.com/clearbluejar/pyghidra-mcp) | Fully headless via pyghidra/JPype |
| 4 | Reverse Engineering | **IDA Pro** | [blacktop/ida-mcp-rs](https://github.com/blacktop/ida-mcp-rs) | Opt-in `--profile ida`, requires license |
| 5 | Reverse Engineering | **Radare2** | [radareorg/radare2-mcp](https://github.com/radareorg/radare2-mcp) | Via `r2pm -r r2mcp` |
| 6 | Reverse Engineering | **angr** | [karimodm/angrMCP](https://github.com/karimodm/angrMCP) | Symbolic execution, opt-in `--profile extended` |
| 7 | Debugger | **GDB** | [pansila/mcp_server_gdb](https://github.com/pansila/mcp_server_gdb) | Rust server, gdb + gdb-multiarch |
| 8 | Debugger | **LLDB** | [stass/lldb-mcp](https://github.com/stass/lldb-mcp) | Python server, pip: lldb-mcp-server |
| 9 | Dynamic Analysis | **Frida** | Custom FastMCP | frida-tools wrapper, opt-in `--profile extended` |
| 10 | Dynamic Analysis | **tshark** | Custom FastMCP | Wireshark CLI wrapper, opt-in `--profile extended` |
| 11 | Fuzzing | **AFL++** | [kevin-valerio/aflpp-mcp](https://github.com/kevin-valerio/aflpp-mcp) | Includes AFL++ from source, opt-in `--profile extended` |
| 12 | Utilities | **Binutils/checksec** | Custom FastMCP | readelf, objdump, checksec, nm, strings, ldd, size |

---

## Prerequisites

- **Docker** 24+ and **Docker Compose** v2 (`docker compose`)
- ~8 GB disk for default core tools; ~20 GB if building all profiles
- *(Extended profile)* No additional requirements beyond disk space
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

# 5. Verify everything is healthy
curl http://localhost:8000/health
```

The MCP gateway is now available at **`http://localhost:8000/mcp`**.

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

All clients point to the same gateway URL: `http://localhost:8000/mcp`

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
      "url": "http://localhost:8000/mcp"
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
claude mcp add --transport http security-toolkit http://localhost:8000/mcp
```

The config content (`configs/claude_code_config.json`):

```json
{
  "mcpServers": {
    "security-toolkit": {
      "type": "http",
      "url": "http://localhost:8000/mcp"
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
        "url": "http://localhost:8000/mcp"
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
      "url": "http://localhost:8000/mcp"
    }
  }
}
```

---

## Tool Naming

All backend tools are prefixed with their backend name to avoid collisions:

```
codeql__run_query
ghidra__decompile_function
gdb__set_breakpoint
gdb__backtrace
binutils__checksec
binutils__readelf
frida__attach_and_run_script
...
```

Use the special `list_backends` tool to see which backends are connected and how many tools each exposes:

```
list_backends → { "codeql": { "status": "connected", "toolCount": 5 }, ... }
```

---

## IDA Pro Setup

IDA Pro is the only tool that requires additional manual steps after container startup:

```bash
# 1. Set IDA_INSTALL_PATH in your .env
echo 'IDA_INSTALL_PATH=/path/to/your/ida-pro' >> .env

# 2. Start the IDA Pro container
docker compose --profile ida up -d ida-pro

# 3. Build the ida-mcp-rs binary inside the container
#    (this compiles against the mounted idalib)
docker exec security-toolkit-ida-pro-1 /usr/local/bin/build-ida-mcp.sh

# 4. Restart the gateway to pick up the new backend
docker compose restart gateway
```

The compiled binary is cached inside the container; you only need to rebuild if you update the container image.

---

## Adding Your Own Tools

1. **Create a tool directory** under `tools/`:
   ```
   tools/my-tool/
   ├── Dockerfile
   └── my_tool_mcp_server.py   # if custom
   ```

2. **Write the Dockerfile** (base: `ubuntu:24.04`). The container should install your tool plus its MCP server and use `CMD ["sleep", "infinity"]`.

3. **Add the service** to `docker-compose.yml`:
   ```yaml
   my-tool:
     build: ./tools/my-tool
     volumes:
       - workspace:/work
     networks:
       - mcp-net
   ```

4. **Register the backend** in `gateway/config.json`:
   ```json
   "my-tool": {
     "transport": "stdio",
     "command": "docker",
     "args": ["exec", "-i", "security-toolkit-my-tool-1",
              "python3", "/app/my_tool_mcp_server.py"]
   }
   ```

5. **Restart the gateway**:
   ```bash
   docker compose restart gateway
   ```

---

## Directory Structure

```
.
├── docker-compose.yml          # All services, profiles, volumes, network
├── .env.example                # Environment variable template
├── gateway/
│   ├── Dockerfile              # Node.js + Docker CLI
│   ├── package.json
│   ├── server.js               # Streamable HTTP MCP gateway
│   └── config.json             # Backend transport configuration
├── tools/
│   ├── codeql/Dockerfile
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
├── configs/
│   ├── claude_desktop_config.json
│   ├── copilot_config.json
│   └── cursor_config.json
└── README.md
```

---

## Troubleshooting

### Gateway shows backends as `error`

The gateway tries to connect to every configured backend. If a container isn't running (e.g. because its profile isn't active), the backend shows as `error` — this is expected. Start the profile to activate it:

```bash
docker compose --profile extended up -d
docker compose restart gateway
```

### `docker exec` permission denied on the Docker socket

Ensure the gateway container can access `/var/run/docker.sock`:

```bash
# Check socket permissions on the host
ls -la /var/run/docker.sock

# If needed, add your user to the docker group
sudo usermod -aG docker $USER
```

### Workspace files not visible inside containers

Check that `WORKSPACE_PATH` in your `.env` points to an existing directory:

```bash
mkdir -p _workspace          # or set WORKSPACE_PATH to your actual target dir
docker compose down && docker compose up -d
```

### Semgrep container fails to start

The official `ghcr.io/semgrep/mcp` image may not include `/bin/sh`. If this happens, remove the `semgrep` service from `docker-compose.yml` — the gateway spawns a fresh `docker run` container for each Semgrep session anyway.

### GDB / LLDB fail to attach

These debuggers require `SYS_PTRACE` and `seccomp:unconfined`, which are already set in `docker-compose.yml`. If they still fail, verify your Docker daemon's default seccomp profile allows ptrace:

```bash
docker info | grep "Security Options"
```

### Build takes too long (GDB, AFL++, IDA Pro)

These images compile from source (Rust / C). Builds are cached in Docker layer cache. After the initial build, subsequent `up -d` commands are fast.

---

## Security Considerations

- **Container isolation**: each tool runs in its own container with minimal filesystem access. Only `/work` and tool-specific volumes are shared.
- **Docker socket**: the gateway mounts `/var/run/docker.sock` to execute `docker exec`. This gives the gateway (and anything that can call it) equivalent root access on the host Docker daemon. Ensure the MCP endpoint is only reachable from trusted clients.
- **Privileged containers**: the Frida container runs with `privileged: true` for process instrumentation. Do not expose its MCP server directly outside the `mcp-net` network.
- **Debugger capabilities**: GDB and LLDB containers have `SYS_PTRACE` and `seccomp:unconfined`. Restrict Docker network egress if analyzing untrusted binaries.
- **IDA Pro**: the IDA Pro container mounts your host IDA installation read-only. Never share the container with untrusted parties.
- **Workspace volume**: everything placed in `_workspace/` (or `WORKSPACE_PATH`) is visible to all containers. Avoid storing credentials or sensitive data there.