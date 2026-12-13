#!/usr/bin/env python3
"""Known-answer tests for joining two vaults on the author's confirmations, each with a planted case.

Two planted vaults share nothing until one pair is marked same and one pair related. The indirect
links are then worked by hand and required from the study's own crossfield_blend.exact_cross_pairs.
Everything runs in a temporary study that holds unchanged copies of the study's scripts.

    python3 -B tests/test_join.py
"""
import sys

sys.dont_write_bytecode = True

import json
import os
import shutil
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import lab       # noqa: E402
import runs      # noqa: E402
import status    # noqa: E402

CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
RULES = "baseline_prerun_2026-11-14.md"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def main():
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_join_") as td:
        td = Path(td).resolve()
        home = td / "study"
        (home / "out").mkdir(parents=True)
        for f in ("crossfield_bridge.py", "crossfield_baseline.py", "crossfield_blend.py"):
            shutil.copy2(CF / f, home / f)
        shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
        p, q = td / "Chain_A", td / "Chain_B"
        p.mkdir(); q.mkdir()
        for name, text in (("Aone.md", "[[Atwo]]"), ("Atwo.md", "[[Athree]]"), ("Athree.md", "x"), ("Afour.md", "y")):
            (p / name).write_text(text)
        for name, text in (("Bone.md", "[[Btwo]]"), ("Btwo.md", "z"), ("Bthree.md", "w"), ("Bfour.md", "[[Bone]]")):
            (q / name).write_text(text)
        mf = lab.marks_path(home, p, q)
        ok(runs.marks_file(home, q, p) == mf, "the run and the page name the same marks file, whichever vault is first")
        line = lambda a, b, mark: json.dumps(dict(when="2026-11-15T00:00:00Z", by=status.RUNNER, run="planted", mark=mark,
                                                   pair=[[str(p), "note:" + a], [str(q), "note:" + b]])) + "\n"

        print("Before any confirmation")
        r0 = runs.blend_vaults(home, p, q, "20261115T000001Z")
        c0 = json.loads((home / r0["result"]).read_text())
        ok(r0["exit"] == 0 and c0["matches"] == 0 and c0["indirect"]["pairs"] == 0, "two vaults with nothing in common: no glue and no indirect link", r0["stdout"] + r0["stderr"])

        print("After one pair is marked same and one related")
        mf.write_text(line("Afour.md", "Bthree.md", "same") + line("Atwo.md", "Bone.md", "same") + line("Afour.md", "Bthree.md", "related"))
        pay0 = lab.blend_payload(home, Path(r0["result"]).name)
        ok(pay0["stale_join"] is True and pay0["pending"] == dict(same=1, related=1, withdrawn=0, glue_out=0), "the page knows the marks are newer than the join", str(pay0["pending"]))
        r1 = runs.blend_vaults(home, p, q, "20261115T000002Z")
        c1 = json.loads((home / r1["result"]).read_text())
        ok(r1["exit"] == 0 and c1["matches_confirmed"] == 1 and c1["matches_exact"] == 0 and c1["links_related"] == 1 and c1["joined"]["glued_classes"] == 1,
           "the join uses the newest mark of each pair: one confirmed identity, one related link", r1["stdout"] + r1["stderr"])
        ok(c1["indirect"] == dict(depth=3, pairs=9, by_distance={"0": 1, "1": 4, "2": 4, "3": 0}),
           "indirect links through the identity glue alone are the hand-worked answer: nine pairs", str(c1["indirect"]))
        ok(c1["indirect_with_related_links"]["pairs"] == 10 and c1["indirect_with_related_links"]["by_distance"]["1"] == 5,
           "the extension, with the related link carrying one step, adds exactly one pair")
        t = json.loads(Path(str(home / r1["result"]) + ".trace.json").read_text())
        ok(any(e["path"].endswith(mf.name) for e in t["inputs"]) and any(e["path"].endswith("crossfield_blend.py") for e in t["code"]),
           "the trace records the marks file as an input and the study's blend script as code")
        pay = lab.blend_payload(home, lab.vault_blends(home)[0]["file"])
        lab_ = lambda side, i: pay[side]["nodes"][i]["l"]
        ok([(lab_("a", g["a"]), lab_("b", g["b"]), g["confirmed"], g["kind"]) for g in pay["glue"]] == [("Atwo", "Bone", True, lab.CONFIRMED)],
           "the page draws the confirmed pair as glue and says who confirmed it")
        ok([(lab_("a", x), lab_("b", y)) for x, y in pay["links"]] == [("Afour", "Bthree")], "the related pair reaches the page as a link, not as glue")
        got = {(lab_("a", x), lab_("b", y)): k for x, y, k in pay["indirect"]["pairs"]}
        ok(got.get(("Aone", "Bfour")) == 2 and got.get(("Athree", "Btwo")) == 2 and got.get(("Atwo", "Bone")) == 0 and len(got) == 9 and ("Afour", "Bthree") not in got,
           "each indirect pair reaches the page on the right two notes with its distance")
        ok(pay["stale_join"] is False and pay["exact"] == 0 and pay["confirmed"] == 1, "after the join, the page shows it as up to date")

        print("Planted changes")
        with open(mf, "a") as f:
            f.write(line("Atwo.md", "Bone.md", "no"))                      # he withdraws the identity
        pay = lab.blend_payload(home, lab.vault_blends(home)[0]["file"])
        ok(pay["stale_join"] is True and pay["pending"]["withdrawn"] == 1 and pay["graph_trace"]["holds"] is False,
           "a withdrawn confirmation shows as pending, and the join's trace no longer holds", str(pay["pending"]))
        r2 = runs.blend_vaults(home, p, q, "20261115T000003Z")
        c2 = json.loads((home / r2["result"]).read_text())
        ok(c2["matches"] == 0 and c2["indirect"]["pairs"] == 0 and c2["indirect_with_related_links"]["pairs"] == 1,
           "joining again without the identity removes every indirect link through the glue; the related link alone still joins its two notes")
        with open(mf, "a") as f:
            f.write(line("Aone.md", "Nowhere.md", "same"))                 # a mark that names a note not in the vault
        r3 = runs.blend_vaults(home, p, q, "20261115T000004Z")
        c3 = json.loads((home / r3["result"]).read_text())
        ok(r3["exit"] == 0 and c3["marks_skipped"] == 1 and c3["matches"] == 0, "a mark naming a note that is not in the vault is counted and skipped, never glued")

        print("The author's word on exact glue pairs")
        x, y = td / "Vault_X", td / "Vault_Y"
        x.mkdir(); y.mkdir()
        for name, text in (("Alpha.md", "See [[Beta]] and arXiv:2101.00001."), ("Beta.md", "b"), ("Gamma.md", "Open [[Delta]]."), ("Mixed Case Note.md", "m")):
            (x / name).write_text(text)
        for name, text in (("Alpha.md", "a"), ("Delta.md", "d"), ("Omega.md", "https://arxiv.org/abs/2101.00001"), ("mixed case note.md", "m")):
            (y / name).write_text(text)
        j0 = runs.blend_vaults(home, x, y, "20261115T000010Z")
        name0 = Path(j0["result"]).name
        pay = lab.blend_payload(home, name0)
        lab2 = lambda side, i: pay[side]["nodes"][i]["l"]
        ok(len(pay["glue"]) == 4 and all(g["exact"] and g["mark"] is None for g in pay["glue"]), "four exact glue pairs reach the page, each unreviewed")
        pick = lambda a: next(g for g in pay["glue"] if lab2("a", g["a"]) == a)
        lab.add_glue_mark(home, name0, pick("Mixed Case Note")["n"], "no", when="2026-11-15T00:00:01Z")
        lab.add_glue_mark(home, name0, pick("Delta")["n"], "related", when="2026-11-15T00:00:02Z")
        lab.add_glue_mark(home, name0, pick("Alpha")["n"], "same", when="2026-11-15T00:00:03Z")
        mfx = lab.marks_path(home, x, y)
        last = json.loads(mfx.read_text().splitlines()[-1])
        ok(last["of"] == "glue" and last["mark"] == "same" and last["by"] == status.RUNNER and last["run"] == name0, "a word on a glue pair is one appended line that says it is about glue")
        pay = lab.blend_payload(home, name0)
        ok(pay["stale_join"] is True and pay["pending"]["glue_out"] == 2 and pay["pending"]["same"] == 1 and pick("Mixed Case Note")["mark"] == "no",
           "the page shows the marks on the glue and that the join is behind them", str(pay["pending"]))
        j1 = runs.blend_vaults(home, x, y, "20261115T000011Z")
        cj = json.loads((home / j1["result"]).read_text())
        ok(j1["exit"] == 0 and cj["matches"] == 2 and cj["exact_found"] == 4 and cj["exact_rejected_by_the_author"] == 1 and cj["exact_made_links_by_the_author"] == 1
           and cj["exact_confirmed_by_the_author"] == 1 and cj["exact_unreviewed"] == 1 and cj["links_related"] == 1,
           "joining again leaves out the rejected pair, makes the demoted pair a link, and counts one confirmed and one unreviewed", j1["stdout"])
        pay = lab.blend_payload(home, Path(j1["result"]).name)
        ok(sorted(lab2("a", g["a"]) for g in pay["glue"]) == ["2101.00001", "Alpha"] and pay["stale_join"] is False and [lab2("a", a) for a, _ in pay["links"]] == ["Delta"],
           "the new join's page shows two glue pairs, one link, and nothing pending")
        for label, args in (("a glue pair that is not in the join", (name0, "9", "no")), ("a file that is not a join", ("bridge_counts.json", "0", "no")), ("a mark that is not one", (name0, "0", "never"))):
            size = mfx.stat().st_size
            try:
                lab.add_glue_mark(home, *args)
                ok(False, "refused: " + label)
            except (LookupError, ValueError):
                ok(mfx.stat().st_size == size, "refused, nothing appended: " + label)

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for g, l in cases if not g]
    print(f"join tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
