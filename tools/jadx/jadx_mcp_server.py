"""
JADX MCP Server
=================
Custom FastMCP server wrapping the JADX CLI (Java decompilation + manifest +
resources) and baksmali (for smali bytecode).

Tool surface matches Qtty/jadx-mcp-server (14 tools):
  load_apk                      — decompile an APK into a cached workspace
  get_all_classes               — list every decompiled class (fully-qualified name)
  get_class_source              — Java source for a class
  get_methods_of_class          — method signatures declared in a class
  get_fields_of_class           — field declarations in a class
  get_method_by_name            — source of a single method
  search_method_by_name         — which classes define a method by that name
  get_exported_components       — exported Activities/Services/Receivers/Providers
  get_android_manifest          — decoded AndroidManifest.xml
  get_main_activity_class       — main <activity> class name
  get_all_resource_file_names   — every file under res/
  get_resource_file             — contents of a resource file
  get_smali_of_class            — smali bytecode for a class (via baksmali on classes*.dex)
  get_smali_of_method           — smali for a single method

load_apk must be called first — it decompiles the APK and seeds the cache the
other tools read from.  APK paths resolve under /work (workspace volume) with
traversal rejection.

Why a custom wrapper instead of Qtty's Spring-AI jar: Qtty has no published
release, and building from source inside a container needs Maven + 5-10 min of
Spring-AI dep downloads on every `docker compose build` (BuildKit cache mounts
only survive between rebuilds, not across CI/clean-builds).  Shelling to the
pre-built JADX CLI + baksmali jar keeps the image small, the build fast, and
matches the convention used by the binutils/frida/tshark backends.

Gateway invocation:
  /docker-mcp/misc/docker-mcp-bridge python3 /app/jadx_mcp_server.py
"""

import hashlib
import os
import re
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("jadx-server")

WORK_DIR = "/work"
CACHE_ROOT = Path("/tmp/jadx-cache")
JADX_BIN = "/opt/jadx/bin/jadx"
BAKSMALI_JAR = "/opt/baksmali.jar"
DECOMPILE_TIMEOUT = 600        # JADX can take minutes on large APKs
BAKSMALI_TIMEOUT = 300
ANDROID_NS = "http://schemas.android.com/apk/res/android"

# Current APK state — set by load_apk, read by every other tool.
_state: dict[str, str | Path | None] = {
    "apk_path": None,
    "cache_dir": None,
}


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _resolve(path: str) -> str:
    """Return an absolute path confined to WORK_DIR; reject traversal."""
    if not path.startswith("/"):
        path = os.path.join(WORK_DIR, path)
    resolved = os.path.normpath(path)
    if resolved != WORK_DIR and not resolved.startswith(WORK_DIR + "/"):
        raise ValueError(f"Path escapes workspace: {path!r}")
    return resolved


def _cache_dir_for(apk_path: str) -> Path:
    digest = hashlib.sha1(apk_path.encode()).hexdigest()[:16]
    return CACHE_ROOT / digest


def _require_loaded() -> Path:
    cache = _state["cache_dir"]
    if not cache:
        raise RuntimeError("No APK loaded. Call load_apk(apk_path=...) first.")
    return cache  # type: ignore[return-value]


def _run(cmd: list[str], timeout: int) -> tuple[int, str, str]:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout
        )
        return result.returncode, result.stdout, result.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"


def _class_to_java_path(class_name: str) -> Path:
    """com.acme.Foo -> com/acme/Foo.java  (strips any $Inner suffix)"""
    if "$" in class_name:
        class_name = class_name.split("$", 1)[0]
    return Path(class_name.replace(".", "/") + ".java")


def _class_to_smali_path(class_name: str) -> Path:
    if "$" in class_name:
        class_name = class_name.replace("$", "$")  # keep inner marker
    return Path(class_name.replace(".", "/") + ".smali")


def _find_sources_dir(cache: Path) -> Path:
    # JADX writes Java sources under sources/ by default.
    for candidate in (cache / "sources", cache):
        if candidate.is_dir():
            return candidate
    return cache / "sources"


def _find_resources_dir(cache: Path) -> Path:
    return cache / "resources"


def _find_smali_dir(cache: Path) -> Path:
    return cache / "smali"


# ─────────────────────────────────────────────────────────────────────────────
# Tools
# ─────────────────────────────────────────────────────────────────────────────

@mcp.tool()
def load_apk(apk_path: str, force: bool = False) -> dict:
    """
    Decompile an APK (or .aab/.jar/.dex) and seed the cache.  Must be called
    before any other tool.  Idempotent — re-calling with the same path is a
    no-op unless force=True.

    apk_path: Path to the APK (relative to /work or absolute).
    force:    Re-decompile even if a cache for this APK already exists.
    """
    resolved = _resolve(apk_path)
    if not os.path.isfile(resolved):
        return {"ok": False, "error": f"file not found: {resolved}"}

    cache = _cache_dir_for(resolved)
    sources_ok = (cache / "sources").is_dir() and any((cache / "sources").iterdir())

    if force or not sources_ok:
        cache.mkdir(parents=True, exist_ok=True)
        # Clean the cache dir (leave parents intact).
        if sources_ok:
            subprocess.run(["rm", "-rf", str(cache)], check=False)
            cache.mkdir(parents=True, exist_ok=True)

        rc, out, err = _run(
            [JADX_BIN, "-q", "-d", str(cache), resolved],
            timeout=DECOMPILE_TIMEOUT,
        )
        if rc != 0 and not (cache / "sources").is_dir():
            return {"ok": False, "error": (err or out).strip()[:4000]}

        # Best-effort smali extraction via baksmali on each classes*.dex inside the APK.
        try:
            _extract_smali(resolved, cache)
        except Exception as exc:  # noqa: BLE001 — smali is optional
            (cache / "smali.error").write_text(str(exc))

    _state["apk_path"] = resolved
    _state["cache_dir"] = cache

    return {
        "ok": True,
        "apk": resolved,
        "cache_dir": str(cache),
        "sources_present": (cache / "sources").is_dir(),
        "resources_present": (cache / "resources").is_dir(),
        "smali_present": (cache / "smali").is_dir(),
    }


def _extract_smali(apk_path: str, cache: Path) -> None:
    smali_dir = cache / "smali"
    smali_dir.mkdir(parents=True, exist_ok=True)
    dex_dir = cache / "_dex"
    dex_dir.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(apk_path) as zf:
            dex_members = [n for n in zf.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
            if not dex_members:
                return
            for member in dex_members:
                zf.extract(member, dex_dir)
                dex_path = dex_dir / member
                _run(
                    ["java", "-jar", BAKSMALI_JAR, "disassemble",
                     "-o", str(smali_dir), str(dex_path)],
                    timeout=BAKSMALI_TIMEOUT,
                )
    finally:
        subprocess.run(["rm", "-rf", str(dex_dir)], check=False)


@mcp.tool()
def get_all_classes() -> list[str]:
    """List every decompiled class as a fully-qualified Java name."""
    cache = _require_loaded()
    sources = _find_sources_dir(cache)
    if not sources.is_dir():
        return []
    classes: list[str] = []
    for java in sources.rglob("*.java"):
        rel = java.relative_to(sources).with_suffix("")
        classes.append(str(rel).replace("/", "."))
    classes.sort()
    return classes


@mcp.tool()
def get_class_source(class_name: str) -> str:
    """Return the decompiled Java source of a class (fully-qualified name)."""
    cache = _require_loaded()
    sources = _find_sources_dir(cache)
    candidate = sources / _class_to_java_path(class_name)
    if not candidate.is_file():
        return f"Error: class not found: {class_name}"
    return candidate.read_text(errors="replace")


_METHOD_SIG_RE = re.compile(
    r"""
    ^\s*
    (?:(?:public|protected|private|static|final|synchronized|abstract|native|default|
          strictfp|volatile|transient)\s+)*       # modifiers
    (?:<[^>]+>\s+)?                               # generic type params
    (?:[\w\.\[\]<>,\s\?]+\s+)?                    # return type (missing for ctors)
    (\w+)                                         # name (group 1)
    \s*\(([^)]*)\)                                # params (group 2)
    (?:\s*throws\s+[\w\.,\s]+)?                   # throws clause
    \s*[\{;]                                      # body start or abstract ;
    """,
    re.VERBOSE | re.MULTILINE,
)


@mcp.tool()
def get_methods_of_class(class_name: str) -> list[str]:
    """Return the method signatures declared directly in a class."""
    src = get_class_source(class_name)
    if src.startswith("Error:"):
        return [src]
    return _extract_method_signatures(src)


def _extract_method_signatures(src: str) -> list[str]:
    sigs: list[str] = []
    for match in _METHOD_SIG_RE.finditer(src):
        line_start = src.rfind("\n", 0, match.start()) + 1
        line_end = src.find("{", match.start())
        if line_end < 0:
            line_end = src.find(";", match.start())
        if line_end < 0:
            continue
        sig = src[line_start:line_end].strip().rstrip("{").strip()
        # Skip anything that's clearly not a method (field initializers, etc.)
        if "(" not in sig or ")" not in sig:
            continue
        sigs.append(sig)
    # dedupe while preserving order
    seen = set()
    uniq: list[str] = []
    for s in sigs:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


@mcp.tool()
def get_fields_of_class(class_name: str) -> list[str]:
    """Return field declarations at class scope (best-effort regex match)."""
    src = get_class_source(class_name)
    if src.startswith("Error:"):
        return [src]
    # Grab only the top-level block — between first '{' and matching close.
    # Simple heuristic: look at every line outside method bodies.
    fields: list[str] = []
    depth = 0
    in_class = False
    pending = ""
    for line in src.splitlines():
        stripped = line.strip()
        opens = line.count("{")
        closes = line.count("}")
        if not in_class and opens:
            in_class = True
            depth += opens - closes
            continue
        if in_class and depth == 1 and stripped and not stripped.startswith(("//", "/*", "*", "@")):
            if "(" in stripped and stripped.endswith(("{", ";")) and "=" not in stripped.split("(", 1)[0]:
                pass  # method signature
            elif stripped.endswith(";") and "(" not in stripped:
                fields.append(stripped.rstrip(";").strip())
        depth += opens - closes
        if in_class and depth <= 0:
            break
    return fields


@mcp.tool()
def get_method_by_name(class_name: str, method_name: str) -> str:
    """Return the source of the first method named `method_name` in the class."""
    src = get_class_source(class_name)
    if src.startswith("Error:"):
        return src
    return _extract_method_body(src, method_name) or f"Error: method not found: {method_name}"


def _extract_method_body(src: str, method_name: str) -> str | None:
    for match in _METHOD_SIG_RE.finditer(src):
        if match.group(1) != method_name:
            continue
        start = src.rfind("\n", 0, match.start()) + 1
        brace = src.find("{", match.end() - 1)
        if brace < 0:
            # abstract / interface — return signature only
            semi = src.find(";", match.end() - 1)
            return src[start:semi + 1] if semi > 0 else None
        depth = 0
        i = brace
        while i < len(src):
            ch = src[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return src[start:i + 1]
            i += 1
    return None


@mcp.tool()
def search_method_by_name(method_name: str) -> dict[str, list[str]]:
    """For every decompiled class, list the method signatures that match the name."""
    cache = _require_loaded()
    sources = _find_sources_dir(cache)
    out: dict[str, list[str]] = {}
    if not sources.is_dir():
        return out
    pattern = re.compile(rf"\b{re.escape(method_name)}\s*\(")
    for java in sources.rglob("*.java"):
        try:
            text = java.read_text(errors="replace")
        except Exception:
            continue
        if not pattern.search(text):
            continue
        matches = [
            m.group(0).strip().rstrip("{").strip()
            for m in _METHOD_SIG_RE.finditer(text)
            if m.group(1) == method_name
        ]
        if matches:
            fqcn = str(java.relative_to(sources).with_suffix("")).replace("/", ".")
            out[fqcn] = matches
    return out


# ─── Manifest & exported components ────────────────────────────────────────

def _manifest_path() -> Path | None:
    cache = _require_loaded()
    for candidate in (
        _find_resources_dir(cache) / "AndroidManifest.xml",
        cache / "AndroidManifest.xml",
    ):
        if candidate.is_file():
            return candidate
    return None


@mcp.tool()
def get_android_manifest() -> str:
    """Return the decoded AndroidManifest.xml (text form produced by JADX)."""
    path = _manifest_path()
    if not path:
        return "Error: AndroidManifest.xml not found in decompiled output"
    return path.read_text(errors="replace")


@mcp.tool()
def get_exported_components() -> list[dict]:
    """
    Return the list of exported Activities, Services, Receivers, and
    Providers from the manifest.  A component is exported when
    android:exported="true" OR when it declares an <intent-filter> without
    android:exported="false".
    """
    path = _manifest_path()
    if not path:
        return [{"error": "AndroidManifest.xml not found"}]
    try:
        root = ET.fromstring(path.read_text(errors="replace"))
    except ET.ParseError as exc:
        return [{"error": f"manifest parse error: {exc}"}]

    exported: list[dict] = []
    app = root.find("application")
    if app is None:
        return exported

    kinds = ("activity", "activity-alias", "service", "receiver", "provider")
    for kind in kinds:
        for node in app.findall(kind):
            name = node.get(f"{{{ANDROID_NS}}}name", "")
            explicit = node.get(f"{{{ANDROID_NS}}}exported")
            has_filter = node.find("intent-filter") is not None
            is_exported = (
                explicit == "true"
                or (explicit is None and has_filter)
            )
            if not is_exported:
                continue
            filters: list[dict] = []
            for f in node.findall("intent-filter"):
                actions = [a.get(f"{{{ANDROID_NS}}}name", "") for a in f.findall("action")]
                categories = [c.get(f"{{{ANDROID_NS}}}name", "") for c in f.findall("category")]
                filters.append({"actions": actions, "categories": categories})
            exported.append({
                "kind": kind,
                "name": name,
                "exported": explicit,
                "permission": node.get(f"{{{ANDROID_NS}}}permission"),
                "intent_filters": filters,
            })
    return exported


@mcp.tool()
def get_main_activity_class() -> str:
    """Return the class name of the activity with action MAIN + category LAUNCHER."""
    path = _manifest_path()
    if not path:
        return "Error: AndroidManifest.xml not found"
    try:
        root = ET.fromstring(path.read_text(errors="replace"))
    except ET.ParseError as exc:
        return f"Error: manifest parse error: {exc}"
    app = root.find("application")
    if app is None:
        return "Error: no <application> in manifest"
    pkg = root.get("package", "")
    for activity in list(app.findall("activity")) + list(app.findall("activity-alias")):
        for f in activity.findall("intent-filter"):
            actions = {a.get(f"{{{ANDROID_NS}}}name") for a in f.findall("action")}
            categories = {c.get(f"{{{ANDROID_NS}}}name") for c in f.findall("category")}
            if "android.intent.action.MAIN" in actions and "android.intent.category.LAUNCHER" in categories:
                name = activity.get(f"{{{ANDROID_NS}}}name", "")
                if name.startswith("."):
                    name = pkg + name
                elif "." not in name and pkg:
                    name = f"{pkg}.{name}"
                return name
    return "Error: no launcher activity found"


# ─── Resources ──────────────────────────────────────────────────────────────

@mcp.tool()
def get_all_resource_file_names() -> list[str]:
    """Return every file under the decoded resources directory (relative paths)."""
    cache = _require_loaded()
    res = _find_resources_dir(cache)
    if not res.is_dir():
        return []
    names = [str(p.relative_to(res)) for p in res.rglob("*") if p.is_file()]
    names.sort()
    return names


@mcp.tool()
def get_resource_file(file_name: str) -> str:
    """Return the contents of a resource file (relative to the resources root)."""
    cache = _require_loaded()
    res = _find_resources_dir(cache)
    candidate = (res / file_name).resolve()
    res_resolved = res.resolve()
    if not str(candidate).startswith(str(res_resolved)):
        return f"Error: path escapes resources: {file_name!r}"
    if not candidate.is_file():
        return f"Error: resource not found: {file_name}"
    try:
        return candidate.read_text(errors="replace")
    except Exception as exc:
        return f"Error reading resource: {exc}"


# ─── Smali ──────────────────────────────────────────────────────────────────

@mcp.tool()
def get_smali_of_class(class_name: str) -> str:
    """Return the smali bytecode of a class (via baksmali on classes*.dex)."""
    cache = _require_loaded()
    smali_root = _find_smali_dir(cache)
    if not smali_root.is_dir():
        return "Error: smali not available (baksmali did not run)"
    candidate = smali_root / _class_to_smali_path(class_name)
    if not candidate.is_file():
        return f"Error: smali file not found for class: {class_name}"
    return candidate.read_text(errors="replace")


_SMALI_METHOD_RE = re.compile(
    r"^\s*\.method\s+[^\n]*?\b(?P<name>\w+)\s*\([^\n]*?\n(?P<body>.*?)^\s*\.end method\s*$",
    re.MULTILINE | re.DOTALL,
)


@mcp.tool()
def get_smali_of_method(class_name: str, method_name: str) -> str:
    """Return the smali body of a single method in a class."""
    src = get_smali_of_class(class_name)
    if src.startswith("Error:"):
        return src
    hits: list[str] = []
    for m in _SMALI_METHOD_RE.finditer(src):
        if m.group("name") == method_name:
            hits.append(m.group(0))
    if not hits:
        return f"Error: method not found in smali: {method_name}"
    return "\n\n".join(hits)


if __name__ == "__main__":
    CACHE_ROOT.mkdir(parents=True, exist_ok=True)
    mcp.run(transport="stdio")
