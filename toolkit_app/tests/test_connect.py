#!/usr/bin/env python3
"""Known-answer tests for Find connections (vault_connect.py) and its place on the page, on planted vaults only.

    python3 -B tests/test_connect.py
"""
import sys

sys.dont_write_bytecode = True

import http.client
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import lab           # noqa: E402
import runs          # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import server        # noqa: E402
import status        # noqa: E402
import vault_blend as vb  # noqa: E402

CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
RULES = "baseline_prerun_2026-11-14.md"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


WORDS = ("amber basalt cobalt dune ember fjord garnet heron indigo jasper kelp lichen marsh nickel onyx prairie quartz "
         "reef sable tundra umber violet willow xenon yarrow zinc").split()


def filler(seed, n=14):
    return " ".join(WORDS[(seed * 7 + k * 3) % len(WORDS)] + str(seed) for k in range(n))


def write_vault(root, tag, notes):
    root.mkdir()
    for name, (text, links) in notes.items():
        (root / f"{name}.md").write_text(f"# {name}\n\n{text}\n\n" + " ".join(f"[[{l}]]" for l in links) + "\n")


def main():
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_connect_") as td:
        td = Path(td).resolve()
        home = td / "study"
        (home / "out").mkdir(parents=True)
        for f in ("crossfield_bridge.py", "crossfield_baseline.py", "crossfield_blend.py"):
            shutil.copy2(CF / f, home / f)
        shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
        shared = "metabotropic glutamate receptor dimerization shapes synaptic plasticity in striatal neurons"
        # Vault X: a ring of ten notes; X1 matches Y1 by wording. Vault Y: a ring of ten notes.
        xs, ys = {}, {}
        for i in range(10):
            xs[f"Xnote {i}"] = (shared if i == 1 else filler(i), [f"Xnote {(i + 1) % 10}", f"Xnote {(i + 3) % 10}"])
            ys[f"Ynote {i}"] = (shared if i == 1 else filler(100 + i), [f"Ynote {(i + 1) % 10}", f"Ynote {(i + 4) % 10}"])
        ys["Ynote 7"] = (shared + " " + filler(107), ys["Ynote 7"][1])      # similar to X1, but not its best partner
        xs["Xnote 8"] = (filler(8) + " " + shared, xs["Xnote 8"][1])        # marked Connected by the author below
        ys["Ynote 8"] = (filler(108) + " " + shared, ys["Ynote 8"][1])
        x, y = td / "Vault_X", td / "Vault_Y"
        write_vault(x, "X", xs)
        write_vault(y, "Y", ys)
        r = runs.blend_vaults(home, x, y, "20261116T000001Z")
        blend = lab.vault_blends(home)[0]["file"]
        mf = lab.marks_path(home, x, y)
        mf.write_text(json.dumps(dict(when="2026-11-16T00:00:00Z", by=status.RUNNER, run=blend, mark="related",
                                      pair=[[str(x), "note:Xnote 8.md"], [str(y), "note:Ynote 8.md"]])) + "\n")

        print("The run")
        cmd = [sys.executable, "-B", str(APP / "vault_connect.py")]
        rs = subprocess.run(cmd + ["--selftest"], capture_output=True, text=True, timeout=120)
        ok(rs.returncode == 0 and "all 2 passed" in rs.stdout and "all 5 of link_chance passed" in rs.stdout, "its known-answer tests and link_chance's pass", rs.stdout + rs.stderr)
        dry = subprocess.run(cmd + ["--crossfield", str(home), "--a", str(x), "--b", str(y), "--marks", str(mf)], capture_output=True, text=True, timeout=300)
        ok(dry.returncode == 0 and "nothing written" in dry.stdout and not list((home / "out").glob("vault_connect_*")), "without --out it writes nothing", dry.stdout[-400:] + dry.stderr[-400:])
        r = runs.connect_vaults(home, x, y, "20261116T000002Z")
        counts_f = home / "out" / "vault_connect_Vault-X__Vault-Y_20261116T000002Z_counts.json"
        priv_f = counts_f.with_name(counts_f.name.replace("_counts.json", "_private.json"))
        ok(r["exit"] == 0 and counts_f.is_file() and priv_f.is_file() and (home / "out" / (counts_f.name + ".trace.json")).is_file(),
           "Find connections writes its two files with a record of the run", r["stdout"][-400:] + r["stderr"][-400:])
        c, g = json.loads(counts_f.read_text()), json.loads(priv_f.read_text())
        ok("Xnote" not in counts_f.read_text() and "Ynote" not in counts_f.read_text(), "the counts file holds no note title")
        prop = {(q["a"], q["b"]) for q in g["proposed"]}
        ok(("note:Xnote 1.md", "note:Ynote 1.md") in prop, "two notes that are each other's closest wording are proposed as one", str(prop))
        ok(("note:Xnote 8.md", "note:Ynote 8.md") not in prop, "a pair the author marked Connected is never proposed as the same thing")
        ok(("note:Xnote 1.md", "note:Ynote 7.md") not in prop, "a similar pair that is not each other's closest match is not proposed")
        glued_ends = {q["a"] for q in g["proposed"]} | {q["b"] for q in g["proposed"]}
        ok(all(k["a"] not in glued_ends and k["b"] not in glued_ends and k["wording"] < c["cutoff"] for k in g["connections"]),
           "no connection has a glued note at either end, and none has wording at or above the cutoff")
        ch = [k["chance"] for k in g["connections"]]
        ok(ch == sorted(ch, reverse=True) and len(ch) > 0, "connections are listed most likely first", str(ch[:5]))
        via = [k for k in g["connections"] if any(t["glued"] == "proposed" and t["p"] is not None for t in k["through"])]
        ok(bool(via) and all(g["proposed"][t["p"]]["a"] == "note:Xnote 1.md" for k in via for t in k["through"] if t["glued"] == "proposed"),
           "a connection that runs through the proposed pair says so and points at it")
        ok(len(c["heldout_auc"]["combination"]) == 5 and "folds_combination_higher" in c["heldout_auc"], "the held-out check on the author's own links is run and recorded")

        print("On the page")
        pay = lab.blend_payload(home, blend)
        cn = pay["connect"]
        ok(cn and cn["file"] == counts_f.name and len(cn["items"]) == len(g["connections"]) and not cn["lost"], "the newest run is read and placed on the join", str(cn and cn.keys()))
        ok(all(isinstance(it["a"], int) and isinstance(it["b"], int) for it in cn["items"]), "every connection's two notes are dots of the join")
        q = next(k for k, p in enumerate(g["proposed"]) if p["a"] == "note:Xnote 1.md")
        lab.add_proposed_mark(home, counts_f.name, str(q), "same", when="2026-11-16T00:00:10Z")
        last = json.loads(mf.read_text().splitlines()[-1])
        ok(last["of"] == "proposed" and last["mark"] == "same" and last["by"] == status.RUNNER, "Same thing on a proposed pair is one line in the marks file")
        ok(lab.blend_payload(home, blend)["connect"]["proposed"][q]["mark"] == "same", "the page shows the mark")
        ok(vb.read_marks(mf, x, y).get(("note:Xnote 1.md", "note:Ynote 1.md")) == "same", "the join reads it as the same thing, so Join again glues it")
        ok(lab.blend_payload(home, blend)["stale_join"], "the page says the marks are newer than the join")
        for label, args in (("a word that is not a mark here", (counts_f.name, str(q), "related")), ("a pair not in the run", (counts_f.name, "999", "same")),
                            ("a file that is not a connections run", (blend, "0", "same"))):
            size = mf.stat().st_size
            try:
                lab.add_proposed_mark(home, *args)
                ok(False, "refused: " + label)
            except (LookupError, ValueError):
                ok(mf.stat().st_size == size, "refused, nothing added: " + label)

        print("Server")
        sf = td / "studies.json"
        sf.write_text(json.dumps([dict(name="study", home=str(home), added="2026-11-16")]))
        bf = td / "brains.json"
        bf.write_text(json.dumps([dict(name="X", home=str(x), added="2026-11-16"), dict(name="Y", home=str(y), added="2026-11-16")]))
        token = "t" * 48
        srv = server.create_server(token, 0, studies=str(sf), brains=str(bf), opener=lambda p: None)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def call(method, path, body=None, tok=token):
                cx = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=60)
                h = {"Host": f"127.0.0.1:{srv.server_port}"}
                if tok:
                    h["X-Toolkit-Token"] = tok
                if body is not None:
                    h["Content-Type"] = "application/json"
                cx.request(method, path, body=None if body is None else json.dumps(body).encode(), headers=h)
                rr = cx.getresponse(); raw = rr.read(); cx.close()
                return rr.status, json.loads(raw)
            sid = status.read_studies(sf)[0]["id"]
            bx = [b["id"] for b in lab.brains_on_disk(bf)]
            code, pv = call("GET", f"/api/connect/preview?study={sid}&a={bx[0]}&b={bx[1]}")
            ok(code == 200 and "vault_connect.py" in pv["command"] and "--marks" in pv["command"], "the exact command is shown before anything runs")
            ok(call("POST", "/api/mark-proposed", {"study": sid, "file": counts_f.name, "n": str(q), "mark": "no"}, tok=None)[0] == 403, "a mark needs the session token")
            code, _ = call("POST", "/api/mark-proposed", {"study": sid, "file": counts_f.name, "n": str(q), "mark": "no"})
            ok(code == 200 and vb.read_marks(mf, x, y).get(("note:Xnote 1.md", "note:Ynote 1.md")) == "no", "Not the same through the server is recorded, newest mark wins")
        finally:
            srv.shutdown(); srv.server_close()

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for gd, l in cases if not gd]
    print(f"connections tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
