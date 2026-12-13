#!/usr/bin/env python3
"""link_scores.py: the four link scores of the author's consilience-engine, as one function.

The engine's package has no callable link score. Its figure script, figures/lbd_roc.py, computes
four scores inline for every pair of terms two steps apart. These are the script's own lines:

    cn=adj[a]&adj[b]
    if not cn: continue
    AA=sum(1/math.log(deg[c]+1e-9) for c in cn if deg[c]>1)
    RA=sum(1/deg[c] for c in cn if deg[c]>0)
    JA=len(cn)/len(adj[a]|adj[b]); CN=len(cn)

on an undirected graph with one link per pair, where deg[t] = len(adj[t]). A pair is scored when
it is exactly two steps apart: not the same node, not directly linked, at least one shared neighbor.

`scores` and `two_steps` below restate those lines (approved by the author, 2026-11-15). Nothing
else is added. They are kept honest three ways, each run before any score is used:

  1. the lines above must still be in the engine's script, unchanged;
  2. the engine's own lines, run word for word on a small planted record set, must give the same
     rows as `scores`, bit for bit, and the same candidate pairs as `two_steps`;
  3. hand-worked answers on a planted graph, with a hub that must count for less.

  link_scores.py --selftest [--engine-script F]
  link_scores.py --reproduce RECORDS_DIR [--engine-script F]   the same comparison on the engine's cached PubMed records

Standard library only. No model, no network. Nothing is written.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import collections
import itertools
import json
import math
import tempfile
from pathlib import Path

ENGINE_SCRIPT = Path(__file__).resolve().parent.parent / "engine" / "lbd_roc.py"
NAMES = ("Adamic-Adar", "Resource allocation", "Jaccard", "Common neighbors")       # the order of a `scores` result
ORDER_BY = 1                                                                         # resource allocation: the best in the engine's own dated test
HIS_LINES = ("cn=adj[a]&adj[b]",
             "if not cn: continue",
             "AA=sum(1/math.log(deg[c]+1e-9) for c in cn if deg[c]>1)",
             "RA=sum(1/deg[c] for c in cn if deg[c]>0)",
             "JA=len(cn)/len(adj[a]|adj[b]); CN=len(cn)")
BLOCK_START, BLOCK_END = "CUTOFF,POST_HI", "rows.append("


def scores(adj, a, b):
    """(Adamic-Adar, resource allocation, Jaccard, common neighbors) for one pair, or None when the pair shares no neighbor."""
    cn = adj[a] & adj[b]
    if not cn:
        return None
    AA = sum(1 / math.log(len(adj[c]) + 1e-9) for c in cn if len(adj[c]) > 1)
    RA = sum(1 / len(adj[c]) for c in cn if len(adj[c]) > 0)
    JA = len(cn) / len(adj[a] | adj[b]); CN = len(cn)
    return AA, RA, JA, CN


def two_steps(adj, a):
    """The engine's candidate rule for one node: every node reached in two steps that is not the node and not linked to it."""
    two = set()
    for c in adj[a]:
        two |= adj[c]
    return {b for b in two if b != a and b not in adj[a]}


def source_check(engine_script=None):
    """Problems, if any, with the engine's script as the source of these lines."""
    p = Path(engine_script or ENGINE_SCRIPT)
    if not p.is_file():
        return [f"the engine's figure script is not on disk: {p}"]
    have = [line.strip() for line in p.read_text(encoding="utf-8").splitlines()]
    at, missing = 0, []
    for want in HIS_LINES:                                   # each line, unchanged, in order
        try:
            at = have.index(want, at) + 1
        except ValueError:
            missing.append(want)
    return [f"the engine's script no longer holds this line as restated here: {m}" for m in missing]


def engine_rows(engine_script, records_dir):
    """Run the engine's own lines, word for word, on the records file in `records_dir`. Returns its namespace
    (rows, adj, cand, est, pc, MIN_POST). Only the block from its constants to its score rows is run: no plotting."""
    import hashlib
    if Path(engine_script or ENGINE_SCRIPT).resolve()==ENGINE_SCRIPT.resolve() and hashlib.sha256(ENGINE_SCRIPT.read_bytes()).hexdigest()!='22dd7f6d40b3157c69bc32564b499ec9699e04021f1a2fffa7ee738654b86fd3':
        raise ValueError("Bundled reference differs from the audited source.")
    src = Path(engine_script or ENGINE_SCRIPT).read_text(encoding="utf-8").splitlines()
    start = next(i for i, line in enumerate(src) if line.startswith(BLOCK_START))
    end = next(i for i, line in enumerate(src) if BLOCK_END in line)
    ns = dict(json=json, math=math, itertools=itertools, collections=collections, CDIR=str(records_dir))
    exec(compile("\n".join(src[start:end + 1]), str(engine_script or ENGINE_SCRIPT), "exec"), ns)
    return ns


def compare(engine_script, records_dir):
    """The engine's own rows against `scores`, and its candidate pairs against `two_steps`, on one records file."""
    ns = engine_rows(engine_script, records_dir)
    adj, cand, pc, min_post = ns["adj"], ns["cand"], ns["pc"], ns["MIN_POST"]
    mine = []
    for a, b in cand:                                        # the engine's own order of pairs
        s = scores(adj, a, b)
        if s is not None:
            mine.append(s + (1 if pc(a, b) >= min_post else 0,))
    my_cand = {(a, b) if a < b else (b, a) for a in ns["est"] for b in two_steps(adj, a)}
    return dict(rows=len(ns["rows"]), positives=sum(r[4] for r in ns["rows"]), rows_equal=mine == ns["rows"],
                candidates=len(cand), candidates_equal=my_cand == cand, terms=len(ns["est"]))


def planted_records():
    """A small record set in the engine's own format. Before the cutoff: a hub H joined to p, q and eight others;
    two small terms S and T each joined to r and s. After it: p with q, and r with s, written together often enough to count."""
    recs = []
    pair = lambda a, b, year, n: recs.extend(dict(y=year, m=[a, b]) for _ in range(n))
    for t in ["p", "q"] + ["x%d" % i for i in range(8)]:
        pair("H", t, 2010, 5)
    for mid in ("S", "T"):
        pair(mid, "r", 2011, 5)
        pair(mid, "s", 2011, 5)
    pair("p", "q", 2018, 3)
    pair("r", "s", 2019, 3)
    pair("Humans", "p", 2010, 9)                             # a term on the engine's stop list: it must stay out of the graph
    return recs


def selftest(engine_script=None):
    fails, n = [], 0
    # 1. hand-worked answers: a hub with ten links, and two small notes with two links each
    adj = collections.defaultdict(set)
    link = lambda a, b: (adj[a].add(b), adj[b].add(a))
    for t in ["p", "q"] + ["x%d" % i for i in range(8)]:
        link("H", t)
    for mid in ("S", "T"):
        link(mid, "r"); link(mid, "s")
    link("p", "U"); link("U", "q")                           # p and q also share U, which has two links
    hub = scores(adj, "x0", "x1")                            # share the hub only
    small = scores(adj, "r", "s")                            # share two small notes
    both = scores(adj, "p", "q")                             # share the hub and one small note
    want_hub = (1 / math.log(10 + 1e-9), 1 / 10, 1 / 1, 1)
    want_small = (2 / math.log(2 + 1e-9), 1.0, 2 / 2, 2)
    want_both = (1 / math.log(10 + 1e-9) + 1 / math.log(2 + 1e-9), 1 / 10 + 1 / 2, 2 / 2, 2)
    close = lambda got, want: got is not None and all(abs(g - w) < 1e-12 for g, w in zip(got, want))
    if not close(hub, want_hub):
        fails.append(f"a pair that shares only a hub with ten links: got {hub}")
    if not close(small, want_small):
        fails.append(f"a pair that shares two notes with two links each: got {small}")
    if not close(both, want_both):
        fails.append(f"a pair that shares the hub and one small note: got {both}")
    if not (small[1] > both[1] > hub[1]) or abs(both[1] - small[1] / 2 - hub[1]) > 1e-12:
        fails.append("the hub was not discounted: a shared hub must add one over its number of links")
    if both[3] != small[3] or both[1] >= small[1]:
        fails.append("two pairs with the same number of shared neighbors must differ when one of them runs through the hub")
    if scores(adj, "r", "x0") is not None:
        fails.append("a pair with no shared neighbor was scored")
    if two_steps(adj, "r") != {"s"} or two_steps(adj, "p") != {"q"} | {"x%d" % i for i in range(8)} or "H" in two_steps(adj, "p"):
        fails.append("the candidate rule did not return exactly the nodes two steps away and not linked")
    n += 7
    if not Path(engine_script or ENGINE_SCRIPT).is_file():
        return fails, n
    # 2. the engine's script still holds the restated lines
    src = source_check(engine_script)
    fails += src
    n += 1
    # 3. the engine's own lines, word for word, on a planted record set
    if not src:
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "lbd_pubmed_mglur.json").write_text(json.dumps(planted_records()), encoding="utf-8")
            try:
                c = compare(engine_script, td)
                ns = engine_rows(engine_script, td)
            except Exception as e:                           # the engine's block could not be run as it stands
                fails.append(f"the engine's own lines could not be run on the planted records: {type(e).__name__}: {e}")
                c = None
        if c is not None:
            if not c["rows_equal"]:
                fails.append("the restated scores differ from the engine's own rows on the planted records")
            if not c["candidates_equal"]:
                fails.append("the restated candidate rule differs from the engine's own candidate pairs on the planted records")
            # terms: H, p, q, eight x, S, T, r, s = 15. Rows: C(10, 2) = 45 pairs through the hub; r with s through S and T;
            # S with T through r and s: 47 rows, two of them positive
            if (c["rows"], c["positives"], c["terms"]) != (47, 2, 15):
                fails.append(f"the engine's own lines on the planted records: got {c['rows']} rows, {c['positives']} positives, {c['terms']} terms; expected 47, 2, 15")
            if "Humans" in ns["adj"]:
                fails.append("a stop-list term entered the planted graph")
            pos = sorted(r[:4] for r in ns["rows"] if r[4] == 1)
            if len(pos) != 2 or not close(pos[0], (1 / math.log(10 + 1e-9), 0.1, 1 / 1, 1)) or not close(pos[1], (2 / math.log(2 + 1e-9), 1.0, 1.0, 2)):
                fails.append(f"the engine's rows for the two planted later-linked pairs are not the hand-worked values: {pos}")
        n += 5
    return fails, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--engine-script", default=str(ENGINE_SCRIPT), help="the engine's figures/lbd_roc.py")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--reproduce", metavar="RECORDS_DIR", help="a folder that holds the engine's cached lbd_pubmed_mglur.json")
    a = ap.parse_args()
    fails, n = selftest(a.engine_script)
    if fails:
        print("KNOWN-ANSWER TEST FAILED:")
        print("\n".join("  " + f for f in fails))
        return 1
    print(f"known-answer tests: all {n} passed")
    if a.reproduce:
        c = compare(a.engine_script, a.reproduce)
        print(f"the engine's own lines on its cached records: {c['rows']} rows, {c['positives']} positives, {c['terms']} terms")
        print(f"restated scores equal the engine's rows, bit for bit: {c['rows_equal']}; restated candidate rule gives the same {c['candidates']} pairs: {c['candidates_equal']}")
        return 0 if c["rows_equal"] and c["candidates_equal"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
