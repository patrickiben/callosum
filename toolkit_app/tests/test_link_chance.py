#!/usr/bin/env python3
"""Known-answer tests for the link chance (link_chance.py), on planted vaults only, in a temporary study home holding
unchanged copies of the study's reader, baseline, blend test and the baseline's rules file. No real vault is read.

    python3 -B tests/test_link_chance.py
"""
import sys

sys.dont_write_bytecode = True

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import link_chance as lc   # noqa: E402
import vault_similar as vs  # noqa: E402
import vault_blend as vb    # noqa: E402

CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
RULES = "baseline_prerun_2026-11-14.md"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def plant(folder, prefix, topics):
    """Notes in topic groups; each note links to the next one in its group, and shares the group's words."""
    folder.mkdir()
    for g, words in enumerate(topics):
        for k in range(6):
            name = f"{prefix}{g}{k}"
            nxt = f"[[{prefix}{g}{(k + 1) % 6}]]"
            (folder / f"{name}.md").write_text(f"{words} note {k} {nxt}\n")
    (folder / "README.md").write_text("Front page: " + " ".join(topics) + "\n")


def main():
    before = sorted(os.listdir(CF / "out"))
    with tempfile.TemporaryDirectory(prefix="toolkit_chance_") as td:
        td = Path(td).resolve()
        home = td / "study"
        (home / "out").mkdir(parents=True)
        for f in ("crossfield_bridge.py", "crossfield_baseline.py", "crossfield_blend.py"):
            shutil.copy2(CF / f, home / f)
        shutil.copy2(CF / "out" / RULES, home / "out" / RULES)
        x, y = td / "X", td / "Y"
        plant(x, "x", ["glutamate receptor synapse plasticity", "ocean tide moon gravity", "bread flour oven yeast"])
        plant(y, "y", ["receptor glutamate signaling synapse", "tide coast moon sea", "tax payment quarterly filing"])

        print("The script")
        r = subprocess.run([sys.executable, "-B", str(APP / "link_chance.py"), "--selftest"], capture_output=True, text=True, timeout=120)
        ok(r.returncode == 0 and "all 5 passed" in r.stdout, "its own known-answer tests pass", r.stdout + r.stderr)

        print("On planted vaults")
        cb, bl = vs.load(home)
        bd = vb.load_blend_test(home)
        res = lc.run(cb, bl, bd, x, y)
        ok(res["inside"]["pairs"] == 2 * (19 * 18 // 2) and res["inside"]["linked"] == 2 * 18,
           "inside pairs: every pair of each vault's 19 notes; linked: the planted 18 links in each vault", str(res["inside"]))
        ok(len(res["heldout"]) == 5 and all(0 <= h["combination"] <= 1 for h in res["heldout"]), "five held-out folds, each with an AUC")
        cross = res["cross"]
        ok(len(cross) == 18 * 18 and not any("README" in a or "README" in b for a, b, *_ in cross),
           "pairs across: 18 by 18; the front pages are left out", str(len(cross)))
        ok(all(0 <= c[2] <= 1 for c in cross), "every chance is between 0 and 1")
        topic = lambda nid: nid[len("note:x")]                    # "note:x01.md": the topic digit follows the vault letter
        same_topic = [c[2] for c in cross if topic(c[0]) == topic(c[1]) and topic(c[0]) in "01"]
        other = [c[2] for c in cross if topic(c[0]) != topic(c[1])]
        ok(same_topic and sum(same_topic) / len(same_topic) > sum(other) / len(other),
           "pairs across on the same planted topic get a higher chance than pairs on different topics")
        cal = res["calibration"]
        ok(sum(c["pairs"] for c in cal) == res["inside"]["pairs"], "the calibration table covers every held-out pair once")
        s = lc.summary(res)
        ok(set(s["coefficients"]) == {"intercept", "t", "ra", "deg"} and s["cross"]["pairs"] == 324, "the summary names the three scores and counts the pairs")
        ok(not any(str(a) in str(s) for a, *_ in cross[:5]), "the summary holds no note id or name")

    ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for c, l in cases if not c]
    print(f"link-chance tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
