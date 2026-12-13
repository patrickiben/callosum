#!/usr/bin/env python3
"""link_chance.py: the chance of a link between two notes, learned from the author's own links inside each brain,
carried to pairs across two brains.

The model: logit P(link | x) = b0 + b1 z(t) + b2 z(ra) + b3 z(deg), fitted by penalized maximum likelihood (Newton's method)
on every pair of notes inside each brain, both brains pooled: a pair he linked counts 1, a pair never linked 0.
  t    TF-IDF cosine of the two notes' texts with every [[link]] removed, over one corpus of both vaults' notes
       (the bar's measure; without link names, since a link's name in the text would give the answer away)
  ra   resource allocation in the join (his pushout, his marks applied): the sum over shared neighbors of 1/degree
  deg  ln((k_a + 1)(k_b + 1)), degrees in the join; for a pair he linked, its own link is taken out first
  z    each score standardized by the mean and spread over the training pairs
This ranks possible cross-map links using a fit to within-map pairs.
The scores have no established calibration for cross-map links or collaboration outcomes.
Front pages and names several notes share (vault_blend.unkeyed_names) are left out of the pairs across.

Checks it runs on his links before anything is reported: five-fold held-out AUC of the combination against text
alone (pairs split by hash; scores recomputed with each test fold's links hidden), and calibration on the held-out
pairs: in tenths of predicted chance, the mean prediction beside the share actually linked.

  link_chance.py --crossfield <study> --a <vault> --b <vault> [--marks M] [--confirm-one-to-one PRIVATE]   counts only
  link_chance.py --selftest
Standard library only. No external model or network. Writes nothing.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import bisect
import hashlib
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import vault_similar as vs  # noqa: E402
import vault_blend as vb    # noqa: E402
import vault_match as vm    # noqa: E402
import block_model as bm    # noqa: E402
import link_scores as ls    # noqa: E402

LINK = re.compile(r"\[\[[^\]]*\]\]")
SEED = "callosum-link-chance-2026-11-16"
COLS = ("t", "ra", "deg")
RIDGE = 1.0      # a penalty of 1/2 * RIDGE * (slope^2 summed) on the standardized slopes (not the intercept): it keeps the fit
                 # finite when one score separates linked from unlinked pairs perfectly; over thousands of pairs it is negligible


# ------------------------------------------------------------------ the regression
def solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c and M[c][c]:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def logit_fit(X, y, ridge=1e-6, iters=100):
    d = len(X[0]) + 1
    beta = [0.0] * d
    for _ in range(iters):
        g = [0.0] * d
        H = [[0.0] * d for _ in range(d)]
        for x, yy in zip(X, y):
            xx = [1.0] + x
            z = max(-30.0, min(30.0, sum(b * v for b, v in zip(beta, xx))))
            p = 1 / (1 + math.exp(-z))
            w = p * (1 - p)
            for a in range(d):
                g[a] += (yy - p) * xx[a]
                for c in range(a, d):
                    H[a][c] += w * xx[a] * xx[c]
        for a in range(d):
            for c in range(a):
                H[a][c] = H[c][a]
            if a:
                g[a] -= ridge * beta[a]
                H[a][a] += ridge
        step = solve(H, g)
        beta = [b + s for b, s in zip(beta, step)]
        if max(abs(s) for s in step) < 1e-10:
            break
    return beta


class Model:
    def __init__(self, rows, y):
        self.mu = {c: sum(r[c] for r in rows) / len(rows) for c in COLS}
        self.sd = {c: (math.sqrt(sum((r[c] - self.mu[c]) ** 2 for r in rows) / len(rows)) or 1.0) for c in COLS}
        self.beta = logit_fit([self.z(r) for r in rows], y, ridge=RIDGE)

    def z(self, r):
        return [(r[c] - self.mu[c]) / self.sd[c] for c in COLS]

    def chance(self, r):
        s = sum(b * v for b, v in zip(self.beta, [1.0] + self.z(r)))
        return 1 / (1 + math.exp(-max(-30.0, min(30.0, s))))


def calibration(pred, truth, bins=10):
    """In tenths of predicted chance (by rank): mean prediction and share actually linked."""
    pairs = sorted(zip(pred, truth))
    out = []
    for q in range(bins):
        part = pairs[q * len(pairs) // bins:(q + 1) * len(pairs) // bins]
        if part:
            out.append(dict(pairs=len(part), mean_chance=round(sum(p for p, _ in part) / len(part), 4),
                            share_linked=round(sum(t for _, t in part) / len(part), 4)))
    return out


# ------------------------------------------------------------------ the join and the scores
def build(cb, bl, bd, ra_root, rb_root, marks=None, extra_same=()):
    same, related, rejected = vb.split_marks(vb.read_marks(marks, ra_root, rb_root)) if marks else ([], [], [])
    same = list(same) + [x for x in extra_same if x not in set(same)]
    an, ae, bn, be, matches, joined, ex = vb.blend(cb, ra_root, rb_root, same, related, bd, rejected)
    P = ex["P"]
    adj = vb.joined_adjacency(P, ex["links"])
    side = {}
    for tag, root, nodes, edges in (("V", ra_root, an, ae), ("P", rb_root, bn, be)):
        ids, _, texts, _ = vm.note_texts(cb, bl, root)
        notes = set(ids)
        own = {(s, t) for s, t, kind in edges if kind == "links_to" and s in notes and t in notes and s != t}
        side[tag] = dict(ids=ids, texts=texts, node={i: P["find"]((tag, i)) for i in ids},
                         linked={tuple(sorted(p)) for p in own}, left_out=vm.not_keys(cb, root, ids))
    _, tf = bl.tfidf([bl.tokens(LINK.sub(" ", t)) for t in side["V"]["texts"] + side["P"]["texts"]])
    na = len(side["V"]["ids"])
    side["V"]["tf"] = dict(zip(side["V"]["ids"], tf[:na]))
    side["P"]["tf"] = dict(zip(side["P"]["ids"], tf[na:]))
    return adj, side, dict(glued=len(matches), related=len(related))


def scores(adj, ta, tb, ua, ub, present, bl):
    sc = ls.scores(adj, ua, ub)
    removed = int(bool(present) and ub in adj[ua] and ua in adj[ub])
    ka, kb = len(adj[ua]) - removed, len(adj[ub]) - removed
    return dict(t=bl.cosine(ta, tb), ra=(sc[1] if sc else 0.0), deg=math.log((ka + 1) * (kb + 1)))


def inside_pairs(side):
    out = []
    for tag in ("V", "P"):
        s = side[tag]
        ids = sorted(s["ids"])
        for x, a in enumerate(ids):
            for b in ids[x + 1:]:
                out.append((tag, a, b, 1 if (a, b) in s["linked"] else 0))
    return out


def hfold(tag, a, b):
    return int(hashlib.sha256(f"{SEED}|{tag}|{a}|{b}".encode()).hexdigest(), 16) % 5


def fold_for(side):
    """When the same pair exists on both sides of the join, hold out both observations together."""
    invert={node:key for key,node in side["V"]["node"].items()}
    def split(tag,a,b):
        if tag=="P":
            u,v=side[tag]["node"][a],side[tag]["node"][b]
            if u in invert and v in invert:
                return hfold("V",*sorted([invert[u],invert[v]]))
        return hfold(tag,a,b)
    return split


def heldout(adj, side, bl):
    split=fold_for(side)
    pairs = inside_pairs(side)
    preds, truths, per = [], [], []
    for f in range(5):
        hide = set()
        for tag, a, b, y in pairs:
            if y and split(tag, a, b) == f:
                u, v = side[tag]["node"][a], side[tag]["node"][b]
                hide |= {(u, v), (v, u)}
        tr = {u: {v for v in adj[u] if (u, v) not in hide} for u in list(adj)}
        for u in set(side["V"]["node"].values()) | set(side["P"]["node"].values()):
            tr.setdefault(u, set())

        def row(tag, a, b, y, test):
            s = side[tag]
            present = 1 if (y and not test) else 0
            return scores(tr, s["tf"][a], s["tf"][b], s["node"][a], s["node"][b], present, bl)
        train = [(row(tag, a, b, y, False), y) for tag, a, b, y in pairs if split(tag, a, b) != f]
        test = [(row(tag, a, b, y, True), y) for tag, a, b, y in pairs if split(tag, a, b) == f]
        m = Model([r for r, _ in train], [y for _, y in train])
        p = [m.chance(r) for r, _ in test]
        yt = [y for _, y in test]
        per.append(dict(combination=bm.auc([q for q, y in zip(p, yt) if y], [q for q, y in zip(p, yt) if not y]),
                        text_alone=bm.auc([r["t"] for r, y in test if y], [r["t"] for r, y in test if not y])))
        preds += p
        truths += yt
    return per, calibration(preds, truths)


def run(cb, bl, bd, ra_root, rb_root, marks=None, extra_same=()):
    adj, side, info = build(cb, bl, bd, ra_root, rb_root, marks, extra_same)
    per, cal = heldout(adj, side, bl)
    pairs = inside_pairs(side)
    rows = [scores(adj, side[tag]["tf"][a], side[tag]["tf"][b], side[tag]["node"][a], side[tag]["node"][b], y, bl) for tag, a, b, y in pairs]
    m = Model(rows, [y for *_, y in pairs])
    A, B = side["V"], side["P"]
    cross = []
    for i, a in enumerate(A["ids"]):
        if i in A["left_out"]:
            continue
        for j, b in enumerate(B["ids"]):
            if j in B["left_out"] or A["node"][a] == B["node"][b]:
                continue
            r = scores(adj, A["tf"][a], B["tf"][b], A["node"][a], B["node"][b], 0, bl)
            cross.append((a, b, m.chance(r), r["t"], B["node"][b] in adj[A["node"][a]]))
    return dict(model=m, heldout=per, calibration=cal, cross=cross, info=info,
                inside=dict(pairs=len(pairs), linked=sum(y for *_, y in pairs)))


def summary(res, bar=0.30, matcher=None):
    allc = res["cross"]
    cr = [c for c in allc if not c[4]]                      # candidates: pairs across not already linked in the join
    ps = sorted(c[2] for c in cr)
    n = len(ps)
    q = lambda f: round(ps[max(0, math.ceil(f * n) - 1)], 5)
    k = sum(1 for c in cr if c[3] >= bar)
    top = sorted(cr, key=lambda c: (-c[2], c[0], c[1]))[:k]
    out = dict(
        coefficients=dict(zip(("intercept",) + COLS, [round(b, 4) for b in res["model"].beta])),
        inside=res["inside"], join=res["info"],
        heldout_auc=dict(combination=[round(h["combination"], 4) for h in res["heldout"]], text_alone=[round(h["text_alone"], 4) for h in res["heldout"]],
                         folds_combination_higher=sum(1 for h in res["heldout"] if h["combination"] > h["text_alone"])),
        calibration_heldout=res["calibration"],
        cross=dict(pairs=len(allc), already_linked=len(allc) - n, candidates=n, median=q(0.5), p99=q(0.99), max=round(ps[-1], 5),
                   at_least={str(x): n - bisect.bisect_left(ps, x) for x in (0.05, 0.1, 0.25, 0.5)},
                   bar_pairs=k, top_k_also_bar=sum(1 for c in top if c[3] >= bar),
                   at_least_quarter_below_bar=sum(1 for c in cr if c[2] >= 0.25 and c[3] < bar)))
    if matcher is not None:
        out["cross"]["top_k_also_matcher_proposal"] = sum(1 for c in top if (c[0], c[1]) in matcher)
    return out


# ------------------------------------------------------------------ known-answer tests
def selftest():
    fails = []
    b = logit_fit([[0], [0], [0], [1], [1], [1]], [0, 0, 1, 0, 1, 1], ridge=0.0)
    if abs(b[0] - math.log(0.5)) > 1e-9 or abs(b[1] - 2 * math.log(2)) > 1e-9:
        fails.append(f"logistic fit: not a = ln 1/2, b = 2 ln 2 (worked by hand): {b}")
    X = [[0, 0], [0, 1], [1, 0], [1, 1], [0, 0], [1, 1]]
    y = [0, 0, 1, 1, 1, 0]
    b2 = logit_fit(X, y, ridge=0.0)
    grad = [sum((yy - 1 / (1 + math.exp(-(b2[0] + b2[1] * x[0] + b2[2] * x[1])))) * f(x) for x, yy in zip(X, y))
            for f in (lambda x: 1, lambda x: x[0], lambda x: x[1])]
    if any(abs(g) > 1e-9 for g in grad):
        fails.append(f"two scores: the likelihood is not flat at the fit: {grad}")
    adj = {"a": {"c", "d"}, "b": {"c", "d"}, "c": {"a", "b", "e"}, "d": {"a", "b"}, "e": {"c"}}
    r = scores(adj, {"x": 1.0}, {"x": 1.0}, "a", "b", 0, type("B", (), {"cosine": staticmethod(lambda u, v: 1.0)}))
    if abs(r["ra"] - (1 / 3 + 1 / 2)) > 1e-12 or abs(r["deg"] - math.log(9)) > 1e-12:
        fails.append(f"scores on a planted graph: ra should be 1/3 + 1/2 and deg ln 9 (worked by hand): {r}")
    r1 = scores({"a": {"b"}, "b": {"a"}}, {}, {}, "a", "b", 1, type("B", (), {"cosine": staticmethod(lambda u, v: 0.0)}))
    if abs(r1["deg"] - math.log(1)) > 1e-12:
        fails.append("a linked pair's own link is not taken out of its degrees")
    cal = calibration([0.1, 0.2, 0.3, 0.4], [0, 0, 1, 1], bins=2)
    if cal != [dict(pairs=2, mean_chance=0.15, share_linked=0.0), dict(pairs=2, mean_chance=0.35, share_linked=1.0)]:
        fails.append(f"calibration bins: {cal}")
    return fails, 5


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crossfield")
    ap.add_argument("--a")
    ap.add_argument("--b")
    ap.add_argument("--marks")
    ap.add_argument("--confirm-one-to-one", help="a matcher private file: its one-to-one proposals are treated as confirmed (a what-if)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    fails, n = selftest()
    if fails:
        print("KNOWN-ANSWER TEST FAILED:")
        print("\n".join("  " + f for f in fails))
        return 1
    print(f"known-answer tests: all {n} passed")
    if a.selftest:
        return 0
    cb, bl = vs.load(a.crossfield)
    bd = vb.load_blend_test(a.crossfield)
    ra_root, rb_root = Path(a.a).resolve(), Path(a.b).resolve()
    extra, matcher = (), None
    if a.confirm_one_to_one:
        p = json.loads(Path(a.confirm_one_to_one).read_text(encoding="utf-8"))
        prop = [(q["a"], q["b"], q["score"]) for q in p["proposed"]]
        extra = [(x, y) for x, y, _ in vm.one_to_one(prop)]
        matcher = {(x, y) for x, y, _ in prop}
    res = run(cb, bl, bd, ra_root, rb_root, a.marks, extra)
    out = summary(res, matcher=matcher)
    out["what_if_confirmed"] = len(extra)
    print(json.dumps(out, indent=1))
    print("counts only; nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
