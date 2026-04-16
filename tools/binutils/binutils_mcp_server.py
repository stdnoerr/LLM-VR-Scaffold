"""
Binutils / checksec MCP Server
================================
Custom FastMCP server wrapping common ELF binary analysis utilities.

Tools:
  readelf         — parse ELF headers, sections, and symbol tables
  objdump         — disassemble code sections or inspect binary headers
  checksec        — check binary hardening (RELRO, PIE, canary, NX, RPATH, FORTIFY)
  strings_analysis — extract printable strings from a binary
  file_type       — identify file type (magic number detection)
  ldd_deps        — list dynamic library dependencies
  nm_symbols      — list symbols from an object or executable
  size_sections   — display section sizes

All file paths are resolved relative to /work (the shared workspace volume)
unless an absolute path is given.

Gateway invocation:
  docker exec -i security-toolkit-binutils-1 python3 /app/binutils_mcp_server.py
"""

import os
import subprocess
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("binutils-server")

CMD_TIMEOUT = 30  # seconds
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


def _run(cmd: list[str]) -> str:
    """Run a command and return combined stdout + stderr on error."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=CMD_TIMEOUT,
        )
        out = result.stdout
        if result.returncode != 0 and result.stderr:
            out += f"\nSTDERR: {result.stderr.strip()}"
        return out.strip() or "(no output)"
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {CMD_TIMEOUT}s"
    except FileNotFoundError:
        return f"Error: command not found: {cmd[0]}"
    except Exception as exc:
        return f"Error: {exc}"


# ─────────────────────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def readelf(
    binary: str,
    sections: bool = True,
    symbols: bool = False,
    headers: bool = False,
    dynamic: bool = False,
    all_info: bool = False,
) -> str:
    """
    Parse ELF headers, sections, and symbols using readelf.

    binary:   Path to ELF binary (relative to /work or absolute).
    sections: Show section headers (-S).  Default True.
    symbols:  Show symbol table (-s).
    headers:  Show all ELF headers (-e).
    dynamic:  Show dynamic section (-d).
    all_info: Show everything (-a). Overrides other flags.
    """
    path = _resolve(binary)
    if all_info:
        return _run(["readelf", "-a", path])

    flags = []
    if sections:
        flags.append("-S")
    if symbols:
        flags.append("-s")
    if headers:
        flags.append("-e")
    if dynamic:
        flags.append("-d")
    if not flags:
        flags.append("-S")

    return _run(["readelf"] + flags + [path])


@mcp.tool()
def objdump(
    binary: str,
    disassemble: bool = True,
    section: str = ".text",
    all_headers: bool = False,
    dynamic_reloc: bool = False,
) -> str:
    """
    Disassemble or inspect a binary using objdump.

    binary:        Path to binary (relative to /work or absolute).
    disassemble:   Disassemble code sections (-d).  Default True.
    section:       Specific section to disassemble (default '.text').
    all_headers:   Show all headers (-x).
    dynamic_reloc: Show dynamic relocation entries (-R).
    """
    path = _resolve(binary)
    if all_headers:
        return _run(["objdump", "-x", path])
    if dynamic_reloc:
        return _run(["objdump", "-R", path])
    if disassemble:
        cmd = ["objdump", "-d"]
        if section:
            cmd += ["-j", section]
        return _run(cmd + [path])
    return _run(["objdump", "-f", path])


@mcp.tool()
def checksec(binary: str) -> str:
    """
    Check binary security hardening features.

    Reports: Full RELRO, Stack Canary, NX (DEP), PIE, RPATH, RUNPATH,
             Symbols stripped, FORTIFY, Fortified/Fortifiable functions.

    binary: Path to ELF binary (relative to /work or absolute).
    """
    return _run(["checksec", "--file", _resolve(binary), "--output", "json"])


@mcp.tool()
def strings_analysis(
    binary: str,
    min_length: int = 4,
    encoding: str = "s",
) -> str:
    """
    Extract printable strings from a binary using strings(1).

    binary:     Path to binary (relative to /work or absolute).
    min_length: Minimum string length to report (default 4).
    encoding:   Character encoding: 's' single-byte (default), 'S' 16-bit,
                'l' 32-bit little-endian, 'b' 32-bit big-endian.
    """
    return _run(["strings", f"-{min_length}", f"-e{encoding}", _resolve(binary)])


@mcp.tool()
def file_type(path: str) -> str:
    """
    Identify a file's type using magic number detection (file(1)).

    path: File to inspect (relative to /work or absolute).
    """
    return _run(["file", _resolve(path)])


@mcp.tool()
def ldd_deps(binary: str) -> str:
    """
    List dynamic library dependencies for an ELF binary (ldd).

    binary: Path to ELF binary (relative to /work or absolute).
    """
    return _run(["ldd", _resolve(binary)])


@mcp.tool()
def nm_symbols(
    binary: str,
    demangle: bool = True,
    extern_only: bool = False,
    undefined_only: bool = False,
) -> str:
    """
    List symbols from an object file or executable using nm(1).

    binary:         Path to binary (relative to /work or absolute).
    demangle:       Demangle C++ symbol names (-C).  Default True.
    extern_only:    Show only external (global) symbols (-g).
    undefined_only: Show only undefined symbols (-u).
    """
    flags = []
    if demangle:
        flags.append("-C")
    if extern_only:
        flags.append("-g")
    if undefined_only:
        flags.append("-u")
    return _run(["nm"] + flags + [_resolve(binary)])


@mcp.tool()
def size_sections(binary: str, format: str = "berkeley") -> str:
    """
    Display section sizes in a binary using size(1).

    binary: Path to binary (relative to /work or absolute).
    format: 'berkeley' (text+data+bss summary, default) or
            'sysv' (per-section breakdown).
    """
    path = _resolve(binary)
    if format == "sysv":
        return _run(["size", "-A", path])
    return _run(["size", path])


if __name__ == "__main__":
    mcp.run(transport="stdio")
