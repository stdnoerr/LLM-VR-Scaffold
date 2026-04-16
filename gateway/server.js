/**
 * MCP Security Toolkit Gateway
 * ==============================
 *
 * Architecture:
 *   LLM Client (Claude / Copilot / Cursor)
 *     │  HTTP POST/GET  (MCP Streamable HTTP transport)
 *     ▼
 *   This Gateway  ← listens on :8000/mcp
 *     │  stdio via `docker exec -i <container> <mcp-server-cmd>`
 *     ▼
 *   Tool Containers  (codeql, ghidra, gdb, lldb, binutils, …)
 *
 * Every security tool runs in its own Docker container with its own MCP server.
 * The gateway connects to each via StdioClientTransport (docker exec -i), then
 * aggregates all discovered tools under a single Streamable HTTP endpoint.
 *
 * Tool names are prefixed with the backend name to avoid collisions:
 *   codeql__run_query,  gdb__set_breakpoint,  ghidra__decompile, …
 *
 * Backends that are not running (e.g. extended/ida profile) are logged as
 * errors but do NOT prevent the gateway from starting.
 */

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StreamableHTTPServerTransport } from "@modelcontextprotocol/sdk/server/streamableHttp.js";
import { Client } from "@modelcontextprotocol/sdk/client/index.js";
import { StdioClientTransport } from "@modelcontextprotocol/sdk/client/stdio.js";
import {
  ListToolsRequestSchema,
  CallToolRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { randomUUID } from "node:crypto";

// ─────────────────────────────────────────────────────────────────────────────
// Configuration
// ─────────────────────────────────────────────────────────────────────────────

const config = JSON.parse(readFileSync("/app/config.json", "utf-8"));

/**
 * toolRegistry maps  "backend__originalToolName"
 *   → { client, originalName, description, inputSchema }
 *
 * Populated at startup by querying each backend's tools/list.
 */
const toolRegistry = new Map();

/**
 * backendStatus maps  backendName → { status, toolCount?, error? }
 * Used by the list_backends meta-tool.
 */
const backendStatus = new Map();

// ─────────────────────────────────────────────────────────────────────────────
// Backend Connection
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Connect to a single backend MCP server via stdio (docker exec -i).
 *
 * The config.json entry looks like:
 *   { "transport": "stdio", "command": "docker", "args": ["exec", "-i", "<container>", "<cmd>"] }
 *
 * On success, all tools exposed by the backend are registered in toolRegistry
 * with a "<backendName>__" prefix.
 */
async function connectBackend(name, cfg) {
  try {
    console.log(`[${name}] Connecting — ${cfg.command} ${cfg.args.join(" ")}`);

    const transport = new StdioClientTransport({
      command: cfg.command,
      args: cfg.args || [],
      env: { ...process.env, ...(cfg.env || {}) },
    });

    const client = new Client(
      { name: `gateway->${name}`, version: "1.0.0" },
      { capabilities: { tools: {} } }
    );

    await client.connect(transport);

    // Discover every tool this backend exposes
    const { tools } = await client.listTools();
    for (const tool of tools) {
      toolRegistry.set(`${name}__${tool.name}`, {
        client,
        originalName: tool.name,
        description: tool.description ?? "",
        inputSchema: tool.inputSchema ?? { type: "object", properties: {} },
      });
    }

    backendStatus.set(name, { status: "connected", toolCount: tools.length });
    console.log(`[${name}] ✓  ${tools.length} tools registered`);
  } catch (err) {
    // Non-fatal: the gateway continues running without this backend.
    // This is expected when extended/ida profiles are not active.
    backendStatus.set(name, { status: "error", error: err instanceof Error ? err.message : String(err) });
    console.warn(`[${name}] ✗  ${err instanceof Error ? err.message : String(err)}`);
  }
}

/**
 * Initialise all configured backends.
 * Backends are connected sequentially to avoid flooding Docker with concurrent
 * exec requests during startup.
 */
async function initBackends() {
  console.log("╔══════════════════════════════════════════════════╗");
  console.log("║   MCP Security Toolkit Gateway — Initialising    ║");
  console.log("╚══════════════════════════════════════════════════╝\n");

  for (const [name, cfg] of Object.entries(config.backends)) {
    await connectBackend(name, cfg);
  }

  // Summary table
  console.log("\n┌─ Backend Status ─────────────────────────────────────");
  for (const [name, s] of backendStatus) {
    const icon = s.status === "connected" ? "✓" : "✗";
    const detail =
      s.status === "connected" ? `${s.toolCount} tools` : s.error;
    console.log(`│  ${icon}  ${name.padEnd(22)} ${detail}`);
  }
  console.log("└──────────────────────────────────────────────────────");
  console.log(`\nTotal tools registered: ${toolRegistry.size}\n`);
}

// ─────────────────────────────────────────────────────────────────────────────
// MCP Server Factory
// ─────────────────────────────────────────────────────────────────────────────

/**
 * Create an MCP Server instance that proxies to all backend tools.
 *
 * A new instance is created per HTTP session so each client gets an isolated
 * request context, while backend clients (and their stdio processes) are
 * shared across sessions.
 */
function createGatewayServer() {
  const server = new Server(
    { name: "security-toolkit-gateway", version: "1.0.0" },
    { capabilities: { tools: {} } }
  );

  // ── tools/list ────────────────────────────────────────────────────────────
  // Returns the meta list_backends tool plus every tool from every backend.
  server.setRequestHandler(ListToolsRequestSchema, async () => {
    const tools = [
      // Meta-tool: inspect backend health
      {
        name: "list_backends",
        description:
          "List all configured security tool backends and their connection status. " +
          "Shows which backends are online and how many tools each exposes.",
        inputSchema: { type: "object", properties: {} },
      },
    ];

    for (const [prefixedName, entry] of toolRegistry) {
      const backendName = prefixedName.split("__")[0];
      tools.push({
        name: prefixedName,
        description: `[${backendName}] ${entry.description}`.trim(),
        inputSchema: entry.inputSchema,
      });
    }

    return { tools };
  });

  // ── tools/call ────────────────────────────────────────────────────────────
  // Routes the call to the correct backend client by looking up the prefixed
  // tool name in toolRegistry.
  server.setRequestHandler(CallToolRequestSchema, async (request) => {
    const { name, arguments: args } = request.params;

    // ── Meta-tool ────────────────────────────────────────────────────────
    if (name === "list_backends") {
      const report = {};
      for (const [backendName, s] of backendStatus) {
        report[backendName] = s;
      }
      return {
        content: [{ type: "text", text: JSON.stringify(report, null, 2) }],
      };
    }

    // ── Proxy to backend ─────────────────────────────────────────────────
    const entry = toolRegistry.get(name);
    if (!entry) {
      return {
        content: [
          {
            type: "text",
            text:
              `Unknown tool: "${name}". ` +
              `Call list_backends to see what is available.`,
          },
        ],
        isError: true,
      };
    }

    try {
      return await entry.client.callTool({
        name: entry.originalName,
        arguments: args ?? {},
      });
    } catch (err) {
      return {
        content: [
          { type: "text", text: `Error calling ${name}: ${err instanceof Error ? err.message : String(err)}` },
        ],
        isError: true,
      };
    }
  });

  return server;
}

// ─────────────────────────────────────────────────────────────────────────────
// HTTP Server (Streamable HTTP transport)
// ─────────────────────────────────────────────────────────────────────────────

// Active sessions: sessionId → StreamableHTTPServerTransport
// Allows multiple LLM clients to connect concurrently.
const sessions = new Map();

const httpServer = createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost");

  // ── Health check ──────────────────────────────────────────────────────────
  if (url.pathname === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(
      JSON.stringify({
        status: "ok",
        backends: backendStatus.size,
        connectedBackends: [...backendStatus.values()].filter(
          (s) => s.status === "connected"
        ).length,
        tools: toolRegistry.size,
      })
    );
    return;
  }

  // ── MCP Streamable HTTP ───────────────────────────────────────────────────
  if (url.pathname !== "/mcp" && !url.pathname.startsWith("/mcp/")) {
    res.writeHead(404);
    res.end("Not found. MCP endpoint: /mcp  Health endpoint: /health");
    return;
  }

  try {
    // Re-use an existing session transport if the client sends a session ID
    const sessionIdHeader = req.headers["mcp-session-id"];
    const sessionId = Array.isArray(sessionIdHeader) ? sessionIdHeader[0] : sessionIdHeader;
    let transport;

    if (sessionId && sessions.has(sessionId)) {
      transport = sessions.get(sessionId);
    } else {
      // New session: create a fresh transport + server pair
      transport = new StreamableHTTPServerTransport({
        sessionIdGenerator: () => randomUUID(),
        onsessioninitialized: (id) => {
          sessions.set(id, transport);
          console.log(`[session] opened  ${id}`);
        },
      });

      // Clean up when the client disconnects
      transport.onclose = () => {
        if (transport.sessionId) {
          sessions.delete(transport.sessionId);
          console.log(`[session] closed  ${transport.sessionId}`);
        }
      };

      // Attach a gateway server instance to this transport
      const server = createGatewayServer();
      await server.connect(transport);
    }

    await transport.handleRequest(req, res);
  } catch (err) {
    console.error("HTTP handler error:", err);
    if (!res.headersSent) {
      res.writeHead(500);
      res.end("Internal Server Error");
    }
  }
});

// ─────────────────────────────────────────────────────────────────────────────
// Start
// ─────────────────────────────────────────────────────────────────────────────

await initBackends();

httpServer.listen(8000, () => {
  console.log("MCP Gateway listening on :8000");
  console.log("  MCP endpoint : http://localhost:8000/mcp");
  console.log("  Health check : http://localhost:8000/health\n");
});
