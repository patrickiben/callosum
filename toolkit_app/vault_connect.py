#!/usr/bin/env python3
"""vault_connect.py: connections across two whole vaults, most likely first, for the author to explore.

Every step is a function already tested elsewhere, used unchanged:
 1. Proposed same-thing pairs: plain wording (vault_similar.similar, the baseline's measure and cutoff) at or above
    the cutoff, where each note is the other's best partner (vault_match.mutual_best), with front pages and names
    several notes share left out (vault_match.not_keys, the join's own rule), and none the author has marked.
 2. The join: the author's marks (same thing glued, connected linked, not connected left out), plus the proposed
    pairs, glued as the same thing for this run only (link_chance.build, which calls vault_blend.blend).
 3. The link chance of every pair across the two brains: link_chance.Model, fitted on the author's own links inside
    both brains; its five-fold held-out check against wording alone (link_chance.heldout) is run and recorded.
 4. Connections: pairs across that are not already linked in the join, where neither note is itself one of the glued
    notes, and whose wording is under the cutoff (so the similar-notes list never shows them), most likely first.
    The first TOP are kept, each with the items both notes link to in the join.

What the chance means: the chance the author would have linked the two notes had both been in one brain, learned
from his own links. Across the two brains it is a carry-over; the proposed pairs are not confirmed.

  vault_connect.py --crossfield <study> --a <vault> --b <vault> [--marks M] [--out C --private P]
  vault_connect.py --selftest
Without --out it prints counts only and writes nothing. The private file holds note titles and stays on this computer.
Standard library only. No model, no network.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import collections
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import link_chance as lc     # noqa: E402
import vault_blend as vb     # noqa: E402
import vault_match as vm     # noqa: E402
import vault_similar as vs   # noqa: E402

TOP = 100
LEVELS = (0.5, 0.25, 0.1, 0.05)
MARKED = ("same", "related", "no")          # a cleared mark ("unmarked") is no mark
RULE = ("Proposed same thing: wording at or above the baseline cutoff, each note the other's best partner, front pages "
        "and shared names left out, none already marked. Connections: link chance from the author's own links, pairs "
        "across not already linked, neither note glued, wording under the cutoff, most likely first.")


def proposals(cb, bl, ra, rb, marks):
    """[(a, b, wording)] proposed as the same thing, and the wording of every pair across, {(a, b): cosine}."""
    a_ids, _, a_docs = vs.note_docs(cb, bl, ra)
    b_ids, _, b_docs = vs.note_docs(cb, bl, rb)
    _, vecs = bl.tfidf(a_docs + b_docs)                      # one corpus of both vaults, as vault_similar.similar does
    va, vbv = vecs[:len(a_ids)], vecs[len(a_ids):]
    out_a, out_b = vm.not_keys(cb, ra, a_ids), vm.not_keys(cb, rb, b_ids)
    wording, eligible = {}, []
    for i, u in enumerate(va):
        for j, v in enumerate(vbv):
            s = bl.cosine(u, v)
            wording[(a_ids[i], b_ids[j])] = s
            if s >= bl.THRESHOLD and i not in out_a and j not in out_b:
                eligible.append((a_ids[i], b_ids[j], s))
    best = vm.mutual_best(eligible)
    return [(a, b, s) for a, b, s in best if marks.get((a, b)) not in MARKED], wording


def connect(cb, bl, bd, ra, rb, marks_path=None, top=TOP):
    ra, rb = Path(ra).resolve(), Path(rb).resolve()
    marks = vb.read_marks(marks_path, ra, rb) if marks_path else {}
    prop, wording = proposals(cb, bl, ra, rb, marks)
    # A what-if proposal may never displace an established identity.
    known, related, rejected = vb.split_marks(marks)
    stable = vb.blend(cb, ra, rb, known, related, rejected=rejected)[4]
    left, right = {p["a"] for p in stable}, {p["b"] for p in stable}
    prop = [(a,b,s) for a,b,s in prop if a not in left and b not in right]
    extra = [(a, b) for a, b, _ in prop]
    adj, side, info = lc.build(cb, bl, bd, ra, rb, marks_path, extra)
    pairs = lc.inside_pairs(side)
    split = lc.fold_for(side)
    folds = {(split(tag, a, b), y) for tag, a, b, y in pairs}
    if len(folds) != 10:
        sys.exit("More internal links and unlinked notes are needed for five-fold comparison. Use shared titles, similar wording or two-step paths for now.")
    per, cal = lc.heldout(adj, side, bl)
    rows = [lc.scores(adj, side[t]["tf"][a], side[t]["tf"][b], side[t]["node"][a], side[t]["node"][b], y, bl) for t, a, b, y in pairs]
    m = lc.Model(rows, [y for *_, y in pairs])
    # the same join again, for what each joined item is (link_chance.build keeps only its adjacency)
    same, related, rejected = vb.split_marks(marks)
    same = list(same) + [x for x in extra if x not in set(same)]
    an, _, bn, _, _, _, ex = vb.blend(cb, ra, rb, same, related, bd, rejected)
    P = ex["P"]
    A, B = side["V"], side["P"]
    if any(A["node"][a] != P["find"](("V", a)) for a in A["ids"]) or any(B["node"][b] != P["find"](("P", b)) for b in B["ids"]):
        sys.exit("STOP: the two builds of the join do not line up; nothing written")
    members = collections.defaultdict(list)
    for tag, nodes in (("V", an), ("P", bn)):
        for nid, n in nodes.items():
            members[P["find"]((tag, nid))].append((tag, nid, n.get("title_field") or n.get("label") or nid, n.get("kind")))
    glued = lambda w: {t for t, *_ in members[w]} == {"V", "P"}
    prop_ix = {(a, b): k for k, (a, b, _) in enumerate(prop)}
    title_a = {a: t for a, t in zip(*vs.note_docs(cb, bl, ra)[:2])}
    title_b = {b: t for b, t in zip(*vs.note_docs(cb, bl, rb)[:2])}

    def item(w):
        ms = members[w]
        v = next((x for x in ms if x[0] == "V"), None)
        p = next((x for x in ms if x[0] == "P"), None)
        d = dict(links=len(adj[w]), a=v[1] if v else None, b=p[1] if p else None, k=(v or p)[3])
        if v and p:
            key = (v[1], p[1])
            d.update(l=v[2] + " = " + p[2], glued="proposed" if key in prop_ix else "confirmed" if marks.get(key) == "same" else "exact",
                     p=prop_ix.get(key))
        else:
            d.update(l=(v or p)[2], glued=None, p=None)
        return d

    cand = []
    for i, a in enumerate(A["ids"]):
        if i in A["left_out"]:
            continue
        ua = A["node"][a]
        for j, b in enumerate(B["ids"]):
            ub = B["node"][b]
            if j in B["left_out"] or ua == ub or ub in adj[ua]:
                continue
            r = lc.scores(adj, A["tf"][a], B["tf"][b], ua, ub, 0, bl)
            cand.append((m.chance(r), a, b, ua, ub))
    strict = [c for c in cand if not glued(c[3]) and not glued(c[4]) and wording.get((c[1], c[2]), 0.0) < bl.THRESHOLD]
    strict.sort(key=lambda c: (-c[0], c[1], c[2]))
    items = []
    for ch, a, b, ua, ub in strict[:top]:
        shared = sorted(adj[ua] & adj[ub], key=lambda w: (len(adj[w]), str(w)))
        items.append(dict(a=a, b=b, a_title=title_a.get(a, a), b_title=title_b.get(b, b), chance=ch, wording=wording.get((a, b), 0.0),
                          shared=len(shared), through=[item(w) for w in shared[:6]]))
    count = lambda S: {str(x): sum(1 for c in S if c[0] >= x) for x in LEVELS}
    counts = dict(
        rule=RULE, a=dict(root=str(ra)), b=dict(root=str(rb)), cutoff=bl.THRESHOLD, proposed=len(prop),
        join=dict(info, notes_a=len(A["ids"]), notes_b=len(B["ids"])),
        coefficients=dict(zip(("intercept",) + lc.COLS, [round(x, 4) for x in m.beta])),
        inside=dict(pairs=len(pairs), linked=sum(y for *_, y in pairs)),
        heldout_auc=dict(combination=[round(h["combination"], 4) for h in per], wording_alone=[round(h["text_alone"], 4) for h in per],
                         folds_combination_higher=sum(1 for h in per if h["combination"] > h["text_alone"])),
        calibration_heldout=cal,
        across=dict(pairs_not_linked=len(cand), at_least=count(cand)),
        connections=dict(pairs=len(strict), at_least=count(strict), kept=len(items)))
    private = dict(rule=RULE, a=dict(root=str(ra)), b=dict(root=str(rb)), cutoff=bl.THRESHOLD,
                   proposed=[dict(a=a, b=b, a_title=title_a.get(a, a), b_title=title_b.get(b, b), wording=s) for a, b, s in prop],
                   connections=items)
    return counts, private


# ------------------------------------------------------------------ known-answer tests of the new steps
def selftest():
    """The selection rules on planted pairs; the scoring is link_chance's and has its own tests."""
    fails = []
    prop = vm.mutual_best([("a1", "b1", 0.9), ("a1", "b2", 0.5), ("a2", "b1", 0.6), ("a2", "b2", 0.4), ("a3", "b3", 0.3)])
    if prop != [("a1", "b1", 0.9), ("a3", "b3", 0.3)]:
        fails.append(f"best partners both ways on planted pairs: {prop}")
    marks = {("a3", "b3"): "no"}
    marks[("a1", "b1")] = "unmarked"
    kept = [(a, b, s) for a, b, s in prop if marks.get((a, b)) not in MARKED]
    if kept != [("a1", "b1", 0.9)]:
        fails.append("a pair the author marked is still proposed, or a cleared mark keeps a pair out")
    return fails, 2


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crossfield")
    ap.add_argument("--a")
    ap.add_argument("--b")
    ap.add_argument("--marks")
    ap.add_argument("--out")
    ap.add_argument("--private")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    fails, n = selftest()
    lfails, ln = lc.selftest()
    if fails or lfails:
        print("KNOWN-ANSWER TEST FAILED; nothing written:")
        print("\n".join("  " + f for f in fails + lfails))
        return 1
    print(f"known-answer tests: all {n} passed here, all {ln} of link_chance passed")
    if a.selftest:
        return 0
    if bool(a.out) != bool(a.private):
        sys.exit("give both --out and --private, or neither")
    for p in (a.out, a.private):
        if p and Path(p).exists():
            sys.exit(f"refusing to overwrite: {p}")
    cb, bl = vs.load(a.crossfield)
    bd = vb.load_blend_test(a.crossfield)
    counts, private = connect(cb, bl, bd, a.a, a.b, a.marks)
    print(json.dumps({k: v for k, v in counts.items() if k not in ("rule", "a", "b")}, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(counts, indent=1) + "\n", encoding="utf-8")
        Path(a.private).write_text(json.dumps(private, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"written: {a.out} and {a.private}")
    else:
        print("counts only; nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
