"""Build the standalone one-file Callosum · Research application using only the standard library and pinned runtime.

Leaves original build.py and docs/Callosum.html 100% untouched.
"""
import argparse
import base64
import gzip
import hashlib
import html
import io
import json
from pathlib import Path
import re
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "docs/research/Callosum-Research.html"
URL = "https://registry.npmjs.org/pyodide/-/pyodide-0.29.3.tgz"
SHA512 = "22UBuhOJawj7vKUnS7/F3xK+515LJdjiMAHoCfuS6/PbHiOrSQVnYwDe+2sbVwiOZ3sMMexdXICew6NqOMQGgA=="
RUNTIME = (
    "pyodide.js",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "pyodide-lock.json",
    "python_stdlib.zip",
)
CORE_MODULES = (
    "block_model graph_burn lab lenses link_chance link_scores match_blind records "
    "result_trace runs status studio vault_blend vault_connect vault_match vault_similar"
)
RESEARCH_MODULES = "graph_diagnostics research_io research_analysis research_repro lifecycle_store research_studio"
ASSETS = (
    *("toolkit_app/" + n + ".py" for n in CORE_MODULES.split()),
    *("research_app/" + n + ".py" for n in RESEARCH_MODULES.split()),
    "crossfield/crossfield_bridge.py",
    "crossfield/crossfield_baseline.py",
    "crossfield/crossfield_blend.py",
    "crossfield/out/baseline_prerun_2026-11-14.md",
    "engine/lbd_roc.py",
    "engine/LICENSE",
)
SCRIPTS = (
    "app.js",
    "graph_view.js",
    "topology_view.js",
    "audit_view.js",
    "blind_view.js",
    "vaults_view.js",
    "studies_view.js",
    "lifecycle_view.js",
)
NOTICES = (
    "LICENSE",
    "THIRD_PARTY.md",
    "licenses/Pyodide.txt",
    "licenses/Python.txt",
    "licenses/Emscripten.txt",
)
POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' blob:; "
    "style-src 'unsafe-inline'; worker-src blob:; img-src data: blob:; "
    "connect-src 'none'; base-uri 'none'; form-action 'none'"
)


def encode(data):
    return base64.b64encode(data).decode("ascii")


def source(name):
    path = ROOT / name
    if path.resolve() != path or ROOT not in path.parents or not path.is_file():
        raise ValueError(f"Missing or linked source {name}")
    return path.read_text(encoding="utf-8")


def runtime_ranges(data):
    if encode(hashlib.sha512(data).digest()) != SHA512:
        raise ValueError("Pyodide archive failed SHA-512 verification")
    unpacked = gzip.decompress(data)
    offsets = {}
    with tarfile.open(fileobj=io.BytesIO(unpacked), mode="r:") as tar:
        for name in RUNTIME:
            member = tar.getmember("package/" + name)
            start = member.offset_data
            end = start + member.size
            if not member.isfile() or tar.extractfile(member).read() != unpacked[start:end]:
                raise ValueError(f"Invalid runtime member {name}")
            offsets[name] = [start, end]
    return offsets


def block(name, text):
    if "</script" in text.lower():
        raise ValueError(f"Unsafe closing tag in {name}")
    return f'<script type="application/octet-stream" id="embed-{name}">{text}</script>\n'


def js(text):
    return "<script>" + text.replace("</script", r"<\/script") + "</script>\n"


def build(data):
    offsets = runtime_ranges(data)
    assets = {"/app/" + path: source(path) for path in ASSETS}
    payload = (
        block("runtime", encode(data))
        + block("ranges", json.dumps(offsets))
        + block("engine", source("browser/engine.js"))
        + block("assets", json.dumps(assets, sort_keys=True).replace("<", r"\u003c"))
        + block("bridge", source("research_app/bridge_research.py"))
    )
    page = "research_app/page/"
    icon = "data:image/svg+xml;base64," + encode(source(page + "icon.svg").encode())
    template = source(page + "index.html")
    pattern = r' *<script defer src="/([^"]+)"></script>'
    if tuple(re.findall(pattern, template)) != SCRIPTS:
        raise ValueError("Unexpected script list in research_app/page/index.html")
    template = re.sub(pattern, "", template).replace("/icon.svg", icon)
    template = template.replace(
        '<link rel="stylesheet" href="/app.css" />',
        "<style>" + source(page + "app.css") + "</style>",
    )
    template = template.replace(
        '<meta charset="utf-8" />',
        f'<meta charset="utf-8" />\n    <meta http-equiv="Content-Security-Policy" content="{POLICY}">',
    )
    notices = "\n\n".join(source(name) for name in NOTICES)
    scripts = js(source("research_app/offline_research.js"))
    scripts += "".join(js(source(page + n).replace("/icon.svg", icon)) for n in SCRIPTS)
    tail = '<pre id="licenses" hidden>' + html.escape(notices) + "</pre>\n" + payload + scripts
    return template.replace("</body>", tail + "</body>").encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, help="local pyodide-0.29.3.tgz instead of npm")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--check", action="store_true", help="compare without writing")
    opts = parser.parse_args()
    if opts.runtime:
        archive = opts.runtime.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=60) as response:
            archive = response.read(8_000_000)
    result = build(archive)
    target = opts.output.absolute()
    if target.resolve() != target:
        raise SystemExit("Use a path without symlinks")
    if opts.check:
        if target.read_bytes() != result:
            raise SystemExit("Research HTML differs from checked-in source. Rebuild before release.")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target != OUTPUT:
            raise SystemExit("Use a new output file")
        temporary = target.with_suffix(".tmp")
        with temporary.open("xb") as handle:
            handle.write(result)
        temporary.replace(target)
    print(hashlib.sha256(result).hexdigest(), target.name, len(result), "bytes")


if __name__ == "__main__":
    main()
