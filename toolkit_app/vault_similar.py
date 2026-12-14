#!/usr/bin/env python3
"""vault_similar.py: pairs of similar notes across two whole vaults, as candidates for the author to judge.

The measure and every rule are the study's own baseline, unchanged (crossfield_baseline.py and
out/baseline_prerun_2026-11-14.md): a note's text is its title plus its body, with frontmatter
and fenced code removed; tokens and the fixed stop words are the baseline's; TF-IDF weights come
from one corpus, every note of both vaults, each counted once; a pair, one note from each vault,
is a candidate when its cosine is at or above the baseline's threshold. Before anything is read,
the stop words and the threshold in the script are checked against the rules file.

A candidate is not glue and is not a verdict. It is the plain text-similarity baseline: the bar any
other score must beat. The page shows each pair's score and lists candidates in score order.

  vault_similar.py --crossfield <study home> --a <vault> --b <vault>                      counts only, nothing written
  vault_similar.py --crossfield <study home> --a <vault> --b <vault> --out C --private P  writes both result files
  vault_similar.py --crossfield <study home> --selftest

No model, no network. The app runs it through result_trace.py run.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import hashlib
import importlib
import json
import os
import tempfile
from pathlib import Path

SHUFFLE = "vault-similar-shuffle"


def load(home):
    home = str(Path(home).resolve())
    for name in ("crossfield_bridge.py", "crossfield_baseline.py"):
        if not (Path(home) / name).is_file():
            sys.exit(f"this study's home has no {name}")
    if home not in sys.path:
        sys.path.insert(0, home)
    cb, bl = importlib.import_module("crossfield_bridge"), importlib.import_module("crossfield_baseline")
    stop, thr = bl.prerun_rules()
    if stop != bl.STOP or thr != bl.THRESHOLD:
        sys.exit("STOP: the stop words or the threshold in the baseline script differ from its rules file; nothing read, nothing written")
    return cb, bl


def note_docs(cb, bl, root, strip_links=False):
    """Each note's id, title, and tokens, built as crossfield_baseline.run() builds a vault note's document."""
    root = str(root)
    vnodes, _, _ = cb.build_vault(root)
    paths = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(fns):
            if fn.lower().endswith(".md"):
                p = os.path.join(dp, fn)
                paths["note:" + cb.nfc(os.path.relpath(p, root))] = p
    notes = sorted(k for k, n in vnodes.items() if n["kind"] == "note")
    if sorted(paths) != notes:
        sys.exit("STOP: the notes on disk differ from the vault graph's notes; nothing written")
    titles, docs = [], []
    for nid in notes:
        with open(paths[nid], encoding="utf-8", errors="replace") as f:
            raw = f.read()
        _, body = cb.split_frontmatter(raw)
        body = cb.FENCE_RE.sub(" ", body)
        if strip_links:
            body = cb.WIKI_RE.sub(" ", body)
        title = vnodes[nid].get("title_field") or vnodes[nid]["label"]
        titles.append(title)
        docs.append(bl.tokens(title + "\n" + body))
    return notes, titles, docs


def similar(cb, bl, root_a, root_b):
    a_ids, a_titles, a_docs = note_docs(cb, bl, root_a)
    b_ids, b_titles, b_docs = note_docs(cb, bl, root_b)
    _, vecs = bl.tfidf(a_docs + b_docs)                      # one corpus: every note of both vaults, each once
    va, vb = vecs[:len(a_ids)], vecs[len(a_ids):]
    at_cut = {c: 0 for c in bl.CUTS}
    zeros, cands = 0, []
    for i, u in enumerate(va):
        for j, v in enumerate(vb):
            s = bl.cosine(u, v)
            if s == 0:
                zeros += 1
            for c in bl.CUTS:
                if s >= c:
                    at_cut[c] += 1
            if s >= bl.THRESHOLD:
                cands.append(dict(a=a_ids[i], b=b_ids[j], a_title=a_titles[i], b_title=b_titles[j], score=s,
                                  words=[t for t, _ in bl.contributions(u, v)[:bl.TOP_TERMS]]))
    cands.sort(key=lambda c: hashlib.sha256(f"{SHUFFLE}|{c['a']}|{c['b']}".encode("utf-8")).hexdigest())
    counts = dict(notes_a=len(a_ids), notes_b=len(b_ids), pairs=len(a_ids) * len(b_ids), pairs_at_zero=zeros,
                  pairs_at_or_above={str(c): n for c, n in at_cut.items()}, threshold=bl.THRESHOLD, candidates=len(cands),
                  notes_in_a_with_a_candidate=len({c["a"] for c in cands}), notes_in_b_with_a_candidate=len({c["b"] for c in cands}))
    return cands, counts


def selftest(cb, bl):
    """Two planted vaults whose similar pairs are known."""
    fails = []
    with tempfile.TemporaryDirectory() as td:
        x, y = Path(td) / "x", Path(td) / "y"
        x.mkdir(); y.mkdir()
        same = "glutamate receptor signaling cascade shapes synapse plasticity during learning"
        for name, text in (("Mitochondria.md", "Mitochondria produce energy through oxidative phosphorylation across the inner membrane."),
                           ("Receptors.md", same), ("Cooking.md", "Bread needs flour, yeast, water, salt, and a hot oven."),
                           ("Weak.md", "A synapse, a garden, a river, a mountain, a cloud, a forest, a lantern, a harbor wall."),
                           ("Empty.md", "")):
            (x / name).write_text(text)
        for name, text in (("Cell power.md", "Oxidative phosphorylation across the mitochondria inner membrane produces energy for the cell."),
                           ("Receptors.md", same), ("Sailing.md", "Wind fills the sail; the keel and the rope hold the boat near the harbor."),
                           ("Nothing.md", "```\ncode only\n```")):
            (y / name).write_text(text)
        cands, counts = similar(cb, bl, x, y)
        got = sorted((c["a"], c["b"]) for c in cands)
        want = [("note:Mitochondria.md", "note:Cell power.md"), ("note:Receptors.md", "note:Receptors.md")]
        if got != sorted(want):
            fails.append(f"candidates: got {got}")
        by = {(c["a"], c["b"]): c for c in cands}
        twin = by.get(("note:Receptors.md", "note:Receptors.md"))
        if not twin or abs(twin["score"] - 1.0) > 1e-9:
            fails.append("two notes with the same title and text do not score 1")
        mito = by.get(("note:Mitochondria.md", "note:Cell power.md"))
        if not mito or not set(mito["words"]) <= {"mitochondria", "produce", "produces", "energy", "oxidative", "phosphorylation", "across", "inner", "membrane"} or len(mito["words"]) != bl.TOP_TERMS:
            fails.append(f"the words that drove a pair are not its shared words: {mito and mito['words']}")
        if counts["pairs"] != 20 or counts["notes_a"] != 5 or counts["notes_b"] != 4 or counts["candidates"] != 2:
            fails.append(f"counts: got {counts}")
        if counts["pairs_at_or_above"][str(bl.THRESHOLD)] != 2 if str(bl.THRESHOLD) in counts["pairs_at_or_above"] else False:
            fails.append("the count at the threshold is not the number of candidates")
        if any(c["a"] in ("note:Empty.md", "note:Cooking.md", "note:Weak.md") or c["b"] in ("note:Sailing.md", "note:Nothing.md") for c in cands):
            fails.append("an empty, unrelated, or weakly related note was made a candidate")
        order = [hashlib.sha256(f"{SHUFFLE}|{c['a']}|{c['b']}".encode()).hexdigest() for c in cands]
        if order != sorted(order):
            fails.append("candidates are not in the fixed shuffle order")
        c2, n2 = similar(cb, bl, y, x)
        if sorted((c["b"], c["a"]) for c in c2) != got or n2["candidates"] != counts["candidates"]:
            fails.append("the candidates depend on which vault is named first")
        if any(abs(by[(c["b"], c["a"])]["score"] - c["score"]) > 1e-12 for c in c2):
            fails.append("a pair's score depends on which vault is named first")
    return fails, 8


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crossfield", required=True, help="the study's home, which holds crossfield_bridge.py and crossfield_baseline.py")
    ap.add_argument("--a", help="the first vault's folder")
    ap.add_argument("--b", help="the second vault's folder")
    ap.add_argument("--out", help="the counts file to write (no note names, no pair's score)")
    ap.add_argument("--private", help="the private file to write (the candidates; stays local)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    cb, bl = load(a.crossfield)
    fails, n = selftest(cb, bl)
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
    cands, counts = similar(cb, bl, ra, rb)
    rules = Path(bl.PRERUN)
    c = dict(rule="crossfield_baseline.py as it stands: note title plus body, its tokens and stop words, TF-IDF over every note of both vaults, "
                  f"cosine at or above {bl.THRESHOLD}", rules_file=str(rules), rules_sha256=hashlib.sha256(rules.read_bytes()).hexdigest(),
             a=dict(root=str(ra)), b=dict(root=str(rb)), known_answer_tests_passed=n, **counts)
    print(f"notes: {counts['notes_a']} and {counts['notes_b']}; pairs scored: {counts['pairs']}; pairs at zero: {counts['pairs_at_zero']}")
    print("pairs at or above each cut: " + ", ".join(f"{k}: {v}" for k, v in counts["pairs_at_or_above"].items()))
    print(f"candidates at or above {bl.THRESHOLD}: {counts['candidates']}, from {counts['notes_in_a_with_a_candidate']} notes of the first vault "
          f"and {counts['notes_in_b_with_a_candidate']} of the second")
    if a.out:
        for p in (Path(a.out), Path(a.private)):
            if p.exists():
                sys.exit(f"refusing to overwrite an earlier result: {p}")
        Path(a.out).write_text(json.dumps(c, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        Path(a.private).write_text(json.dumps(dict(rule=c["rule"], a=dict(root=str(ra)), b=dict(root=str(rb)), shuffle=SHUFFLE, candidates=cands),
                                              ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"written: {a.out} and {a.private}")
    else:
        print("counts only; nothing written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
