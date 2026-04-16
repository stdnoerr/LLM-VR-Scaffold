"""
tshark MCP Server
=================
Custom FastMCP server wrapping tshark CLI for headless network packet analysis.

Tools:
  capture_packets    — live capture from a network interface
  read_pcap          — display packets from a saved .pcap file
  analyze_protocols  — show protocol hierarchy statistics for a pcap
  filter_packets     — filter packets and optionally extract named fields
  get_conversations  — show conversation (flow) statistics
  get_endpoints      — show per-endpoint traffic statistics

All file paths are resolved relative to /work (the shared workspace volume)
unless an absolute path is given.

Gateway invocation:
  docker exec -i security-toolkit-tshark-1 python3 /app/tshark_mcp_server.py
"""

import os
import subprocess
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("tshark-server")

TSHARK_TIMEOUT = 60  # seconds
WORK_DIR = "/work"


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _resolve(path: str) -> str:
    """Return an absolute path restricted to WORK_DIR; raises ValueError for traversal."""
    if not path.startswith("/"):
        path = os.path.join(WORK_DIR, path)
    resolved = os.path.normpath(path)
    if resolved != WORK_DIR and not resolved.startswith(WORK_DIR + "/"):
        raise ValueError(f"Path escapes workspace: {path!r}")
    return resolved


def _run(args: list[str]) -> str:
    """Run tshark with the supplied arguments and return combined output."""
    try:
        result = subprocess.run(
            ["tshark"] + args,
            capture_output=True,
            text=True,
            timeout=TSHARK_TIMEOUT,
        )
        out = result.stdout
        if result.returncode != 0 and result.stderr:
            out += f"\nSTDERR: {result.stderr.strip()}"
        return out.strip() or "(no output)"
    except subprocess.TimeoutExpired:
        return f"Error: tshark timed out after {TSHARK_TIMEOUT}s"
    except FileNotFoundError:
        return "Error: tshark not found — is it installed?"
    except Exception as exc:
        return f"Error running tshark: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def capture_packets(
    interface: str = "any",
    duration: int = 10,
    count: int = 100,
    capture_filter: str = "",
    output_file: str = "",
) -> str:
    """
    Capture network packets from a network interface.

    interface:      Network interface to capture on (any, eth0, lo, …).
    duration:       Capture duration in seconds (default 10).
    count:          Maximum number of packets to capture (default 100).
    capture_filter: BPF capture filter, e.g. 'tcp port 80'.
    output_file:    Save packets to this .pcap file inside /work (optional).
                    If omitted, packets are printed as text.
    """
    args = [
        "-i", interface,
        "-a", f"duration:{duration}",
        "-c", str(count),
    ]
    if capture_filter:
        args += ["-f", capture_filter]
    if output_file:
        args += ["-w", _resolve(output_file)]
    else:
        args += ["-T", "text"]
    return _run(args)


@mcp.tool()
def read_pcap(
    pcap_file: str,
    display_filter: str = "",
    max_packets: int = 200,
) -> str:
    """
    Display packets from a saved .pcap file.

    pcap_file:      Path to the .pcap file (relative to /work or absolute).
    display_filter: Wireshark display filter, e.g. 'http' or 'tcp.port==443'.
    max_packets:    Maximum packets to display (default 200).
    """
    args = ["-r", _resolve(pcap_file), "-c", str(max_packets), "-T", "text"]
    if display_filter:
        args += ["-Y", display_filter]
    return _run(args)


@mcp.tool()
def analyze_protocols(pcap_file: str) -> str:
    """
    Show protocol hierarchy statistics for a pcap file.
    Useful for quickly understanding what protocols are present in a capture.

    pcap_file: Path to the .pcap file (relative to /work or absolute).
    """
    return _run(["-r", _resolve(pcap_file), "-q", "-z", "io,phs"])


@mcp.tool()
def filter_packets(
    pcap_file: str,
    display_filter: str,
    fields: list[str] | None = None,
    output_format: str = "text",
) -> str:
    """
    Filter packets from a pcap and optionally extract specific fields.

    pcap_file:      Path to the .pcap file.
    display_filter: Wireshark display filter (required), e.g. 'http.request'.
    fields:         List of field names to extract, e.g. ['http.host', 'ip.src'].
                    Only used when output_format is 'fields'.
    output_format:  'text' (default), 'json', or 'fields'.
    """
    path = _resolve(pcap_file)
    args = ["-r", path, "-Y", display_filter]

    if fields and output_format == "fields":
        args += ["-T", "fields"]
        for f in fields:
            args += ["-e", f]
    elif output_format == "json":
        args += ["-T", "json"]
    else:
        args += ["-T", "text"]

    return _run(args)


@mcp.tool()
def get_conversations(pcap_file: str, protocol: str = "tcp") -> str:
    """
    Show conversation (flow) statistics from a pcap file.

    pcap_file: Path to the .pcap file.
    protocol:  Protocol level: 'eth', 'ip', 'tcp', or 'udp' (default 'tcp').
    """
    proto = protocol.lower()
    if proto not in ("eth", "ip", "tcp", "udp"):
        return "Error: protocol must be one of eth, ip, tcp, udp"
    return _run(["-r", _resolve(pcap_file), "-q", "-z", f"conv,{proto}"])


@mcp.tool()
def get_endpoints(pcap_file: str, protocol: str = "ip") -> str:
    """
    Show per-endpoint traffic statistics from a pcap file.

    pcap_file: Path to the .pcap file.
    protocol:  Protocol level: 'eth', 'ip', 'tcp', or 'udp' (default 'ip').
    """
    proto = protocol.lower()
    if proto not in ("eth", "ip", "tcp", "udp"):
        return "Error: protocol must be one of eth, ip, tcp, udp"
    return _run(["-r", _resolve(pcap_file), "-q", "-z", f"endpoints,{proto}"])


if __name__ == "__main__":
    mcp.run(transport="stdio")
