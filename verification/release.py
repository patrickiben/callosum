"""Offline release checks. Uses only the standard library and the distributed file."""
import base64
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "toolkit_app"), str(ROOT / "crossfield")]
import build
import crossfield_baseline
import crossfield_blend
import crossfield_bridge
import lenses
import studio

if not __debug__:
    raise SystemExit("Run with assertions enabled")


def package():
    page = build.OUTPUT.read_text(encoding="utf-8")
    records = re.findall(r'<script type="application/octet-stream" id="embed-(.*?)">(.*?)</script>', page, re.S)
    fields = dict(records)
    assert len(records) == len(fields) == 5
    assert set(fields) == {"runtime", "ranges", "engine", "assets", "bridge"}
    runtime = base64.b64decode(fields["runtime"], validate=True)
    assert build.runtime_ranges(runtime) == json.loads(fields["ranges"])
    assert build.build(runtime) == page.encode()
    assets = json.loads(fields["assets"])
    assert len(assets) == len(build.ASSETS) == 21
    for path in build.ASSETS:
        assert assets["/app/" + path] == (ROOT / path).read_text(encoding="utf-8")
    for path in assets:
        assert path.startswith(("/app/toolkit_app/", "/app/crossfield/", "/app/engine/"))
        assert ".." not in Path(path).parts
    assert "connect-src 'none'" in page
    assert hashlib.sha256((ROOT / "engine/lbd_roc.py").read_bytes()).hexdigest() == (
        "22dd7f6d40b3157c69bc32564b499ec9699e04021f1a2fffa7ee738654b86fd3"
    )
    try:
        build.build(runtime[:-1] + bytes([runtime[-1] ^ 1]))
    except ValueError as exc:
        assert "SHA-512" in str(exc)
    else:
        raise AssertionError("Corrupt runtime accepted")
    with tempfile.TemporaryDirectory() as folder:
        empty = Path(folder)
        shutil.copyfile(ROOT / "build.py", empty / "build.py")
        (empty / "runtime.tgz").write_bytes(runtime)
        (empty / "docs").mkdir()
        shutil.copyfile(build.OUTPUT, empty / "docs/Callosum.html")
        check = subprocess.run([sys.executable, "-IB", str(empty / "build.py"), "--check",
                                "--runtime", str(empty / "runtime.tgz")],
                               cwd=empty, capture_output=True, text=True)
        assert check.returncode and "Missing or linked source" in check.stderr
    print("Packaged files, runtime and reference match. Corrupt archive and missing source rejected.")


def mathematical_controls():
    # A single arrow transfers a²/(1+a²) of the recipient's variance.
    # Reversing it changes the signs without changing the mean spillover.
    for a in (0.3, 0.6, 0.9):
        share = 100 * a**2 / (1 + a**2)
        for rev in (False, True):
            d = lenses.spill(2, [(0, 1), (0, 1), (1, 1)], a, rev)
            assert math.isclose(d["total"], share / 2, rel_tol=1e-13)
            assert math.isclose(d["net"][int(rev)], share, rel_tol=1e-13)
            assert math.isclose(d["net"][int(not rev)], -share, rel_tol=1e-13)
            assert d["irf"][int(rev)] == a
        # Swap cycle has odd cross-terms and even self-terms.
        cycle = lenses.spill(2, [(0, 1), (1, 0)], a)
        assert math.isclose(cycle["irf"][0], sum(a**h for h in range(1, 16, 2)), rel_tol=1e-13)
        assert math.isclose(cycle["total"], share, rel_tol=1e-13)
    assert lenses.spill(2, [])["total"] == 0
    assert lenses.ranks([2, 1, 2]) == [1.5, 0, 1.5]
    assert lenses.concordance({i: i for i in range(10)}, dict.fromkeys(range(10), 0)) is None
    assert lenses.concordance({i: i for i in range(9)}, {i: -i for i in range(9)}) is None
    assert lenses.separation({}, 2, [0]) is None
    sim = {(i, j): int(i < 2 and j < 2) for i, j in itertools.combinations(range(4), 2)}
    assert lenses.separation(sim, 4, [0, 1])["observed"] == 1
    assert lenses.separation(dict.fromkeys(sim, 0), 4, [0, 1])["z"] is None
    for n in (1, 2, 48, 49):
        with tempfile.TemporaryDirectory() as folder:
            app = studio.Studio(folder)
            a = app.create("Left", [{"title": "Only"}])
            b = app.create("Right", [{"title": "Only"}] if n == 1 else
                           [{"title": f"Right{i}"} for i in range(n-1)])
            pair = {"a": a["id"], "b": b["id"]}
            result = app.action("analyze", pair, None)
            try:
                d = app.action("methods", dict(pair, file=result["file"]), None)
            except ValueError as exc:
                assert n in (1, 49) and ("another distinct" if n == 1 else "limited to 48") in str(exc)
            else:
                assert n in (2, 48) and len(d["pairs"]) == math.comb(n, 2)
                assert d["scenarios"] == {} and d["bic"] is None
                assert d["scope"]["kind"] == "full" and d["strip_links"] is True
    # Subgraph 2-hop neighborhood focus on a 60-topic comparison (>48) + wikilink strip toggle.
    with tempfile.TemporaryDirectory() as folder:
        app = studio.Studio(folder)
        na = [{"title": "Hub", "body": " ".join(f"[[A{i}]]" for i in range(1, 10))}] + [
            {"title": f"A{i}", "body": f"[[A{i+1}]]" if i < 29 else "end"} for i in range(1, 30)
        ]
        nb = [{"title": "Hub", "body": " ".join(f"[[B{i}]]" for i in range(1, 10))}] + [
            {"title": f"B{i}", "body": f"[[B{i+1}]]" if i < 30 else "end"} for i in range(1, 31)
        ]
        a = app.create("BigA", na)
        b = app.create("BigB", nb)
        pair = {"a": a["id"], "b": b["id"]}
        res = app.action("analyze", pair, None)
        hub_idx = next(i for i, node in enumerate(res["a"]["nodes"]) if node.get("l") == "Hub")
        sub = app.action("methods", dict(pair, file=res["file"], focus={"side": "a", "index": hub_idx}, hops=2), None)
        assert sub["scope"]["kind"] == "neighborhood" and sub["scope"]["seed"] == "Hub"
        assert 2 <= sub["scope"]["included"] <= 48 and sub["scope"]["total"] == 60
        ex_a, ex_b = app.action("example", {}, None)
        ep = {"a": ex_a["id"], "b": ex_b["id"]}
        er = app.action("analyze", ep, None)
        clean_m = app.action("methods", dict(ep, file=er["file"], strip_links=True), None)
        raw_m = app.action("methods", dict(ep, file=er["file"], strip_links=False), None)
        i_s, i_n = clean_m["names"].index("Stargazing"), clean_m["names"].index("Night skies")
        c_pair = next(x for x in clean_m["pairs"] if {x[0], x[1]} == {i_s, i_n})
        r_pair = next(x for x in raw_m["pairs"] if {x[0], x[1]} == {i_s, i_n})
        assert c_pair[3] < r_pair[3]
    assert not crossfield_bridge.selftest()
    assert not crossfield_baseline.selftest()
    assert crossfield_blend.selftest()
    print("Directed spillover, ties, exclusions, joins and analysis size boundaries passed.")


if __name__ == "__main__":
    package()
    mathematical_controls()
