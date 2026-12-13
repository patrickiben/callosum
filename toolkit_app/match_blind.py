#!/usr/bin/env python3
"""match_blind.py: the blind marking list that tests whether the matcher beats the TF-IDF bar; after the author's
marks, the comparison and the probability curve.

Rules fixed before this script existed: out/match_blind_prerun_2026-11-16.md in the study's home (its box gives
the population file, the two seeds, alpha, and the two minimums). Every rule below follows that file.

  match_blind.py build --home <study> --rules <prerun> --list L --key K --counts C   writes the list, the key, counts (no titles)
  match_blind.py score --home <study> --rules <prerun> --list L --key K --out R       only after his marks; counts only
  match_blind.py --selftest

Arms: the k pairs with the highest model score and the k pairs at or above the TF-IDF bar (k = how many pairs
reach the bar); shown are the pairs on exactly one list (M, model only; T, TF-IDF only) and as many random pairs
on neither list (R). The list shows titles and paths, never a score, rank or arm.
(b) The model beats the bar if M's share of yes (same or connected) is higher than T's by a one-sided Fisher
exact test at alpha. (c) The probability = a logistic curve of yes on the model score, fitted on the marked items
of M and R only, when they hold at least the minimum number of yes and of no.

Standard library only. No model, no network.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

MARKS = ("same", "connected", "no")
ITEM_RE = re.compile(r"^## Item (\d+) \[([0-9a-f]{8})\]\s*$", re.M)
CALL_RE = re.compile(r"^\s*-?\s*\**Your call:\**\s*(.*)$", re.M | re.I)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def h(seed, a, b):
    return hashlib.sha256(f"{seed}|{a}|{b}".encode("utf-8")).hexdigest()


def read_box(path):
    m = re.search(r"^```matchblind\n(.*?)^```", Path(path).read_text(encoding="utf-8"), re.M | re.S)
    if not m:
        sys.exit("STOP: the rules file has no matchblind box; nothing written")
    box = dict(ln.split(":", 1) for ln in m.group(1).strip().splitlines())
    box = {k.strip(): v.strip() for k, v in box.items()}
    need = ("population", "random_seed", "shuffle_seed", "alpha", "min_marked_per_arm", "min_yes_and_no_for_curve")
    if sorted(box) != sorted(need):
        sys.exit(f"STOP: the rules box must hold exactly {need}; nothing written")
    box["alpha"] = float(box["alpha"])
    box["min_marked_per_arm"] = int(box["min_marked_per_arm"])
    box["min_yes_and_no_for_curve"] = int(box["min_yes_and_no_for_curve"])
    return box


# ------------------------------------------------------------------ the arms and the list
def arms(ap, bar, random_seed, shuffle_seed):
    """ap: the matcher's all_pairs block. Returns the items, in list order: dicts with code, arm, a, b, titles, scores."""
    a_ids, b_ids, pairs = ap["a_ids"], ap["b_ids"], ap["pairs"]
    k = sum(1 for p in pairs if p[3] >= bar)
    model_list = sorted(pairs, key=lambda p: (-p[2], a_ids[p[0]], b_ids[p[1]]))[:k]
    mset = {(p[0], p[1]) for p in model_list}
    tset = {(p[0], p[1]) for p in pairs if p[3] >= bar}
    by = {(p[0], p[1]): p for p in pairs}
    m_only = sorted(mset - tset)
    t_only = sorted(tset - mset)
    rest = sorted((p for p in pairs if (p[0], p[1]) not in mset | tset), key=lambda p: h(random_seed, a_ids[p[0]], b_ids[p[1]]))
    r = [(p[0], p[1]) for p in rest[:len(m_only)]]
    items = []
    for arm, keys in (("M", m_only), ("T", t_only), ("R", r)):
        for i, j in keys:
            p = by[(i, j)]
            sh = h(shuffle_seed, a_ids[i], b_ids[j])
            items.append(dict(code=sh[:8], order=sh, arm=arm, a=a_ids[i], b=b_ids[j], a_title=ap["a_titles"][i],
                              b_title=ap["b_titles"][j], model=p[2], tfidf=p[3]))
    items.sort(key=lambda x: x["order"])
    if len({x["code"] for x in items}) != len(items):
        sys.exit("STOP: two items share a code; nothing written")
    return items, dict(k=k, on_both_lists=len(mset & tset), model_only=len(m_only), tfidf_only=len(t_only), random=len(r))


def render(items, names):
    L = [f"# Callosum: pairs of notes to judge, one from {names[0]} and one from {names[1]}", "",
         "Each item is a pair of notes. They come from two ways of finding pairs and from a random draw, shuffled. "
         "Nothing here says which way found an item.", "",
         'After "Your call:", write **same** (they are the same thing), **connected**, or **no** (not connected). '
         "Leave it blank to skip. Keep each \"## Item\" heading as it is.", ""]
    for pos, x in enumerate(items, 1):
        L += [f"## Item {pos} [{x['code']}]", "",
              f"- {names[0]}: **{x['a_title']}** (`{x['a'][len('note:'):]}`)",
              f"- {names[1]}: **{x['b_title']}** (`{x['b'][len('note:'):]}`)",
              "- **Your call:** ", ""]
    return "\n".join(L)


def parse_marks(text):
    """{code: 'same' | 'connected' | 'no' | None (blank) | 'unclear'}"""
    heads = list(ITEM_RE.finditer(text))
    out = {}
    for n, m in enumerate(heads):
        part = text[m.end(): heads[n + 1].start() if n + 1 < len(heads) else len(text)]
        c = CALL_RE.search(part)
        w = re.findall(r"[a-z]+", (c.group(1) if c else "").lower())
        if not w:
            out[m.group(2)] = None
        elif w[0] == "same":
            out[m.group(2)] = "same"
        elif w[0].startswith("connect"):
            out[m.group(2)] = "connected"
        elif w[0] in ("no", "not"):
            out[m.group(2)] = "no"
        else:
            out[m.group(2)] = "unclear"
    return out


# ------------------------------------------------------------------ (b) the comparison
def fisher_greater(a, n1, c, n2):
    """One-sided Fisher exact p: the chance, with the total of yes fixed, that the first group has a or more yes."""
    t, N = a + c, n1 + n2
    hi = min(t, n1)
    return sum(math.comb(n1, x) * math.comb(n2, t - x) for x in range(a, hi + 1)) / math.comb(N, t)


def compare(key, marks, alpha, min_marked):
    res = {}
    for arm in ("M", "T", "R"):
        codes = [c for c, v in key.items() if v["arm"] == arm]
        got = [marks.get(c) for c in codes]
        r = dict(items=len(codes), same=got.count("same"), connected=got.count("connected"), no=got.count("no"),
                 unmarked=got.count(None), unclear=got.count("unclear"))
        r["yes"] = r["same"] + r["connected"]
        r["marked"] = r["yes"] + r["no"]
        r["share_yes"] = r["yes"] / r["marked"] if r["marked"] else None
        res[arm] = r
    m, t = res["M"], res["T"]
    if m["marked"] < min_marked or t["marked"] < min_marked:
        verdict, pm, pt = "not enough marks to say", None, None
    else:
        pm = fisher_greater(m["yes"], m["marked"], t["yes"], t["marked"])
        pt = fisher_greater(t["yes"], t["marked"], m["yes"], m["marked"])
        verdict = ("the model beats the TF-IDF bar on these marks" if pm <= alpha else
                   "not shown: the model's share of yes is not higher than the bar's by the test (this is not 'no difference')")
    return dict(arms=res, p_model_higher=pm, p_bar_higher=pt, alpha=alpha, verdict=verdict)


# ------------------------------------------------------------------ (c) the probability curve
def logistic_fit(xs, ys, iters=100):
    """Maximum-likelihood a, b of P(y=1 | x) = 1 / (1 + exp(-(a + b x))), by Newton's method; None with a reason
    when the maximum does not exist (marks separate perfectly by score) or the fit does not settle."""
    if len(set(ys)) < 2:
        return None, "all marks are the same"
    xs0 = sorted(x for x, y in zip(xs, ys) if y == 0)
    xs1 = sorted(x for x, y in zip(xs, ys) if y == 1)
    if xs0[-1] < xs1[0] or xs1[-1] < xs0[0]:
        return None, "the marks separate perfectly by score, so no curve has a maximum likelihood"
    a = b = 0.0
    for _ in range(iters):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for x, y in zip(xs, ys):
            p = 1 / (1 + math.exp(-(a + b * x)))
            w = p * (1 - p)
            g0 += y - p
            g1 += (y - p) * x
            h00 += w
            h01 += w * x
            h11 += w * x * x
        det = h00 * h11 - h01 * h01
        if det <= 0:
            return None, "the fit has no unique answer"
        da = (h11 * g0 - h01 * g1) / det
        db = (h00 * g1 - h01 * g0) / det
        a, b = a + da, b + db
        if abs(da) < 1e-12 and abs(db) < 1e-12:
            return (a, b), None
    return None, "the fit did not settle"


def curve(key, marks, min_each, cutoff):
    pts = [(v["model"], 1 if marks.get(c) in ("same", "connected") else 0) for c, v in key.items()
           if v["arm"] in ("M", "R") and marks.get(c) in MARKS]
    yes = sum(y for _, y in pts)
    out = dict(fitted_on="marked items of arms M and R", items=len(pts), yes=yes, no=len(pts) - yes)
    if yes < min_each or len(pts) - yes < min_each:
        out["curve"] = None
        out["why"] = f"not enough marks for a curve (needs {min_each} yes and {min_each} no); no number is called a probability"
        return out
    fit, why = logistic_fit([x for x, _ in pts], [y for _, y in pts])
    if fit is None:
        out["curve"], out["why"] = None, why
        return out
    a, b = fit
    P = lambda s: 1 / (1 + math.exp(-(a + b * s)))
    pts.sort()
    thirds = []
    for q in range(3):
        part = pts[q * len(pts) // 3:(q + 1) * len(pts) // 3]
        if part:
            thirds.append(dict(scores=[round(part[0][0], 4), round(part[-1][0], 4)], items=len(part),
                               share_yes_marked=round(sum(y for _, y in part) / len(part), 3),
                               curve_average=round(sum(P(x) for x, _ in part) / len(part), 3)))
    out["curve"] = dict(a=a, b=b, at_cutoff=round(P(cutoff), 4), at={f"{s:.2f}": round(P(s), 4) for s in (0.80, 0.85, 0.90, 0.95)},
                        half_at=round(-a / b, 4) if b else None, check_by_thirds=thirds)
    return out


# ------------------------------------------------------------------ known-answer tests
def selftest():
    fails = []
    if abs(fisher_greater(3, 3, 0, 3) - 1 / 20) > 1e-15 or abs(fisher_greater(2, 3, 1, 3) - 10 / 20) > 1e-15:
        fails.append("Fisher's exact test: not the hand-worked values 1/20 and 10/20")
    fit, _ = logistic_fit([0, 0, 0, 1, 1, 1], [0, 0, 1, 0, 1, 1])        # by hand: P(yes|0) = 1/3, P(yes|1) = 2/3
    if not fit or abs(fit[0] - math.log(0.5)) > 1e-9 or abs(fit[1] - 2 * math.log(2)) > 1e-9:
        fails.append(f"logistic fit: not a = ln(1/2), b = 2 ln 2: {fit}")
    if logistic_fit([0, 1, 2], [0, 1, 1])[0] is not None or logistic_fit([0, 1], [1, 1])[0] is not None:
        fails.append("a curve is given when the marks separate perfectly or are all alike")
    txt = ("## Item 1 [aaaaaaaa]\n- **Your call:** same\n\n## Item 2 [bbbbbbbb]\n- **Your call:** Connected, loosely\n\n"
           "## Item 3 [cccccccc]\n- **Your call:** \n\n## Item 4 [dddddddd]\n- **Your call:** not really\n\n## Item 5 [eeeeeeee]\n- **Your call:** maybe\n")
    if parse_marks(txt) != dict(aaaaaaaa="same", bbbbbbbb="connected", cccccccc=None, dddddddd="no", eeeeeeee="unclear"):
        fails.append(f"marks read wrongly: {parse_marks(txt)}")
    ap = dict(a_ids=["note:a0", "note:a1", "note:a2"], b_ids=["note:b0", "note:b1", "note:b2"], a_titles=["A0", "A1", "A2"],
              b_titles=["B0", "B1", "B2"],
              pairs=[[0, 0, .9, .5], [0, 1, .8, .1], [0, 2, .3, .0], [1, 0, .2, .4], [1, 1, .7, .0], [1, 2, .1, .0],
                     [2, 0, .6, .0], [2, 1, .5, .0], [2, 2, .4, .35]])
    items, n = arms(ap, 0.3, "r", "s")                                    # k = 3; model's top 3: (0,0) (0,1) (1,1); bar: (0,0) (1,0) (2,2)
    got = {(x["a"], x["b"]): x["arm"] for x in items}
    if n != dict(k=3, on_both_lists=1, model_only=2, tfidf_only=2, random=2) or \
            sorted(k for k, v in got.items() if v == "M") != [("note:a0", "note:b1"), ("note:a1", "note:b1")] or \
            sorted(k for k, v in got.items() if v == "T") != [("note:a1", "note:b0"), ("note:a2", "note:b2")] or \
            ("note:a0", "note:b0") in got:
        fails.append(f"arms on the planted pairs: {n}, {got}")
    ap2 = dict(ap, pairs=list(reversed(ap["pairs"])))
    if [x["code"] for x in arms(ap2, 0.3, "r", "s")[0]] != [x["code"] for x in items]:
        fails.append("the list depends on the order the pairs are given in")
    key = {f"m{i}": dict(arm="M", model=.9) for i in range(3)} | {f"t{i}": dict(arm="T", model=.8) for i in range(3)}
    res = compare(key, {"m0": "same", "m1": "connected", "m2": "same", "t0": "no", "t1": "no", "t2": "no"}, 0.05, 3)
    if res["arms"]["M"]["yes"] != 3 or abs(res["p_model_higher"] - 1 / 20) > 1e-15 or "beats" not in res["verdict"]:
        fails.append(f"the comparison on planted marks: {res}")
    if compare(key, {"m0": "same"}, 0.05, 3)["verdict"] != "not enough marks to say":
        fails.append("too few marks still gives a verdict")
    return fails, 8


# ------------------------------------------------------------------ run
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", nargs="?", choices=("build", "score"))
    ap.add_argument("--home")
    ap.add_argument("--rules")
    ap.add_argument("--list")
    ap.add_argument("--key")
    ap.add_argument("--counts")
    ap.add_argument("--out")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    fails, n = selftest()
    if fails:
        print("KNOWN-ANSWER TEST FAILED; nothing written:")
        print("\n".join("  " + f for f in fails))
        return 1
    print(f"known-answer tests: all {n} passed")
    if a.selftest or not a.what:
        return 0
    if not (a.home and a.rules and a.list and a.key):
        sys.exit("give --home, --rules, --list and --key")
    home = Path(a.home).resolve()
    box = read_box(a.rules)
    pop = home / box["population"]
    if a.what == "build":
        if not a.counts:
            sys.exit("give --counts")
        for p in (a.list, a.key, a.counts):
            if Path(p).exists():
                sys.exit(f"refusing to overwrite: {p}")
        priv = json.loads(pop.read_text(encoding="utf-8"))
        items, n_arms = arms(priv["all_pairs"], priv["bar"], box["random_seed"], box["shuffle_seed"])
        names = (Path(priv["a"]["root"]).name.replace("_", " "), Path(priv["b"]["root"]).name.replace("_", " "))
        Path(a.list).write_text(render(items, names) + "\n", encoding="utf-8")
        stamp = dict(rules_file=str(Path(a.rules).resolve()), rules_sha256=sha256(a.rules), population=str(pop), population_sha256=sha256(pop))
        Path(a.key).write_text(json.dumps(dict(stamp, key={x["code"]: dict(arm=x["arm"], a=x["a"], b=x["b"], model=x["model"], tfidf=x["tfidf"])
                                                           for x in items}), indent=1) + "\n", encoding="utf-8")
        Path(a.counts).write_text(json.dumps(dict(stamp, items=len(items), known_answer_tests=n, cutoff=priv["cutoff"], **n_arms), indent=1) + "\n",
                                  encoding="utf-8")
        print(f"list built: {len(items)} items ({n_arms['model_only']} model only, {n_arms['tfidf_only']} TF-IDF only, {n_arms['random']} random; "
              f"{n_arms['on_both_lists']} on both lists left out; k = {n_arms['k']})")
        return 0
    if not a.out:
        sys.exit("give --out")
    if Path(a.out).exists():
        sys.exit(f"refusing to overwrite: {a.out}")
    kd = json.loads(Path(a.key).read_text(encoding="utf-8"))
    if kd["rules_sha256"] != sha256(a.rules):
        sys.exit("STOP: the rules file changed after the list was built; nothing written")
    key = kd["key"]
    marks = parse_marks(Path(a.list).read_text(encoding="utf-8"))
    if set(marks) != set(key):
        sys.exit("STOP: the items in the list do not match the key (edited headings?); nothing written")
    if not any(m in MARKS for m in marks.values()):
        sys.exit("No marks yet: nothing to score.")
    priv_cut = json.loads(pop.read_text(encoding="utf-8"))["cutoff"]
    res = dict(rules_sha256=kd["rules_sha256"], population_sha256=kd["population_sha256"], known_answer_tests=n,
               comparison=compare(key, marks, box["alpha"], box["min_marked_per_arm"]),
               probability=curve(key, marks, box["min_yes_and_no_for_curve"], priv_cut))
    Path(a.out).write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(res["comparison"]["verdict"])
    print(f"written: {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
