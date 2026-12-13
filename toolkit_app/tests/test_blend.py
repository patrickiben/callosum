#!/usr/bin/env python3
"""Known-answer tests for blending two whole vaults, each with a planted case.

Every blend here runs on two small vaults this file writes in a temporary folder, in a temporary
study home. The study's own reader, crossfield_bridge.py, is copied there unchanged. Nothing is
written to a real study, and no real vault is blended: that run records the author as the runner.

    python3 -B tests/test_blend.py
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
import lab       # noqa: E402
import runs      # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
import server    # noqa: E402
import status    # noqa: E402

CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
SV = status.rt.SESSION_VAR
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def vault(root, files):
    root.mkdir(parents=True)
    for name, text in files.items():
        (root / name).write_text(text)
    return root


def main():
    if not (CF / "crossfield_bridge.py").is_file():
        ok(False, "the study's vault reader is on this Mac")
        return 1
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_blend_") as td:
        td = Path(td).resolve()
        home = td / "study"
        home.mkdir()
        shutil.copy2(CF / "crossfield_bridge.py", home / "crossfield_bridge.py")
        x = vault(td / "Vault_X", {"Alpha.md": "See [[Beta]] and arXiv:2101.00001.", "Beta.md": "b", "Gamma.md": "Open [[Delta]].",
                                    "Mixed Case Note.md": "m", "Alpha beta.md": "ab"})
        y = vault(td / "Vault Y", {"Alpha.md": "a", "Delta.md": "d", "Omega.md": "https://arxiv.org/abs/2101.00001",
                                   "mixed case note.md": "m", "Alphabeta.md": "ab", "Zeta.md": "doi 10.1234/abcd.efgh"})
        empty = td / "no_notes"
        empty.mkdir()

        print("The blend script")
        r = subprocess.run([sys.executable, "-B", str(APP / "vault_blend.py"), "--crossfield", str(home), "--selftest"], capture_output=True, text=True)
        ok(r.returncode == 0 and "known-answer tests: all 23 passed" in r.stdout, "its own planted-vault self-test passes (23 cases where the study has no blend script)", r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-B", str(APP / "vault_blend.py"), "--crossfield", str(home), "--a", str(x), "--b", str(y)], capture_output=True, text=True)
        ok(r.returncode == 0 and "identity glue: 4 pairs (4 exact, 0 confirmed" in r.stdout and "nothing written" in r.stdout and not (home / "out").exists(),
           "with no result paths it prints counts and writes nothing", r.stdout + r.stderr)

        print("A traced blend, as the app runs it")
        old = os.environ.get(SV)
        os.environ[SV] = "33333333-3333-4333-8333-333333333333"          # planted: the app runs inside a Claude Code session
        try:
            out = runs.blend_vaults(home, x, y, "20261115T000001Z")
        finally:
            os.environ.pop(SV, None) if old is None else os.environ.__setitem__(SV, old)
        counts = home / out["result"]
        ok(out["exit"] == 0 and counts.is_file() and (home / out["result"].replace("_counts", "_private")).is_file(),
           "the run exits 0 and writes both result files in the study's out folder", out["stdout"] + out["stderr"])
        tp = Path(str(counts) + ".trace.json")
        t = json.loads(tp.read_text()) if tp.exists() else {}
        ok(t.get("by") == status.RUNNER and t.get("by_session") is None, "the trace names the author as the runner, with no session id")
        trees = sorted(e["path"] for e in t.get("inputs", []) if "tree_sha256" in e)
        ok(trees == sorted([str(x), str(y)]), "the trace records both vaults whole, as hashed folders", str(trees))
        ok(any(e["path"].endswith("vault_blend.py") for e in t.get("code", [])) and any(e["path"].endswith("crossfield_bridge.py") for e in t.get("code", [])),
           "the trace records the blend script and the study's reader as code")
        c = json.loads(counts.read_text())
        ok(c["matches"] == 4 and c["joined"]["nodes"] == 11 and c["a"]["nodes"] == 7 and c["b"]["nodes"] == 8, "the counts are the known answer: four shared items, 11 nodes when joined")
        ok("Alpha" not in counts.read_text().replace("Vault", ""), "the counts file holds no note name")

        print("The reader")
        vb = lab.vault_blends(home)
        ok(len(vb) == 1 and vb[0]["a_root"] == str(x) and vb[0]["b_root"] == str(y) and vb[0]["matches"] == 4, "the study lists one recorded blend of the pair")
        p = lab.blend_payload(home, vb[0]["file"])
        ok(len(p["glue"]) == 4 and len(p["a"]["nodes"]) == 7 and len(p["b"]["nodes"]) == 8 and p["problems"] == [], "the page's data: four shared items, both graphs whole, no problem")
        ok(p["bridges"] == [] and p["bridge_rule"] is False, "no bridge is drawn between two vaults: there is no rule for one")
        ok(p["graph_trace"] and p["graph_trace"]["holds"] is True, "the blend's trace holds")
        kinds = sorted(g["kind"] for g in p["glue"])
        ok(kinds == ["arxiv", "title: note file name", "title: note file name", "title: unresolved link name = title: note file name"],
           "each shared item says how it matched, in the script's words", str(kinds))
        for bad in ("../x_counts.json", "vault_blend_a__b_20261115T000001Z_private.json", "bridge_counts.json", ""):
            try:
                lab.blend_payload(home, bad)
                ok(False, f"refuses a file that is not a blend's counts file: {bad!r}")
            except LookupError:
                ok(True, f"refuses a file that is not a blend's counts file: {bad!r}")

        print("Planted changes and refusals")
        (y / "Delta.md").write_text("changed after the blend")
        p = lab.blend_payload(home, vb[0]["file"])
        ok(p["graph_trace"]["holds"] is False and any("CHANGED input folder" in f for f in p["graph_trace"]["findings"]),
           "a note changed after the blend: the trace no longer holds", str(p["graph_trace"]["findings"]))
        first = counts.read_bytes()
        out2 = runs.blend_vaults(home, x, y, "20261115T000002Z")
        vb = lab.vault_blends(home)
        ok(out2["exit"] == 0 and counts.read_bytes() == first and len(vb) == 1 and "000002Z" in vb[0]["file"],
           "blending again writes new files, keeps the first result untouched, and the page reads the newest")
        ok(lab.blend_payload(home, vb[0]["file"])["graph_trace"]["holds"] is True, "the new blend's trace holds")
        for label, args in (("the same time stamp twice", (x, y, "20261115T000002Z")), ("one folder picked twice", (x, x, "20261115T000003Z")),
                            ("a folder that is gone", (x, td / "gone", "20261115T000004Z")), ("a time stamp that is not one", (x, y, "now; rm -rf"))):
            try:
                runs.blend_vaults(home, *args)
                ok(False, "refused before anything runs: " + label)
            except ValueError:
                ok(True, "refused before anything runs: " + label)
        bare = td / "bare"
        bare.mkdir()
        try:
            runs.blend_vaults(bare, x, y, "20261115T000005Z")
            ok(False, "a study with no vault reader is refused")
        except ValueError:
            ok(not (bare / "out").exists(), "a study with no vault reader is refused, and nothing is written")

        print("The shelf")
        bf = td / "brains.json"
        b1 = lab.add_brain(x, "", bf, today="2026-11-15")
        ok(b1["name"] == "Vault X" and b1["notes_on_disk"] == 5, "a whole vault goes on the shelf under its folder's name, with its notes counted")
        for bad, why in ((x, "already"), (empty, "No Markdown notes"), (td / "gone", "Not a folder")):
            try:
                lab.add_brain(bad, "n", bf)
                ok(False, "the shelf refuses: " + why)
            except ValueError as e:
                ok(why in str(e), "the shelf refuses: " + why)

        print("Server")
        sf = td / "studies.json"
        sf.write_text(json.dumps([dict(name="study", home=str(home), added="2026-11-15")]))
        token, choice = "t" * 48, {"folder": str(y)}
        srv = server.create_server(token, 0, studies=str(sf), brains=str(bf), brain_picker=lambda: choice["folder"])
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def call(method, path, body=None, tok=token):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=60)
                h = {"X-Toolkit-Token": tok} if tok else {}
                if body is not None:
                    h["Content-Type"] = "application/json"
                c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=h)
                r = c.getresponse(); raw = r.read(); c.close()
                return r.status, json.loads(raw)
            sid = status.read_studies(sf)[0]["id"]
            code, ch = call("POST", "/api/brains/choose", {})
            code2, added = call("POST", "/api/brains/add", {"pending": ch["pending"], "name": ""})
            ok(code == 200 and code2 == 200 and added["name"] == "Vault Y" and len(json.loads(bf.read_text())) == 2, "Add a whole brain: the chosen folder lands on the shelf")
            ok(call("POST", "/api/brains/add", {"pending": ch["pending"], "name": "x"})[0] == 400, "a folder choice is used once only")
            ok(call("POST", "/api/blend", {"study": sid, "a": b1["id"], "b": added["id"], "stamp": "20261115T000009Z"}, tok=None)[0] == 403, "a blend needs the session token")
            ok(call("POST", "/api/blend", {"study": sid, "a": b1["id"], "b": "feedfeedfeedfeed", "stamp": "20261115T000009Z"})[0] == 400, "a brain that is not on the shelf cannot be blended")
            code, pv = call("GET", f"/api/blend/preview?study={sid}&a={b1['id']}&b={added['id']}")
            ok(code == 200 and status.RUNNER in pv["command"] and pv["stamp"] in pv["command"] and " run " in pv["command"], "the command is shown before it runs")
            code, run = call("POST", "/api/blend", {"study": sid, "a": b1["id"], "b": added["id"], "stamp": pv["stamp"]})
            ok(code == 200 and run["exit"] == 0 and (home / run["result"]).is_file(), "Blend through the server runs exactly that command")
            code, labd = call("GET", f"/api/lab?study={sid}")
            ok(code == 200 and labd["reader"] is True and len(labd["vault_blends"]) == 1 and len(labd["brains"]) == 2, "the laboratory lists the shelf and the newest blend")
            code, pay = call("GET", f"/api/lab/blend?study={sid}&file={labd['vault_blends'][0]['file']}")
            ok(code == 200 and len(pay["glue"]) == 4, "the blend's graph is served to the page")
            ok(call("GET", f"/api/lab/blend?study={sid}&file=../../etc")[0] == 400, "a file name outside the study's blends is refused")
        finally:
            srv.shutdown(); srv.server_close()

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [label for good, label in cases if not good]
    print(f"blend tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for label in failed:
        print("  failed: " + label)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
