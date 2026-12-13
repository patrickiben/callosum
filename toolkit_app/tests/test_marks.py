#!/usr/bin/env python3
"""Known-answer tests for marking similar-note candidates, each with a planted case.

Marks here are made on planted vaults in a temporary study. No real candidate is marked: a mark is
the author's own judgment, recorded under the author's name.

    python3 -B tests/test_marks.py
"""
import sys

sys.dont_write_bytecode = True

import http.client
import json
import os
import shutil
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
RULES = "baseline_prerun_2026-11-14.md"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def main():
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_marks_") as td:
        td = Path(td).resolve()
        home = td / "study"
        (home / "out").mkdir(parents=True)
        for f in ("crossfield_bridge.py", "crossfield_baseline.py"):
            shutil.copy2(CF / f, home / f)
        shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
        same = "glutamate receptor signaling cascade shapes synapse plasticity during learning"
        x, y = td / "Vault_X", td / "Vault_Y"
        x.mkdir(); y.mkdir()
        for n, t in (("Mitochondria.md", "Mitochondria produce energy through oxidative phosphorylation across the inner membrane."), ("Receptors.md", same), ("Cooking.md", "Bread needs flour and yeast.")):
            (x / n).write_text(t)
        for n, t in (("Cell power.md", "Oxidative phosphorylation across the mitochondria inner membrane produces energy for the cell."), ("Receptors.md", same), ("Sailing.md", "Wind fills the sail.")):
            (y / n).write_text(t)
        runs.blend_vaults(home, x, y, "20261115T000001Z")
        r1 = runs.similar_vaults(home, y, x, "20261115T000002Z")            # the run names the vaults in the other order
        run1 = Path(r1["result"]).name
        blend = lab.vault_blends(home)[0]["file"]
        cand = lambda: lab.blend_payload(home, blend)["similar"]["candidates"]
        by_title = lambda t: next(c for c in cand() if c["a_title"] == t)

        print("Marks")
        ok(all(c["mark"] is None for c in cand()) and len(cand()) == 2, "before any mark, both candidates are unmarked")
        mito = by_title("Mitochondria")
        lab.add_mark(home, run1, mito["n"], "same", when="2026-11-15T00:00:10Z")
        mf = lab.marks_path(home, x, y)
        first = mf.read_bytes()
        line = json.loads(first.decode().splitlines()[0])
        ok(line["mark"] == "same" and line["by"] == status.RUNNER and line["run"] == run1 and sorted(n for _, n in line["pair"]) == ["note:Cell power.md", "note:Mitochondria.md"],
           "a mark is one line: the mark, the author's name, the run, and the two notes", str(line))
        ok(by_title("Mitochondria")["mark"] == "same" and by_title("Receptors")["mark"] is None, "the page shows the mark on that candidate only")
        lab.add_mark(home, run1, mito["n"], "no", when="2026-11-15T00:00:20Z")
        ok(mf.read_bytes().startswith(first) and len(mf.read_text().splitlines()) == 2 and by_title("Mitochondria")["mark"] == "no",
           "a change of mind is a second line; the first line is untouched; the page shows the newest")
        lab.add_mark(home, run1, mito["n"], "unmarked", when="2026-11-15T00:00:30Z")
        ok(by_title("Mitochondria")["mark"] is None and len(mf.read_text().splitlines()) == 3, "clearing a mark is a third line, and the candidate reads as unmarked")
        lab.add_mark(home, run1, by_title("Receptors")["n"], "related")
        ok(mf.name == "vault_marks_Vault-X__Vault-Y.jsonl" and lab.marks_path(home, y, x) == mf, "one marks file for the pair, whichever vault is named first")

        print("Marks outlive a re-run")
        r2 = runs.similar_vaults(home, x, y, "20261115T000003Z")
        ok(r2["exit"] == 0 and by_title("Receptors")["mark"] == "related" and by_title("Mitochondria")["mark"] is None,
           "after the candidates are found again, each pair keeps its mark")
        with open(mf, "a") as f:
            f.write("not json\n")                                           # planted: a damaged line
        sim = lab.blend_payload(home, blend)["similar"]
        ok(sim["unreadable_marks"] == 1 and by_title("Receptors")["mark"] == "related", "a damaged line is counted and does not hide the other marks")

        print("Refusals")
        for label, args in (("a mark that is not one", (run1, "0", "great")), ("a candidate that is not in the run", (run1, "99", "same")),
                            ("a negative candidate number", (run1, "-1", "same")), ("a file that is not a run", ("bridge_counts.json", "0", "same")),
                            ("a path outside the study", ("../../x_counts.json", "0", "same"))):
            size = mf.stat().st_size
            try:
                lab.add_mark(home, *args)
                ok(False, "refused: " + label)
            except (LookupError, ValueError):
                ok(mf.stat().st_size == size, "refused, nothing appended: " + label)

        print("Open a note")
        p = lab.note_path(home, run1, mito["n"], "a")
        q = lab.note_path(home, run1, mito["n"], "b")
        ok({p.name, q.name} == {"Mitochondria.md", "Cell power.md"} and p.is_file() and q.is_file(), "each side of a candidate resolves to its own note file")
        for label, args in (("a side that is not one", (run1, mito["n"], "c")), ("a candidate that is not in the run", (run1, "42", "a"))):
            try:
                lab.note_path(home, *args)
                ok(False, "refused: " + label)
            except LookupError:
                ok(True, "refused: " + label)
        (x / "Mitochondria.md").unlink()
        try:
            lab.note_path(home, run1, mito["n"], "b" if p.name == "Cell power.md" else "a")
            ok(False, "a note that was deleted is refused")
        except LookupError:
            ok(True, "a note that was deleted is refused")
        (x / "Mitochondria.md").write_text("Mitochondria produce energy through oxidative phosphorylation across the inner membrane.")

        print("Server")
        sf = td / "studies.json"
        sf.write_text(json.dumps([dict(name="study", home=str(home), added="2026-11-15")]))
        opened, token = [], "t" * 48
        srv = server.create_server(token, 0, studies=str(sf), brains=str(td / "brains.json"), opener=lambda path: opened.append(str(path)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def call(path, body, tok=token):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_port, timeout=30)
                h = {"Content-Type": "application/json"}
                if tok:
                    h["X-Toolkit-Token"] = tok
                c.request("POST", path, body=json.dumps(body).encode(), headers=h)
                r = c.getresponse(); raw = r.read(); c.close()
                return r.status, json.loads(raw)
            sid = status.read_studies(sf)[0]["id"]
            run2 = Path(r2["result"]).name
            n = str(by_title("Mitochondria")["n"])
            ok(call("/api/mark", {"study": sid, "file": run2, "n": n, "mark": "same"}, tok=None)[0] == 403, "a mark needs the session token")
            code, _ = call("/api/mark", {"study": sid, "file": run2, "n": n, "mark": "same"})
            ok(code == 200 and by_title("Mitochondria")["mark"] == "same", "a mark through the server is recorded")
            ok(call("/api/mark", {"study": sid, "file": run2, "n": n, "mark": "perhaps"})[0] == 400, "the server refuses a mark that is not one")
            side = by_title("Mitochondria")["side_a"]
            code, _ = call("/api/open-note", {"study": sid, "file": run2, "n": n, "side": side})
            ok(code == 200 and len(opened) == 1 and opened[0].endswith("Vault_X/Mitochondria.md"), "Open asks to open exactly that note's file (a stand-in receives it; no app is launched here)", str(opened))
            ok(call("/api/open-note", {"study": sid, "file": run2, "n": "77", "side": "a"})[0] == 400 and len(opened) == 1, "Open refuses a candidate that is not in the run")
        finally:
            srv.shutdown(); srv.server_close()

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for g, l in cases if not g]
    print(f"marks tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
