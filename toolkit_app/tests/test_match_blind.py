#!/usr/bin/env python3
"""Known-answer tests for the matcher's blind marking list (match_blind.py), on a planted population only.

The population is a planted matcher result in a temporary study home: 20 notes on each side, so 400 pairs, with
scores set here. Nothing is written to a real study, and no real vault or result is read.

    python3 -B tests/test_match_blind.py
"""
import sys

sys.dont_write_bytecode = True

import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
SCRIPT = APP / "match_blind.py"
CF = Path(__file__).resolve().parent.parent.parent / "crossfield"
cases = []


def ok(cond, label, detail=""):
    cases.append((bool(cond), label))
    print(("  ok    " if cond else "  FAIL  ") + label + ("" if cond or not detail else f"\n        {detail}"))


def run(*args):
    return subprocess.run([sys.executable, "-B", str(SCRIPT), *map(str, args)], capture_output=True, text=True, timeout=120)


def score_of(i, j):
    """Planted scores: model and TF-IDF agree on some pairs and disagree on others."""
    u = int(hashlib.sha256(f"{i}|{j}".encode()).hexdigest(), 16)
    model = 0.5 + (u % 1000) / 2000                       # 0.5 to 1.0
    tfidf = ((u >> 20) % 1000) / 1000 * 0.6               # 0 to 0.6
    return model, tfidf


def main():
    before = sorted(os.listdir(CF / "out")) if (CF / "out").is_dir() else None
    with tempfile.TemporaryDirectory(prefix="toolkit_match_blind_") as td:
        home = Path(td).resolve() / "study"
        (home / "out").mkdir(parents=True)
        a_ids = [f"note:SB {i:02d}.md" for i in range(20)]
        b_ids = [f"note:mG {j:02d}.md" for j in range(20)]
        pairs = [[i, j, *score_of(i, j)] for i in range(20) for j in range(20)]
        priv = dict(cutoff=0.9, bar=0.3, a=dict(root="/x/Brain_A"), b=dict(root="/x/Brain_B"),
                    all_pairs=dict(a_ids=a_ids, b_ids=b_ids, a_titles=[f"Planted A{i}" for i in range(20)],
                                   b_titles=[f"Planted B{j}" for j in range(20)], pairs=pairs))
        (home / "out" / "pop.json").write_text(json.dumps(priv))
        rules = home / "out" / "rules.md"
        rules.write_text("Planted rules.\n\n```matchblind\npopulation: out/pop.json\nrandom_seed: r-seed\nshuffle_seed: s-seed\n"
                         "alpha: 0.05\nmin_marked_per_arm: 5\nmin_yes_and_no_for_curve: 5\n```\n")
        lst, key, counts, res = (home / "out" / n for n in ("list.md", "key.json", "counts.json", "result.json"))
        base = ["--home", home, "--rules", rules, "--list", lst, "--key", key]

        print("The script")
        r = run("--selftest")
        ok(r.returncode == 0 and "all 8 passed" in r.stdout, "its own known-answer tests pass", r.stdout + r.stderr)

        print("Building the list")
        r = run("build", *base, "--counts", counts)
        ok(r.returncode == 0 and lst.is_file() and key.is_file() and counts.is_file(), "it writes the list, the key and the counts", r.stdout + r.stderr)
        k = sum(1 for p in pairs if p[3] >= 0.3)
        mset = {(p[0], p[1]) for p in sorted(pairs, key=lambda p: (-p[2], a_ids[p[0]], b_ids[p[1]]))[:k]}
        tset = {(p[0], p[1]) for p in pairs if p[3] >= 0.3}
        c = json.loads(counts.read_text())
        ok(c["k"] == k and c["model_only"] == len(mset - tset) == c["tfidf_only"] and c["random"] == c["model_only"]
           and c["on_both_lists"] == len(mset & tset) and c["items"] == 3 * c["model_only"],
           "the arms have the sizes worked out here: k at the bar, model only, TF-IDF only, as many random", str(c))
        kd = json.loads(key.read_text())["key"]
        got = {(v["a"], v["b"]): v["arm"] for v in kd.values()}
        want_m = {(a_ids[i], b_ids[j]) for i, j in mset - tset}
        want_t = {(a_ids[i], b_ids[j]) for i, j in tset - mset}
        ok({p for p, v in got.items() if v == "M"} == want_m and {p for p, v in got.items() if v == "T"} == want_t,
           "the model-only and TF-IDF-only items are exactly the pairs on one list")
        ok(not any((a_ids.index(p[0]), b_ids.index(p[1])) in mset | tset for p, v in got.items() if v == "R"),
           "no random item is on either list")
        text = lst.read_text()
        ok(text.count("## Item ") == c["items"] and "Planted A" in text and not any(w in text.lower() for w in ("score", "rank", "arm", "tf-idf", "model")),
           "the list shows the titles and no score, rank, arm or method", text[:300])
        ok(not re.search(r"\d\.\d", text), "the list holds no number that looks like a score")
        ok(c["rules_sha256"] == hashlib.sha256(rules.read_bytes()).hexdigest() and "Planted" not in counts.read_text(),
           "the counts record the rules file's hash and hold no title")
        r = run("build", *base, "--counts", counts)
        ok(r.returncode != 0 and "refusing to overwrite" in r.stdout + r.stderr, "a built list is never overwritten")

        print("Scoring, only after marks")
        r = run("score", *base, "--out", res)
        ok(r.returncode != 0 and "No marks yet" in r.stdout + r.stderr and not res.exists(), "with no marks it scores nothing")
        # planted marks: every model-only item same, every TF-IDF-only item no, random items connected when their code starts 0-7
        # (by code, not by score, so yes and no overlap in score and the curve has a maximum)
        out_lines, cur = [], None
        for line in text.splitlines():
            if line.startswith("## Item "):
                cur = line.split("[")[1].rstrip("]")
            if line.startswith("- **Your call:**") and cur:
                arm = kd[cur]["arm"]
                mark = {"M": "same", "T": "no"}.get(arm) or ("connected" if cur[0] in "01234567" else "no (random)")
                line = "- **Your call:** " + mark
            out_lines.append(line)
        lst.write_text("\n".join(out_lines) + "\n")
        r = run("score", *base, "--out", res)
        ok(r.returncode == 0 and res.is_file(), "with marks it writes the result", r.stdout + r.stderr)
        if res.is_file():
            rr = json.loads(res.read_text())
            m, t = rr["comparison"]["arms"]["M"], rr["comparison"]["arms"]["T"]
            ok(m["yes"] == m["items"] and t["yes"] == 0 and "beats" in rr["comparison"]["verdict"] and rr["comparison"]["p_model_higher"] < 0.05,
               "all model-only items yes and all TF-IDF-only items no: the model beats the bar", str(rr["comparison"]))
            pr = rr["probability"]
            ok(pr["fitted_on"] == "marked items of arms M and R" and pr["items"] == m["items"] + rr["comparison"]["arms"]["R"]["marked"],
               "the curve is fitted on arms M and R only", str(pr)[:300])
            pts = [(v["model"], 1 if v["arm"] == "M" or c[0] in "01234567" else 0) for c, v in kd.items() if v["arm"] in ("M", "R")]
            import math
            cv = pr["curve"]
            ok(cv is not None and len(cv["check_by_thirds"]) == 3 and 0 < cv["at_cutoff"] < 1 and cv["b"] > 0,
               "the curve is fitted, rises with the score, and comes with its check by thirds", str(pr)[:400])
            if cv:
                grad = [sum((y - 1 / (1 + math.exp(-(cv["a"] + cv["b"] * x)))) * f(x) for x, y in pts) for f in (lambda x: 1, lambda x: x)]
                ok(all(abs(g) < 1e-8 for g in grad), "at the fitted curve the likelihood is flat: its two slopes are zero, worked out here", str(grad))
            ok("Planted" not in res.read_text(), "the result holds no title")
        r = run("score", *base, "--out", res)
        ok(r.returncode != 0 and "refusing to overwrite" in r.stdout + r.stderr, "a result is never overwritten")
        lst.write_text(lst.read_text().replace("## Item 1 [", "## Item 1 [0", 1))
        r = run("score", *base, "--out", home / "out" / "r2.json")
        ok(r.returncode != 0 and "STOP" in r.stdout + r.stderr, "an edited item heading stops the scoring")
        rules.write_text(rules.read_text() + "\nchanged\n")
        r = run("score", *base, "--out", home / "out" / "r3.json")
        ok(r.returncode != 0 and "rules file changed" in r.stdout + r.stderr, "a rules file changed after building stops the scoring")

    if before is not None:
        ok(sorted(os.listdir(CF / "out")) == before, "Crossfield's real out folder has the same files as before these tests")
    failed = [l for g, l in cases if not g]
    print(f"blind-list tests {'PASS' if not failed else 'FAIL'}: {len(cases) - len(failed)} of {len(cases)} cases behaved as required")
    for l in failed:
        print("  failed: " + l)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
