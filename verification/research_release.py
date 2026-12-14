"""Offline release & purity checks for Callosum · Research.

Uses only the standard library and verifies:
1. Deterministic packaging, SHA-512 runtime integrity, CSP isolation, and 26-asset manifest of Callosum-Research.html
2. Zero modification to original Callosum.html (build.py --check still holds byte-for-byte if docs/Callosum.html exists)
3. Full backend unit suite (research_app/tests/test_research_backend.py)
"""
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT),
    str(ROOT / "research_app"),
    str(ROOT / "toolkit_app"),
    str(ROOT / "crossfield"),
]
import build
import build_research


def require(cond, msg):
    if not cond:
        raise RuntimeError(f"RESEARCH RELEASE CHECK FAILED: {msg}")


def verify_research_package():
    require(build_research.OUTPUT.is_file(), f"Missing {build_research.OUTPUT}")
    page = build_research.OUTPUT.read_text(encoding="utf-8")
    records = re.findall(
        r'<script type="application/octet-stream" id="embed-(.*?)">(.*?)</script>',
        page,
        re.S,
    )
    fields = dict(records)
    require(len(records) == len(fields) == 5, f"Expected 5 embed blocks, got {len(records)}")
    require(
        set(fields) == {"runtime", "ranges", "engine", "assets", "bridge"},
        f"Unexpected embed keys: {set(fields)}",
    )
    runtime = base64.b64decode(fields["runtime"], validate=True)
    require(
        build_research.runtime_ranges(runtime) == json.loads(fields["ranges"]),
        "Runtime tar byte ranges mismatch",
    )
    require(
        build_research.build(runtime) == page.encode("utf-8"),
        "Callosum-Research.html is non-deterministic or stale relative to checked-in source",
    )
    assets = json.loads(fields["assets"])
    require(
        len(assets) == len(build_research.ASSETS) == 28,
        f"Expected 28 embedded Python/reference assets, got {len(assets)}",
    )
    for path in build_research.ASSETS:
        require(
            assets["/app/" + path] == (ROOT / path).read_text(encoding="utf-8"),
            f"Embedded asset drift in {path}",
        )
    for path in assets:
        require(
            path.startswith(("/app/toolkit_app/", "/app/research_app/", "/app/crossfield/", "/app/engine/")),
            f"Unexpected embedded asset prefix: {path}",
        )
        require(".." not in Path(path).parts, f"Path traversal in embedded asset: {path}")
    require("connect-src 'none'" in page, "Strict offline CSP connect-src 'none' missing")
    require("Callosum-research-v1" in page, "Isolated IndexedDB namespace Callosum-research-v1 missing")
    require(
        hashlib.sha256((ROOT / "engine/lbd_roc.py").read_bytes()).hexdigest()
        == "22dd7f6d40b3157c69bc32564b499ec9699e04021f1a2fffa7ee738654b86fd3",
        "Upstream engine/lbd_roc.py SHA-256 changed",
    )

    corrupted = False
    try:
        build_research.build(runtime[:-1] + bytes([runtime[-1] ^ 1]))
    except ValueError as exc:
        corrupted = "SHA-512" in str(exc)
    require(corrupted, "Corrupt Pyodide archive was not rejected by SHA-512 verification")

    with tempfile.TemporaryDirectory() as folder:
        empty = Path(folder)
        shutil.copyfile(ROOT / "build_research.py", empty / "build_research.py")
        (empty / "runtime.tgz").write_bytes(runtime)
        (empty / "docs/research").mkdir(parents=True)
        shutil.copyfile(build_research.OUTPUT, empty / "docs/research/Callosum-Research.html")
        check = subprocess.run(
            [
                sys.executable,
                "-IB",
                str(empty / "build_research.py"),
                "--check",
                "--runtime",
                str(empty / "runtime.tgz"),
            ],
            cwd=empty,
            capture_output=True,
            text=True,
        )
        require(
            check.returncode != 0 and "Missing or linked source" in check.stderr,
            "build_research.py --check failed to reject missing source tree",
        )

    if build.OUTPUT.is_file():
        require(
            build.build(runtime) == build.OUTPUT.read_bytes(),
            "Original docs/Callosum.html drifted from untouched build.py!",
        )

    print("Callosum-Research.html deterministic build, 28-asset manifest, CSP, and Callosum.html purity verified.")


def run_backend_tests():
    res = subprocess.run(
        [sys.executable, "-IB", str(ROOT / "research_app/tests/test_research_backend.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + "\n" + res.stderr)
        raise RuntimeError(f"test_research_backend.py exited with {res.returncode}")
    print(res.stdout.strip())


if __name__ == "__main__":
    verify_research_package()
    run_backend_tests()
