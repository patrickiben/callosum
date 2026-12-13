#!/usr/bin/env python3
"""Known-answer tests for similar-note candidates across two vaults, each with a planted case.

Every run here is on two small vaults this file writes in a temporary folder, in a temporary study
home that holds unchanged copies of the study's reader, its baseline, and the baseline's rules file.
Nothing is written to a real study, and no real vault is read.

    python3 -B tests/test_similar.py
"""
import sys

sys.dont_write_bytecode = True

import hashlib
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
RULES = "baseline_prerun_2026-11-14.md"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def study(td, name):
    home = td / name
    (home / "out").mkdir(parents=True)
    for f in ("crossfield_bridge.py", "crossfield_baseline.py"):
        shutil.copy2(CF / f, home / f)
    shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
    return home


def main():
    if not (CF / "crossfield_baseline.py").is_file() or not (CF / "out" / RULES).is_file():
        ok(False, "the study's baseline and its rules file are on this Mac")
        return 1
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_similar_") as td:
        td = Path(td).resolve()
        home = study(td, "study")
        same = "glutamate receptor signaling cascade shapes synapse plasticity during learning"
        x, y = td / "Vault_X", td / "Vault_Y"
        x.mkdir(); y.mkdir()
        for n, t in (("Mitochondria.md", "Mitochondria produce energy through oxidative phosphorylation across the inner membrane."), ("Receptors.md", same),
                     ("Cooking.md", "Bread needs flour, yeast, water, salt, and a hot oven."), ("Weak.md", "A synapse, a garden, a river, a mountain, a cloud, a forest, a lantern."), ("Empty.md", "")):
            (x / n).write_text(t)
        for n, t in (("Cell power.md", "Oxidative phosphorylation across the mitochondria inner membrane produces energy for the cell."), ("Receptors.md", same),
                     ("Sailing.md", "Wind fills the sail; the keel and the rope hold the boat near the harbor."), ("Nothing.md", "```\ncode only\n```")):
            (y / n).write_text(t)

        print("The script")
        r = subprocess.run([sys.executable, "-B", str(APP / "vault_similar.py"), "--crossfield", str(home), "--selftest"], capture_output=True, text=True)
        ok(r.returncode == 0 and "all 8 passed" in r.stdout, "its own planted-vault self-test passes", r.stdout + r.stderr)
        r = subprocess.run([sys.executable, "-B", str(APP / "vault_similar.py"), "--crossfield", str(home), "--a", str(x), "--b", str(y)], capture_output=True, text=True)
        ok(r.returncode == 0 and "candidates at or above 0.3: 2" in r.stdout and "nothing written" in r.stdout and sorted(os.listdir(home / "out")) == [RULES],
           "with no result paths it prints counts and writes nothing", r.stdout + r.stderr)
        ok("Mitochondria" not in r.stdout and "Receptors" not in r.stdout, "its printed output holds no note name")

        print("A traced run, as the app runs it")
        b1 = runs.blend_vaults(home, x, y, "20261115T000001Z")
        out = runs.similar_vaults(home, y, x, "20261115T000002Z")                 # planted: the vaults named in the other order
        counts = home / out["result"]
        ok(b1["exit"] == 0 and out["exit"] == 0 and counts.is_file(), "the run exits 0 and writes its result files", out["stdout"] + out["stderr"])
        t = json.loads(Path(str(counts) + ".trace.json").read_text())
        ok(t["by"] == status.RUNNER and t.get("by_session") is None, "the trace names the author as the runner")
        ins = [e["path"] for e in t["inputs"]]
        ok(sorted(e for e in ins if not e.endswith(".md")) == sorted([str(x), str(y)]) and any(e.endswith(RULES) for e in ins),
           "the trace records both vaults whole and the baseline's rules file", str(ins))
        code = [Path(e["path"]).name for e in t["code"]]
        ok(sorted(code) == ["crossfield_baseline.py", "crossfield_bridge.py", "vault_similar.py"], "the trace records the script, the reader, and the baseline as code", str(code))
        c = json.loads(counts.read_text())
        ok(c["candidates"] == 2 and c["pairs"] == 20 and c["threshold"] == 0.3 and c["rules_sha256"] == hashlib.sha256((home / "out" / RULES).read_bytes()).hexdigest(),
           "the counts are the known answer: two candidates among 20 pairs, at the baseline's threshold, with the rules file's hash")
        ctext = counts.read_text()
        ok("Mitochondria" not in ctext and "Receptors" not in ctext and "score" not in ctext, "the counts file holds no note name and no pair's score")
        priv = json.loads((home / out["result"].replace("_counts", "_private")).read_text())
        ok(all("score" in k for k in priv["candidates"]), "the private file keeps each pair's score, for the record")

        print("The reader")
        p = lab.blend_payload(home, lab.vault_blends(home)[0]["file"])
        sim = p["similar"]
        label = lambda side, i: p[side]["nodes"][i]["l"]
        got = sorted((label("a", k["a"]), label("b", k["b"])) for k in sim["candidates"])
        ok(got == [("Mitochondria", "Cell power"), ("Receptors", "Receptors")], "both candidates sit on the right notes of the blend, though the run named the vaults in the other order", str(got))
        ok(all(isinstance(k["score"], float) for k in sim["candidates"]) and "rank" not in json.dumps(p), "each candidate reaches the page with its plain similarity score")
        ok(all(len(k["words"]) == 5 and k["a_title"] and k["b_title"] for k in sim["candidates"]), "each candidate carries its two titles and the five words that drove it")
        scores = [k["score"] for k in sim["candidates"]]
        ok(scores == sorted(scores, reverse=True) and scores[0] == 1.0, "the page gets the candidates in score order, highest first", str(scores))
        ok(sim["trace"]["holds"] is True and p["problems"] == [] and p["baseline"] is True, "the run's trace holds, and no problem is reported")
        ok(len(lab.similar_runs(home)) == 1 and lab.laboratory(home)["recorded"] is False, "the study lists one similar-notes run")

        print("Planted changes and refusals")
        (x / "Cooking.md").write_text("changed after the run")
        ok(lab.blend_payload(home, lab.vault_blends(home)[0]["file"])["similar"]["trace"]["holds"] is False, "a note changed after the run: its trace no longer holds")
        home2 = study(td, "study2")
        rules = home2 / "out" / RULES
        rules.write_text(rules.read_text().replace("threshold: 0.30", "threshold: 0.25"))             # planted: the rules file no longer matches the script
        bad = runs.similar_vaults(home2, x, y, "20261115T000003Z")
        ok(bad["exit"] != 0 and "STOP" in bad["stderr"] + bad["stdout"] and sorted(os.listdir(home2 / "out")) == [RULES],
           "a rules file that disagrees with the baseline script stops the run: nothing written, no trace", bad["stdout"] + bad["stderr"])
        for label_, args in (("one folder picked twice", (x, x, "20261115T000004Z")), ("a folder that is gone", (x, td / "gone", "20261115T000005Z")),
                             ("a time stamp that is not one", (x, y, "$(reboot)")), ("the same time stamp twice", (y, x, "20261115T000002Z"))):
            try:
                runs.similar_vaults(home, *args)
                ok(False, "refused before anything runs: " + label_)
            except ValueError:
                ok(True, "refused before anything runs: " + label_)
        bare = td / "bare"
        bare.mkdir()
        try:
            runs.similar_vaults(bare, x, y, "20261115T000006Z")
            ok(False, "a study with no baseline is refused")
        except ValueError:
            ok(not (bare / "out").exists(), "a study with no baseline is refused, and nothing is written")

        print("Server")
        sf, bf = td / "studies.json", td / "brains.json"
        sf.write_text(json.dumps([dict(name="study", home=str(home), added="2026-11-15")]))
        bx, by = lab.add_brain(x, "", bf), lab.add_brain(y, "", bf)
        token = "t" * 48
        srv = server.create_server(token, 0, studies=str(sf), brains=str(bf))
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
            ok(call("POST", "/api/similar", {"study": sid, "a": bx["id"], "b": by["id"], "stamp": "20261115T000009Z"}, tok=None)[0] == 403, "the run needs the session token")
            code, pv = call("GET", f"/api/similar/preview?study={sid}&a={bx['id']}&b={by['id']}")
            ok(code == 200 and "vault_similar.py" in pv["command"] and status.RUNNER in pv["command"] and pv["stamp"] in pv["command"], "the command is shown before it runs")
            code, run = call("POST", "/api/similar", {"study": sid, "a": bx["id"], "b": by["id"], "stamp": pv["stamp"]})
            ok(code == 200 and run["exit"] == 0, "the run through the server exits 0", str(run)[:300])
            code, pay = call("GET", f"/api/lab/blend?study={sid}&file={lab.vault_blends(home)[0]['file']}")
            ok(code == 200 and len(pay["similar"]["candidates"]) == 2 and pay["similar"]["trace"]["holds"] is True, "the blend's page data now carries the newest candidates, and their trace holds")
        finally:
            srv.shutdown(); srv.server_close()

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for g, l in cases if not g]
    print(f"similar-notes tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
