#!/usr/bin/env python3
"""vault_blend.py: join two whole vaults, and find what the join connects.

Both vaults are read with the study's own reader, crossfield_bridge.build_vault, unchanged, and
joined with its own pushout. The identity glue is:

  the exact shared part   two nodes that share an exact key, as crossfield_bridge.main() keys a
                          vault node: an identifier by its kind and value; a note by its normalized
                          file name or title field; a link to a missing note by its normalized name
  confirmed by the author every pair the author marked "same" (the newest mark of each pair counts)

Two kinds of note name are not keys (the author's rule, 2026-11-15): a folder's front-page name
(README, index), which says nothing about what the note is about; and a name that more than one
note of the same vault carries, which cannot say which note is meant. A link to a missing note by
such a name is not a key either. Identifiers and title fields that are not such names still are.

The author's word outranks an exact key: an exact pair marked "no" is left out of the glue, and an
exact pair marked "related" becomes a link. An exact pair with no mark stays in the glue and is
counted as unreviewed. Pairs marked "related" are links, never glue. Tags are not keys.
Only one-to-one identities are admitted. Ambiguous automatic matches are withheld. Explicit
one-to-one decisions take precedence over an automatic match occupying the same endpoint.

Indirect links are the study's own definition, from its blend test: a note of one vault and a note
of the other within undirected distance 3 in the pushout built from the identity glue alone,
computed with crossfield_blend.exact_cross_pairs, unchanged. A second count, kept apart and
labeled an extension, lets each "related" link carry one step.

Scored pairs: a note of each vault, exactly two links apart in the joined graph with each "related"
link counted as one link, scored by the four link scores of the author's consilience-engine as
restated in link_scores.py, and listed by resource allocation, highest first. A shared neighbor
with many links adds little; a hub at an END of a pair is not discounted by this measure. Beside
each pair is the study's plain TF-IDF similarity, unchanged: the bar any score must beat.

  vault_blend.py --crossfield <study home> --a <vault> --b <vault> [--marks M]                      counts only
  vault_blend.py --crossfield <study home> --a <vault> --b <vault> [--marks M] --out C --private P  writes both files
  vault_blend.py --crossfield <study home> --selftest

No model, no network. The app runs it through result_trace.py run.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import collections
import importlib
import importlib.util
import json
import tempfile
from pathlib import Path

import link_scores as ls

DEPTH = 3
CONFIRMED = "confirmed same by the author"
RULE = ("Identity glue: nodes that share an exact key, as crossfield_bridge.main() keys a vault node (an identifier by its kind and value; "
        "a note by its normalized file name or title field; a link to a missing note by its normalized name; never a folder's front-page "
        "name (README, index) or a name more than one note of the same vault carries), plus every pair the author "
        "marked same. Pairs marked related are links, not glue. Tags are not keys. "
        "Ambiguous identities are withheld. Explicit one-to-one decisions take precedence. Indirect links: notes of the two vaults within undirected "
        f"distance {DEPTH} in the pushout built from the identity glue alone (crossfield_blend.exact_cross_pairs).")
SCORE_RULE = ("Scored pairs: a note of each vault, exactly two links apart in the joined graph with each related link counted as one link "
              "(not the same item, not directly linked, at least one shared neighbor), scored by the four link scores of the author's "
              "consilience-engine (figures/lbd_roc.py) as restated in link_scores.py, and ordered by resource allocation, highest first, "
              "ties in note order. The similarity beside each pair is the study's TF-IDF baseline, unchanged.")


def load_reader(home):
    p = Path(home) / "crossfield_bridge.py"
    if not p.is_file():
        sys.exit(f"no vault reader in this study's home: {p}")
    spec = importlib.util.spec_from_file_location("crossfield_bridge", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def load_blend_test(home):
    """The study's blend script, for its exact_cross_pairs; None when the study has none."""
    home = Path(home).resolve()
    if not all((home / f).is_file() for f in ("crossfield_blend.py", "crossfield_baseline.py", "crossfield_bridge.py")):
        return None
    if str(home) not in sys.path:
        sys.path.insert(0, str(home))
    return importlib.import_module("crossfield_blend")


FRONT_PAGES = frozenset({"readme", "index"})     # a folder's front page: the name says nothing about what the note is about


def unkeyed_names(cb, nodes):
    """Normalized names that are not keys in one vault: the front-page names, and every note file name that
    more than one note of the vault carries."""
    c = collections.Counter(cb.norm_title(n["label"]) for n in nodes.values() if n["kind"] == "note")
    return FRONT_PAGES | {t for t, k in c.items() if k > 1}


def keys_of(cb, n, skip=frozenset()):
    """The exact keys of one vault node: the vault side of crossfield_bridge.main()'s matching, without the names in skip."""
    if n["kind"] == "identifier":
        return [((n["idkind"], n["label"]), n["idkind"])]
    if n["kind"] == "note":
        t, tf = cb.norm_title(n["label"]), cb.norm_title(n.get("title_field", ""))
        return ([(("title", t), "title: note file name")] if t and t not in skip else []) + \
               ([(("title", tf), "title: note title field")] if tf and tf != t and tf not in skip else [])
    if n["kind"] == "unresolved":
        t = cb.norm_title(n["label"])
        return [(("title", t), "title: unresolved link name")] if t and t not in skip else []
    return []


def read_marks(path, root_a, root_b):
    """The author's newest mark for each pair of nodes, as {(id in a, id in b): mark}."""
    cur = {}
    p = Path(path) if path else None
    if p and p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                m = json.loads(line)
                where = {r: n for r, n in m["pair"]}
                if set(where) != {str(root_a), str(root_b)}:
                    continue
                cur[(where[str(root_a)], where[str(root_b)])] = m["mark"]
            except (ValueError, KeyError, TypeError):
                continue
    return cur


def split_marks(cur):
    pick = lambda v: sorted(k for k, mk in cur.items() if mk == v)
    return pick("same"), pick("related"), pick("no")


def blend(cb, root_a, root_b, same=(), related=(), bd=None, rejected=()):
    an, ae, _ = cb.build_vault(str(root_a))
    bn, be, _ = cb.build_vault(str(root_b))
    skip_a, skip_b = unkeyed_names(cb, an), unkeyed_names(cb, bn)
    unkeyed = {s: sum(1 for n in nodes.values() if n["kind"] == "note" and cb.norm_title(n["label"]) in sk)
               for s, nodes, sk in (("a", an, skip_a), ("b", bn, skip_b))}
    idx = collections.defaultdict(set)
    for nid, n in bn.items():
        for k, how in keys_of(cb, n, skip_b):
            idx[k].add((nid, how))
    hows = collections.defaultdict(set)                    # (a id, b id) -> {(how in a, how in b)}
    for aid, n in an.items():
        for k, how in keys_of(cb, n, skip_a):
            for bid, how_b in sorted(idx.get(k, ())):
                hows[(aid, bid)].add((how, how_b))
    exact_all = len(hows)
    out_no = [k for k in hows if k in set(rejected)]       # the author's word outranks an exact key
    out_rel = [k for k in hows if k in set(related)]
    for k in out_no + out_rel:
        del hows[k]
    # A file name and a front-matter title can both match different partners.
    # Never transitively merge two notes on the same side. Do not break ties by order.
    chosen = {(a, b) for a, b in same if a in an and b in bn}
    left, right = {a for a, _ in chosen}, {b for _, b in chosen}
    if min(len(left), len(right)) != len(chosen):
        raise ValueError("Conflicting identities. Each note can be the same as only one other note.")
    options = [(a,b) for a,b in hows if a not in left and b not in right]
    nx, ny = collections.Counter(a for a,b in options), collections.Counter(b for a,b in options)
    unique = {(a,b) for a,b in options if nx[a] == ny[b] == 1}
    ambiguous = sorted(set(hows) - chosen - unique)
    for key in ambiguous:
        del hows[key]
    exact_same = len(set(hows) & chosen)
    skipped = 0
    for a, b in same:                                      # the author's confirmed identities join the glue
        if a in an and b in bn:
            hows[(a, b)].add((CONFIRMED, CONFIRMED))
        else:
            skipped += 1
    links = [(a, b) for a, b in related if a in an and b in bn]
    skipped += len(related) - len(links)
    s_nodes = sorted(hows)
    a_e = [("a%05d" % i, s, t, lab) for i, (s, t, lab) in enumerate(ae)]
    b_e = [("b%05d" % i, s, t, lab) for i, (s, t, lab) in enumerate(be)]
    sset, by_lab = set(s_nodes), collections.defaultdict(list)
    for e in b_e:
        by_lab[e[3]].append(e)
    s_edges = [(e1[0], e2[0]) for e1 in a_e for e2 in by_lab.get(e1[3], [])
               if (e1[1], e2[1]) in sset and (e1[2], e2[2]) in sset]
    P = cb.pushout(list(an), a_e, list(bn), b_e, s_nodes, s_edges)
    s = cb.summarize(P, cb.components(P))
    joined = dict(nodes=s["nodes"], edges=s["edges"], glued_classes=s["glued_classes"], a_only=s["vault_only"], b_only=s["papers_only"],
                  shared_edges=s["shared_edges"], components=s["components"], components_with_both_sides=s["components_with_both_sides"])
    matches = [dict(a=a, b=b, how=sorted(map(list, hows[(a, b)]))) for a, b in s_nodes]
    cross = cross_links = None
    if bd is not None:                                     # the study's own definition and its own function
        na = [k for k, n in an.items() if n["kind"] == "note"]
        nb = [k for k, n in bn.items() if n["kind"] == "note"]
        cross = bd.exact_cross_pairs(P, na, nb, DEPTH)
        if links:                                          # the extension: each related link carries one step
            P2 = dict(P, edges=list(P["edges"]) + [(P["find"](("V", a)), P["find"](("P", b)), "related", "link", []) for a, b in links])
            cross_links = bd.exact_cross_pairs(P2, na, nb, DEPTH)
        else:
            cross_links = dict(cross)
    return an, ae, bn, be, matches, joined, dict(cross=cross, cross_links=cross_links, ambiguous=ambiguous, links=links, skipped=skipped, P=P, unkeyed=unkeyed,
                                                 exact_found=exact_all, exact_rejected=len(out_no), exact_made_links=len(out_rel), exact_confirmed=exact_same)


def joined_adjacency(P, links=()):
    """Undirected neighbors in the pushout, one link per pair and no self links, as crossfield_blend.exact_cross_pairs
    builds them; each link the author marked related is added as one link."""
    find, adj = P["find"], collections.defaultdict(set)
    ends = [(s, t) for s, t, *_ in P["edges"]] + [(find(("V", a)), find(("P", b))) for a, b in links]
    for s, t in ends:
        if s != t:
            adj[s].add(t)
            adj[t].add(s)
    return adj


def scored_pairs(P, an, bn, links=()):
    """Every pair of notes, one from each vault, that the engine's candidate rule admits in the joined graph, with its
    four scores and the items it runs through. Ordered by resource allocation, highest first; ties in note order."""
    find, adj = P["find"], joined_adjacency(P, links)
    in_b = collections.defaultdict(list)
    for y in sorted(k for k, n in bn.items() if n["kind"] == "note"):
        in_b[find(("P", y))].append(y)

    def through(c):                                        # one member from each side names the item; its links are counted in the joined graph
        m = P["members"][c]
        return dict(a=min((x for s, x in m if s == "V"), default=None), b=min((x for s, x in m if s == "P"), default=None), links=len(adj[c]))

    out = []
    for x in sorted(k for k, n in an.items() if n["kind"] == "note"):
        cx = find(("V", x))
        for cy in ls.two_steps(adj, cx):
            for y in in_b.get(cy, ()):
                aa, ra, ja, cn = ls.scores(adj, cx, cy)
                out.append(dict(a=x, b=y, ra=ra, aa=aa, ja=ja, cn=cn, through=[through(c) for c in sorted(adj[cx] & adj[cy])]))
    out.sort(key=lambda r: (-r["ra"], r["a"], r["b"]))
    return out


def baseline_similarity(home, root_a, root_b):
    """The study's TF-IDF baseline for any pair of notes, built as vault_similar builds it: one corpus, every note of
    both vaults. Returns (function, threshold), or (None, why not)."""
    try:
        import vault_similar as vs
        cb2, bl = vs.load(home)
        a_ids, _, a_docs = vs.note_docs(cb2, bl, root_a)
        b_ids, _, b_docs = vs.note_docs(cb2, bl, root_b)
    except (SystemExit, OSError, ValueError) as e:
        return None, str(e) or type(e).__name__
    _, vecs = bl.tfidf(a_docs + b_docs)
    va, vb = dict(zip(a_ids, vecs[:len(a_ids)])), dict(zip(b_ids, vecs[len(a_ids):]))
    return (lambda a, b: bl.cosine(va[a], vb[b])), bl.THRESHOLD


def scored_summary(scored, why, cross_links, sim_threshold, sim_why):
    """Counts only, no names."""
    if scored is None:
        return dict(computed=False, why=why)
    two = None if cross_links is None else {k for k, d in cross_links.items() if d == 2}
    sims = [r["sim"] for r in scored if r.get("sim") is not None]
    return dict(computed=True, rule=SCORE_RULE, pairs=len(scored), ordered_by=ls.NAMES[ls.ORDER_BY],
                by_shared_neighbors={str(k): v for k, v in sorted(collections.Counter(r["cn"] for r in scored).items())},
                distinct_values=len({r["ra"] for r in scored}), top_value=max((r["ra"] for r in scored), default=None),
                same_pairs_as_two_links_apart=None if two is None else two == {(r["a"], r["b"]) for r in scored},
                similarity=dict(computed=False, why=sim_why) if sim_threshold is None else
                dict(computed=True, threshold=sim_threshold, at_or_above_threshold=sum(1 for v in sims if v >= sim_threshold)))


def exact_how(m):
    """How a glued pair matched: its exact kind when it has one, else the author's confirmation."""
    ex = [h for h in m["how"] if h[0] != CONFIRMED]
    ha, hb = (ex or m["how"])[0]
    return ha if ha == hb else ha + " = " + hb


def by_distance(cross):
    if cross is None:
        return None
    c = collections.Counter(cross.values())
    return dict(depth=DEPTH, pairs=len(cross), by_distance={str(d): c.get(d, 0) for d in range(DEPTH + 1)})


def counts_of(root_a, root_b, an, ae, bn, be, matches, joined, extra, tests, marks_file=None, scored=None):
    kinds = lambda nodes: dict(sorted(collections.Counter(
        n["kind"] if n["kind"] != "identifier" else "identifier: " + n["idkind"] for n in nodes.values()).items()))
    by_kind = collections.Counter(exact_how(m) for m in matches)
    confirmed = sum(1 for m in matches if all(h[0] == CONFIRMED for h in m["how"]))
    return dict(rule=RULE, a=dict(root=str(root_a), nodes=len(an), edges=len(ae), kinds=kinds(an)),
                b=dict(root=str(root_b), nodes=len(bn), edges=len(be), kinds=kinds(bn)),
                matches=len(matches), matches_exact=len(matches) - confirmed, matches_confirmed=confirmed,
                ambiguous_withheld=len(extra["ambiguous"]), exact_found=extra["exact_found"], exact_rejected_by_the_author=extra["exact_rejected"], exact_made_links_by_the_author=extra["exact_made_links"],
                exact_confirmed_by_the_author=extra["exact_confirmed"],
                exact_unreviewed=len(matches) - confirmed - extra["exact_confirmed"],
                notes_whose_name_is_not_a_key=extra.get("unkeyed"),
                matches_by_kind=dict(sorted(by_kind.items())), links_related=len(extra["links"]), marks_skipped=extra["skipped"],
                marks_file=str(marks_file) if marks_file else None, joined=joined,
                indirect=by_distance(extra["cross"]), indirect_with_related_links=by_distance(extra["cross_links"]),
                scored=scored, known_answer_tests_passed=tests)


def selftest(cb, bd):
    """Planted vaults whose exact shared part, and whose indirect links once two pairs are confirmed, are known."""
    fails = []
    with tempfile.TemporaryDirectory() as td:
        x, y = Path(td) / "x", Path(td) / "y"
        x.mkdir(); y.mkdir()
        for name, text in (("Alpha.md", "See [[Beta]] and arXiv:2101.00001."), ("Beta.md", "b"), ("Gamma.md", "Open [[Delta]]."),
                           ("Mixed Case Note.md", "m"), ("Alpha beta.md", "ab")):
            (x / name).write_text(text)
        for name, text in (("Alpha.md", "a"), ("Delta.md", "d"), ("Omega.md", "https://arxiv.org/abs/2101.00001"),
                           ("mixed case note.md", "m"), ("Alphabeta.md", "ab"), ("Zeta.md", "doi 10.1234/abcd.efgh")):
            (y / name).write_text(text)
        an, ae, bn, be, matches, joined, _ = blend(cb, x, y)
        got = sorted((m["a"], m["b"]) for m in matches)
        want = sorted([("note:Alpha.md", "note:Alpha.md"), ("unresolved:delta", "note:Delta.md"),
                       ("arxiv:2101.00001", "arxiv:2101.00001"), ("note:Mixed Case Note.md", "note:mixed case note.md")])
        if got != want:
            fails.append(f"shared part: got {got}")
        if (len(an), len(ae), len(bn), len(be)) != (7, 3, 8, 2):
            fails.append(f"graph sizes: got {(len(an), len(ae), len(bn), len(be))}")
        if joined["glued_classes"] != 4 or joined["nodes"] != 11 or joined["edges"] != 5 or joined["shared_edges"] != 0:
            fails.append(f"joined graph: got {joined}")
        if any(m["a"] == "note:Alpha beta.md" or m["b"] == "note:Alphabeta.md" for m in matches):
            fails.append("a near miss was glued: 'Alpha beta' and 'Alphabeta' are different names")
        if any(m["b"] == "doi:10.1234/abcd.efgh" for m in matches):
            fails.append("an identifier only one vault holds was glued")
        how = {(m["a"], m["b"]): m["how"] for m in matches}
        if how.get(("unresolved:delta", "note:Delta.md")) != [["title: unresolved link name", "title: note file name"]]:
            fails.append("the link to a missing note was not matched to the other vault's note by name")
        _, _, _, _, m2, j2, _ = blend(cb, y, x)
        if len(m2) != len(matches) or j2["nodes"] != joined["nodes"]:
            fails.append("the blend depends on which vault is named first")
        _, _, _, _, m3, j3, _ = blend(cb, x, x)
        if j3["glued_classes"] != len(an) - sum(1 for n in an.values() if n["kind"] == "tag") or j3["nodes"] != len(an):
            fails.append(f"a vault joined to itself did not glue every keyed node: {j3}")
        n = 8
        # two chains with nothing in common, until the author confirms one pair same and one pair related
        p, q = Path(td) / "p", Path(td) / "q"
        p.mkdir(); q.mkdir()
        for name, text in (("Aone.md", "[[Atwo]]"), ("Atwo.md", "[[Athree]]"), ("Athree.md", "x"), ("Afour.md", "y")):
            (p / name).write_text(text)
        for name, text in (("Bone.md", "[[Btwo]]"), ("Btwo.md", "z"), ("Bthree.md", "w"), ("Bfour.md", "[[Bone]]")):
            (q / name).write_text(text)
        marks = Path(td) / "marks.jsonl"
        line = lambda a, b, mark: json.dumps(dict(pair=[[str(p), "note:" + a], [str(q), "note:" + b]], mark=mark)) + "\n"
        marks.write_text(line("Afour.md", "Bthree.md", "same") + line("Atwo.md", "Bone.md", "same") + line("Aone.md", "Btwo.md", "no")
                         + line("Afour.md", "Bthree.md", "related") + "not json\n")
        same, related, _ = split_marks(read_marks(marks, p, q))
        if same != [("note:Atwo.md", "note:Bone.md")] or related != [("note:Afour.md", "note:Bthree.md")]:
            fails.append(f"marks: the newest mark of each pair did not win: same {same}, related {related}")
        n += 1
        # the author's word on exact pairs: one rejected, one made a link, one confirmed, one left unreviewed
        _, _, _, _, m4, j4, e4 = blend(cb, x, y, same=[("note:Alpha.md", "note:Alpha.md")], related=[("unresolved:delta", "note:Delta.md")],
                                       rejected=[("note:Mixed Case Note.md", "note:mixed case note.md")])
        left = sorted((m["a"], m["b"]) for m in m4)
        if left != [("arxiv:2101.00001", "arxiv:2101.00001"), ("note:Alpha.md", "note:Alpha.md")] or j4["glued_classes"] != 2:
            fails.append(f"a rejected or demoted exact pair stayed in the glue: {left}")
        if (e4["exact_found"], e4["exact_rejected"], e4["exact_made_links"], e4["exact_confirmed"]) != (4, 1, 1, 1) or e4["links"] != [("unresolved:delta", "note:Delta.md")]:
            fails.append(f"the count of the author's word on exact pairs is wrong: {e4}")
        how4 = {(m["a"], m["b"]): m["how"] for m in m4}
        if [CONFIRMED, CONFIRMED] not in how4.get(("note:Alpha.md", "note:Alpha.md"), []) or len(how4[("note:Alpha.md", "note:Alpha.md")]) != 2:
            fails.append("a confirmed exact pair does not carry both its exact key and the confirmation")
        n += 3
        # names that are not keys: front pages in both vaults, a name two notes of one vault carry, and one ordinary name that still matches
        f, g = Path(td) / "f", Path(td) / "g"
        for root in (f / "one", f / "two", g):
            root.mkdir(parents=True)
        (f / "README.md").write_text("front page"); (f / "one" / "README.md").write_text("another front page")
        (f / "one" / "Twice.md").write_text("first"); (f / "two" / "Twice.md").write_text("second")
        (f / "Index.md").write_text("[[Readme]] [[Kept]]"); (f / "Kept.md").write_text("k")
        for name in ("Readme.md", "index.md", "Twice.md", "Kept.md"):
            (g / name).write_text(name)
        af, _, bg, _, m5, _, e5 = blend(cb, f, g)
        if sorted((m["a"], m["b"]) for m in m5) != [("note:Kept.md", "note:Kept.md")]:
            fails.append(f"a front-page name or a name two notes carry was matched: {sorted((m['a'], m['b']) for m in m5)}")
        if e5["unkeyed"] != {"a": 5, "b": 2}:
            fails.append(f"the count of notes whose name is not a key is wrong: {e5['unkeyed']}")
        _, _, _, _, m6, _, _ = blend(cb, f, g, same=[("note:README.md", "note:Readme.md")])
        if sorted((m["a"], m["b"]) for m in m6) != [("note:Kept.md", "note:Kept.md"), ("note:README.md", "note:Readme.md")]:
            fails.append("the author's own word that two front pages are the same thing did not outrank the rule")
        n += 3
        if bd is not None:
            _, _, _, _, m0, _, e0 = blend(cb, p, q, bd=bd)
            if m0 or e0["cross"]:
                fails.append("two vaults with nothing in common were connected before any confirmation")
            _, _, _, _, m1, j1, e1 = blend(cb, p, q, same=same, related=related, bd=bd)
            if [(m["a"], m["b"], m["how"]) for m in m1] != [("note:Atwo.md", "note:Bone.md", [[CONFIRMED, CONFIRMED]])] or j1["glued_classes"] != 1:
                fails.append(f"the confirmed pair is not the glue: {m1}")
            d = {(a[5:-3], b[5:-3]): k for (a, b), k in e1["cross"].items()}
            want = {("Atwo", "Bone"): 0, ("Atwo", "Btwo"): 1, ("Atwo", "Bfour"): 1, ("Aone", "Bone"): 1, ("Athree", "Bone"): 1,
                    ("Aone", "Btwo"): 2, ("Aone", "Bfour"): 2, ("Athree", "Btwo"): 2, ("Athree", "Bfour"): 2}
            if d != want:
                fails.append(f"indirect links through the glue: got {sorted(d.items())}")
            dl = {(a[5:-3], b[5:-3]): k for (a, b), k in e1["cross_links"].items()}
            if dl != {**want, ("Afour", "Bthree"): 1}:
                fails.append(f"indirect links with the related link: got {sorted(dl.items())}")
            if by_distance(e1["cross"])["by_distance"] != {"0": 1, "1": 4, "2": 4, "3": 0}:
                fails.append("the count of indirect links by distance is wrong")
            n += 5
        # scored pairs. Two papers every numbered note of both vaults cites (hubs with 12 links each, in the middle of 36 pairs),
        # and one small note in both vaults that links to one note of each (two links, in the middle of one pair).
        u, v = Path(td) / "u", Path(td) / "v"
        u.mkdir(); v.mkdir()
        cites = "\ndoi 10.1000/hubone\ndoi 10.1000/hubtwo\n"
        for root, k in ((u, "A"), (v, "B")):
            for i in range(1, 7):
                (root / f"{k}{i}.md").write_text(f"note {i}" + cites)
            (root / f"{k}7.md").write_text("the seventh note")
            (root / "Small.md").write_text(f"[[{k}7]]")
        an_u, _, bn_v, _, _, _, eu = blend(cb, u, v, bd=bd)
        sc = scored_pairs(eu["P"], an_u, bn_v)
        first = sc[0] if sc else {}
        if len(sc) != 37 or (first.get("a"), first.get("b")) != ("note:A7.md", "note:B7.md"):
            fails.append(f"the pair through the small note is not first of 37: got {len(sc)} pairs, first {first.get('a')}, {first.get('b')}")
        elif abs(first["ra"] - 1 / 2) > 1e-12 or first["cn"] != 1 or [t["links"] for t in first["through"]] != [2]:
            fails.append(f"the pair through the small note does not score one half through one item with two links: {first}")
        rest = sc[1:]
        if any(abs(r["ra"] - 2 / 12) > 1e-12 or r["cn"] != 2 or [t["links"] for t in r["through"]] != [12, 12] for r in rest):
            fails.append("a pair through the two hubs does not score two twelfths through two items with 12 links each")
        if rest and not (rest[0]["cn"] > first["cn"] and rest[0]["ra"] < first["ra"]):
            fails.append("the hubs were not discounted: by plain count the hub pairs would come first")
        if [(r["a"], r["b"]) for r in rest] != sorted((r["a"], r["b"]) for r in rest):
            fails.append("tied pairs are not in note order")
        if bd is not None and {(r["a"], r["b"]) for r in sc} != {k for k, d in eu["cross"].items() if d == 2}:
            fails.append("the scored pairs are not exactly the pairs two links apart by the study's own function")
        n += 5
        # the limit, kept on record: a hub at an END of a pair is not discounted. A note with no links is matched by name
        # to a hub note; the hub and a guide share four notes; every link lies in the second vault.
        w, z = Path(td) / "w", Path(td) / "z"
        w.mkdir(); z.mkdir()
        (w / "Hub.md").write_text("nothing here")
        (w / "Solo.md").write_text("alone")
        (z / "Hub.md").write_text(" ".join(f"[[B{i}]]" for i in range(1, 6)))
        (z / "Guide.md").write_text(" ".join(f"[[B{i}]]" for i in range(1, 5)))
        for i in range(1, 6):
            (z / f"B{i}.md").write_text(f"b{i}")
        aw, _, bz, _, _, _, ew = blend(cb, w, z)
        sw = scored_pairs(ew["P"], aw, bz)
        if [(r["a"], r["b"], r["cn"]) for r in sw] != [("note:Hub.md", "note:Guide.md", 4)] or abs(sw[0]["ra"] - 4 / 2) > 1e-12:
            fails.append(f"the pair with the index note at one end is not scored 4 x 1/2 as the measure defines it: {sw}")
        aw, _, bz, _, _, _, ew = blend(cb, w, z, rejected=[("note:Hub.md", "note:Hub.md")])
        if scored_pairs(ew["P"], aw, bz):
            fails.append("with the name match rejected by the author, a pair was still scored")
        aw, _, bz, _, _, _, ew = blend(cb, w, z, related=[("note:Solo.md", "note:Guide.md")], rejected=[("note:Hub.md", "note:Hub.md")])
        sl = scored_pairs(ew["P"], aw, bz, ew["links"])
        if sorted((r["a"], r["b"]) for r in sl) != [("note:Solo.md", "note:B%d.md" % i) for i in range(1, 5)] or any(abs(r["ra"] - 1 / 5) > 1e-12 for r in sl):
            fails.append(f"a related link did not carry one step: the note at its first end should reach the four notes its second end links to, each at one fifth: {sl}")
        n += 3
    return fails, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crossfield", required=True, help="the study's home, which holds crossfield_bridge.py")
    ap.add_argument("--a", help="the first vault's folder")
    ap.add_argument("--b", help="the second vault's folder")
    ap.add_argument("--marks", help="the author's marks file for this pair of vaults")
    ap.add_argument("--out", help="the counts file to write (no note names)")
    ap.add_argument("--private", help="the private file to write (both graphs; stays local)")
    ap.add_argument("--engine-script", default=str(ls.ENGINE_SCRIPT), help="the consilience-engine's figures/lbd_roc.py, the source of the link scores")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    cb = load_reader(a.crossfield)
    bd = load_blend_test(a.crossfield)
    fails, n = selftest(cb, bd)
    if fails:
        print("KNOWN-ANSWER TEST FAILED; nothing written:")
        print("\n".join("  " + f for f in fails))
        return 1
    print(f"known-answer tests: all {n} passed")
    if a.selftest:
        return 0
    if not a.a or not a.b:
        sys.exit("name two vaults with --a and --b")
    ra, rb = Path(a.a).resolve(), Path(a.b).resolve()
    for r in (ra, rb):
        if not r.is_dir():
            sys.exit(f"not a folder: {r}")
    if ra == rb:
        sys.exit("the two vaults are the same folder")
    if bool(a.out) != bool(a.private):
        sys.exit("give both --out and --private, or neither")
    same, related, rejected = split_marks(read_marks(a.marks, ra, rb))
    an, ae, bn, be, matches, joined, extra = blend(cb, ra, rb, same, related, bd, rejected)
    ls_fails, ls_n = ls.selftest(a.engine_script)          # the restated scores against the engine's own lines, before any score is used
    scored = sim_thr = sim_why = None
    if not ls_fails:
        scored = scored_pairs(extra["P"], an, bn, extra["links"])
        simf, sim_thr = baseline_similarity(a.crossfield, ra, rb)
        if simf is None:
            sim_why, sim_thr = sim_thr, None
        for r in scored:
            r["sim"] = None if simf is None else simf(r["a"], r["b"])
    summary = scored_summary(scored, "; ".join(ls_fails), extra["cross_links"], sim_thr, sim_why)
    summary.update(engine_script=str(a.engine_script), link_score_tests_passed=0 if ls_fails else ls_n)
    c = counts_of(ra, rb, an, ae, bn, be, matches, joined, extra, n, a.marks, summary)
    print(f"first vault: {c['a']['nodes']} nodes, {c['a']['edges']} links. second vault: {c['b']['nodes']} nodes, {c['b']['edges']} links.")
    print(f"identity glue: {c['matches']} pairs ({c['matches_exact']} exact, {c['matches_confirmed']} confirmed same by the author)"
          + ("" if not c["matches"] else "; by kind: " + "; ".join(f"{k}: {v}" for k, v in c["matches_by_kind"].items())))
    print(f"exact pairs found: {c['exact_found']}; rejected by the author: {c['exact_rejected_by_the_author']}; made links by the author: "
          f"{c['exact_made_links_by_the_author']}; confirmed by the author: {c['exact_confirmed_by_the_author']}; unreviewed, kept in the glue: {c['exact_unreviewed']}")
    uk = c["notes_whose_name_is_not_a_key"]
    print(f"notes whose name is not a key (a front-page name, or a name several notes of the vault carry): first vault {uk['a']}, second vault {uk['b']}")
    print(f"related links marked by the author: {c['links_related']}" + (f"; marks naming a node not in these vaults: {c['marks_skipped']}" if c["marks_skipped"] else ""))
    print(f"joined: {joined['nodes']} nodes, {joined['edges']} links, {joined['glued_classes']} glued classes, "
          f"connected parts holding nodes of both vaults: {joined['components_with_both_sides']}")
    if c["indirect"] is None:
        print("indirect links: not computed, because this study has no crossfield_blend.py")
    else:
        f = lambda d: ", ".join(f"distance {k}: {v}" for k, v in d["by_distance"].items())
        print(f"indirect links within distance {DEPTH}, through the identity glue alone: {c['indirect']['pairs']} pairs of notes ({f(c['indirect'])})")
        print(f"extension, each related link carrying one step: {c['indirect_with_related_links']['pairs']} pairs ({f(c['indirect_with_related_links'])})")
    if scored is None:
        print("pairs two links apart: NOT SCORED, because the link scores failed their checks:")
        print("\n".join("  " + x for x in ls_fails))
    else:
        sm = summary["similarity"]
        print(f"link-score checks: all {ls_n} passed")
        print(f"pairs two links apart, scored and ordered by resource allocation: {summary['pairs']}; shared neighbors per pair: "
              + (", ".join(f"{k}: {v}" for k, v in summary["by_shared_neighbors"].items()) or "none")
              + f"; distinct score values: {summary['distinct_values']}"
              + ("" if summary["same_pairs_as_two_links_apart"] is None else f"; the same pairs as distance 2 above: {summary['same_pairs_as_two_links_apart']}"))
        print("plain similarity beside each pair: " + (f"computed; at {sm['threshold']} or more: {sm['at_or_above_threshold']}" if sm["computed"] else "not computed: " + sm["why"]))
    if a.out:
        for p in (Path(a.out), Path(a.private)):
            if p.exists():
                sys.exit(f"refusing to overwrite an earlier result: {p}")
        Path(a.out).write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        tri = lambda cr: None if cr is None else sorted([x, y, d] for (x, y), d in cr.items())
        Path(a.private).write_text(json.dumps(dict(rule=RULE, ambiguous=extra["ambiguous"], a=dict(root=str(ra), nodes=an, edges=ae), b=dict(root=str(rb), nodes=bn, edges=be),
                                                   matches=matches, links=[list(l) for l in extra["links"]], joined=joined,
                                                   indirect=tri(extra["cross"]), indirect_with_related_links=tri(extra["cross_links"]),
                                                   score_rule=SCORE_RULE, scored=scored),
                                              ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"written: {a.out} and {a.private}")
    else:
        print("counts only; nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
