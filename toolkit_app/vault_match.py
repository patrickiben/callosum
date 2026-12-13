#!/usr/bin/env python3
"""vault_match.py: proposed matches between the notes of two whole vaults, scored by a local open-weight model.

Each note's text is the TF-IDF baseline's text, unchanged: the note's title plus its body, frontmatter and
fenced code removed, read as vault_similar.note_docs reads it (checked token for token before anything is
embedded). A local embedding model, served by Ollama on 127.0.0.1 only, turns each note's text into one
vector; a pair, one note from each vault, is scored by the cosine of its two vectors. Beside every pair the
script keeps the plain TF-IDF cosine, the bar any score must beat.

The model only embeds. It writes no text and judges nothing. A cosine is not a probability, and no pair is a
match until the author confirms it.

  vault_match.py --crossfield <study home> --a <vault> --b <vault>                               counts only, nothing written
  vault_match.py --crossfield <study home> --a <vault> --b <vault> --rules R --out C --private P  writes both result files
  vault_match.py --crossfield <study home> --selftest

Settings, each recorded in the counts file:
  --model   the Ollama model (default nomic-embed-text:v1.5); its name, digest, size and details are read from Ollama
  --prefix  put before every note's text (default "clustering: ", the model card's prefix for grouping texts,
            finding common topics and removing duplicates; both sides of a pair get the same prefix)
  --host    only 127.0.0.1 is accepted; --port defaults to 11434
A note longer than the model's context is split into consecutive pieces at word boundaries, in halves until
each piece fits; its vector is the token-weighted mean of the pieces' vectors, scaled to length one. Each note
is sent alone, so its vector never depends on the notes around it.

A note whose name is never a match key by the join's rule (vault_blend.unkeyed_names: a folder's front page, README
or index, or a file name several notes of the vault carry) is left out: no pair with it is scored, proposed, or used
by rule B.

Writing result files needs a rules file fixed beforehand; its hash is recorded. Its "model:" and "prefix:" lines
must equal this run's settings, and it fixes the cutoff in one of two ways: "cutoff: <number>", or
"cutoff_rule: far-apart <rate>", his rule B of 2026-11-16: inside each vault, the pairs of notes with no link and
no linked note in common; both vaults pooled; the cutoff is the score only <rate> of them reach (nearest rank).
Rule B reads no score between the two vaults. An optional "cutoff_expected: <number>" must come out again to
0.000001, or the run stops. A pair is proposed when its cosine is at or above the cutoff. --rules without
--out and --private prints the counts at its cutoff and writes nothing.

Standard library only. The only network use is HTTP to Ollama on 127.0.0.1, and only these calls:
GET /api/version, GET /api/tags, POST /api/show, POST /api/embed. It never pulls a model. It caches nothing:
vectors live in memory and only the two result files are written.
"""
import sys

sys.dont_write_bytecode = True

import argparse
import bisect
import hashlib
import http.client
import json
import math
import operator
import os
import re
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import vault_similar as vs  # noqa: E402
import vault_blend as vblend  # noqa: E402  (the join's rule for names that are never match keys)

HOST = "127.0.0.1"
PORT = 11434
MODEL = "nomic-embed-text:v1.5"
PREFIX = "clustering: "
ENDPOINTS = frozenset({("GET", "/api/version"), ("GET", "/api/tags"), ("POST", "/api/show"), ("POST", "/api/embed")})
TOO_LONG = "exceeds the context length"
CUTS = (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)
QUANTILES = ((0.5, "median"), (0.9, "p90"), (0.99, "p99"), (0.999, "p99.9"))
TRAINING_CUTOFF = {
    "nomic-embed-text:v1.5": "not stated on the model card; technical report arXiv 2402.01613 (February 2024)",
}


# ------------------------------------------------------------------ Ollama, on 127.0.0.1 only
class OllamaDown(Exception):
    """Nothing answers at the address: Ollama is not running."""


class OllamaError(Exception):
    """Ollama answered with an error."""


class Ollama:
    def __init__(self, host=HOST, port=PORT, timeout=300):
        if host != HOST:
            raise ValueError(f"refusing host {host!r}: only {HOST} is allowed")
        if not isinstance(port, int) or isinstance(port, bool) or not 0 < port < 65536:
            raise ValueError(f"not a port: {port!r}")
        self.host, self.port, self.timeout, self.calls = host, port, timeout, 0

    def call(self, method, path, body=None):
        if (method, path) not in ENDPOINTS:
            raise ValueError(f"refusing {method} {path}: not one of the allowed Ollama calls")
        conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)     # no proxy is ever used
        try:
            data = None if body is None else json.dumps(body).encode("utf-8")
            conn.request(method, path, body=data, headers={"Content-Type": "application/json"} if data else {})
            resp = conn.getresponse()
            raw = resp.read()
        except ConnectionRefusedError as e:
            raise OllamaDown(f"nothing answers at http://{self.host}:{self.port}") from e
        except OSError as e:
            raise OllamaError(f"{method} {path}: {e}") from e
        finally:
            conn.close()
        self.calls += 1
        try:
            d = json.loads(raw)
        except ValueError:
            raise OllamaError(f"{method} {path}: HTTP {resp.status}, the answer is not JSON")
        if resp.status != 200:
            raise OllamaError((d.get("error") if isinstance(d, dict) else None) or f"{method} {path}: HTTP {resp.status}")
        return d


def model_facts(cl, model):
    """What Ollama reports about the model: name, digest, size, details, context, and the server's version."""
    version = cl.call("GET", "/api/version").get("version")
    tags = cl.call("GET", "/api/tags").get("models") or []
    hit = [m for m in tags if model in (m.get("name"), m.get("model"))]
    if not hit:
        raise SystemExit(f"STOP: Ollama has no model named {model}. This script never downloads one. Nothing written.")
    m = hit[0]
    show = cl.call("POST", "/api/show", {"model": model})
    info = show.get("model_info") or {}
    arch = info.get("general.architecture", "")
    caps = show.get("capabilities") or m.get("capabilities") or []
    if "embedding" not in caps:
        raise SystemExit(f"STOP: {model} is not an embedding model (capabilities: {caps}). Nothing written.")
    lic = [ln.strip() for ln in (show.get("license") or "").splitlines() if ln.strip()]
    return dict(name=m.get("name"), digest=m.get("digest"), size=m.get("size"), modified_at=m.get("modified_at"),
                details=m.get("details"), capabilities=caps, ollama_version=version, architecture=arch,
                context_length=info.get(f"{arch}.context_length"), embedding_length=info.get(f"{arch}.embedding_length"),
                parameter_count=info.get("general.parameter_count"), parameters=show.get("parameters"),
                license=" ".join(lic[:2]) if lic else None,
                training_cutoff=TRAINING_CUTOFF.get(m.get("name"), "not known to this script"))


def ollama_embedder(cl, model, dim=None):
    """A function text -> (vector, tokens read) for one text, with truncation off."""
    def embed(text):
        d = cl.call("POST", "/api/embed", {"model": model, "input": text, "truncate": False})
        vs_ = d.get("embeddings") or []
        if len(vs_) != 1:
            raise OllamaError(f"expected one vector, got {len(vs_)}")
        v = [float(x) for x in vs_[0]]
        if dim is not None and len(v) != dim:
            raise OllamaError(f"expected {dim} numbers in a vector, got {len(v)}")
        if not all(math.isfinite(x) for x in v):
            raise OllamaError("a vector holds a number that is not finite")
        return v, int(d.get("prompt_eval_count") or 0)
    return embed


# ------------------------------------------------------------------ the measure
def unit(v):
    n = math.sqrt(sum(x * x for x in v))
    if n == 0:
        raise ValueError("a vector of length zero has no direction")
    return [x / n for x in v]


def dot(u, v):
    return sum(map(operator.mul, u, v))


def embed_text(embed, prefix, text):
    """One unit vector for a text; the pieces it took ([tokens of each]). A text over the model's context is
    split at word boundaries into halves until each piece fits; the pieces' vectors are averaged, each weighted
    by its tokens, then scaled to length one."""
    pieces = []

    def go(s, words):
        try:
            v, n = embed(prefix + s)
        except OllamaError as e:
            if TOO_LONG not in str(e):
                raise
            if words is None:
                words = s.split()
            if len(words) < 2:
                raise OllamaError("a single word is longer than the model's context") from e
            h = len(words) // 2
            go(" ".join(words[:h]), words[:h])
            go(" ".join(words[h:]), words[h:])
            return
        pieces.append((unit(v), max(n, 1)))

    go(text, None)
    if len(pieces) == 1:
        return pieces[0][0], [pieces[0][1]]
    dim = len(pieces[0][0])
    s = [sum(v[k] * n for v, n in pieces) for k in range(dim)]
    return unit(s), [n for _, n in pieces]


def ranks(xs):
    """Average ranks, 1-based; tied values share the mean of their positions."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(x, y):
    """Spearman's rank correlation with average ranks for ties; None when it is not defined."""
    n = len(x)
    if n != len(y) or n < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / n, sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def dist(scores, cuts=CUTS):
    asc = sorted(scores)
    n = len(asc)
    d = dict(pairs=n, min=round(asc[0], 6))
    for q, name in QUANTILES:
        d[name] = round(asc[max(0, math.ceil(q * n) - 1)], 6)              # nearest rank
    d["max"] = round(asc[-1], 6)
    d["mean"] = round(sum(asc) / n, 6)
    d["at_or_above"] = {f"{c:g}": n - bisect.bisect_left(asc, c) for c in cuts}
    return d


# ------------------------------------------------------------------ the notes
def note_texts(cb, bl, root):
    """Each note's id, title, and text, read as vault_similar.note_docs reads it; STOP unless the tokens of
    every text equal note_docs' tokens for that note."""
    ids, titles, docs = vs.note_docs(cb, bl, root)
    root = str(root)
    vnodes, _, _ = cb.build_vault(root)
    paths = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith(".") and d != "__pycache__")
        for fn in sorted(fns):
            if fn.lower().endswith(".md"):
                p = os.path.join(dp, fn)
                paths["note:" + cb.nfc(os.path.relpath(p, root))] = p
    texts = []
    for nid, title, doc in zip(ids, titles, docs):
        with open(paths[nid], encoding="utf-8", errors="replace") as f:
            raw = f.read()
        _, body = cb.split_frontmatter(raw)
        text = title + "\n" + cb.FENCE_RE.sub(" ", body)
        if bl.tokens(text) != doc:
            sys.exit("STOP: a note's text differs from the text the TF-IDF baseline reads; nothing written")
        texts.append(text)
    return ids, titles, texts, docs


def embed_vault(embed, prefix, texts):
    vecs, pieces = [], []
    for t in texts:
        v, p = embed_text(embed, prefix, t)
        vecs.append(v)
        pieces.append(p)
    return vecs, pieces


def not_keys(cb, root, ids):
    """Indexes of the notes the matcher leaves out, by the join's own rule (vault_blend.unkeyed_names, the author's
    rule of 2026-11-15): a folder's front page (README, index), or a file name several notes of the vault carry.
    It neither proposes a pair with such a note nor relies on one (rule B leaves them out too)."""
    nodes, _, _ = cb.build_vault(str(root))
    skip = vblend.unkeyed_names(cb, nodes)
    return {i for i, nid in enumerate(ids) if cb.norm_title(nodes[nid]["label"]) in skip}


def match(cb, bl, embed, prefix, root_a, root_b):
    """Every cross-vault pair of notes the rule keeps, with its model cosine and its TF-IDF cosine."""
    a_ids, a_titles, a_texts, a_docs = note_texts(cb, bl, root_a)
    b_ids, b_titles, b_texts, b_docs = note_texts(cb, bl, root_b)
    out_a, out_b = not_keys(cb, root_a, a_ids), not_keys(cb, root_b, b_ids)
    va, pa = embed_vault(embed, prefix, a_texts)
    vb, pb = embed_vault(embed, prefix, b_texts)
    _, tf = bl.tfidf(a_docs + b_docs)                     # one corpus, every note of both vaults, as vault_similar does
    ta, tb = tf[:len(a_ids)], tf[len(a_ids):]
    pairs = [(i, j, dot(u, v), bl.cosine(ta[i], tb[j])) for i, u in enumerate(va) if i not in out_a
             for j, v in enumerate(vb) if j not in out_b]
    return dict(a=dict(ids=a_ids, titles=a_titles, vecs=va, pieces=pa, left_out=out_a),
                b=dict(ids=b_ids, titles=b_titles, vecs=vb, pieces=pb, left_out=out_b), pairs=pairs, bar=bl.THRESHOLD)


# ------------------------------------------------------------------ which proposals can be glue
# A "Same thing" mark puts a pair into the span A <- S -> B whose pushout is the join. The join keeps the notes of
# each vault apart (both of its maps from a vault into the join are one-to-one) exactly when both legs of S are
# one-to-one, that is, when the glued pairs form a matching: no note in two glued pairs. If a1 and a2 were both glued
# to b, the join would make a1 = b = a2. So only a matching of proposals can be glue; the rest can only be links.

def one_to_one(pairs):
    """The greedy matching of proposals [(a, b, score)]: from the highest score down, a pair is kept unless one of
    its notes is already used; ties broken by the note ids. Because the score is the same both ways, it is a stable
    matching: every proposal left out has a note whose kept partner scores at least as high."""
    used_a, used_b, out = set(), set(), []
    for a, b, s in sorted(pairs, key=lambda p: (-p[2], p[0], p[1])):
        if a not in used_a and b not in used_b:
            out.append((a, b, s))
            used_a.add(a)
            used_b.add(b)
    return out


def mutual_best(pairs):
    """Proposals whose two notes are each other's highest-scoring proposal (ties broken by the note ids)."""
    best_a, best_b = {}, {}
    for a, b, s in pairs:
        if a not in best_a or (-s, b) < (-best_a[a][0], best_a[a][1]):
            best_a[a] = (s, b)
        if b not in best_b or (-s, a) < (-best_b[b][0], best_b[b][1]):
            best_b[b] = (s, a)
    return sorted((a, b, s) for a, b, s in pairs if best_a[a][1] == b and best_b[b][1] == a)


def merged_if_all_glued(pairs):
    """What gluing every proposal would do to the join: its groups (connected parts of the proposal graph) and how
    many notes of each vault would be made one with another note of the same vault."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b, _ in pairs:
        parent[find(("a", a))] = find(("b", b))
    groups = {}
    for x in list(parent):
        groups.setdefault(find(x), []).append(x)
    sizes = [(sum(1 for s, _ in g if s == "a"), sum(1 for s, _ in g if s == "b")) for g in groups.values()]
    return dict(groups=len(sizes), a_notes_merged=sum(na for na, _ in sizes if na > 1), b_notes_merged=sum(nb for _, nb in sizes if nb > 1),
                largest_group_a=max((na for na, _ in sizes), default=0), largest_group_b=max((nb for _, nb in sizes), default=0))


def glue_counts(pairs, bar_of):
    """The one-to-one part of a set of proposals, beside the bar; bar_of(a, b) is the pair's TF-IDF cosine."""
    m, mb = one_to_one(pairs), mutual_best(pairs)
    per_a = {}
    for a, _, _ in pairs:
        per_a[a] = per_a.get(a, 0) + 1
    per_b = {}
    for _, b, _ in pairs:
        per_b[b] = per_b.get(b, 0) + 1
    return dict(one_to_one=len(m), one_to_one_also_bar=sum(1 for a, b, _ in m if bar_of(a, b)), mutual_best=len(mb),
                links_only=len(pairs) - len(m), most_proposals_for_one_note_a=max(per_a.values(), default=0),
                most_proposals_for_one_note_b=max(per_b.values(), default=0), if_all_glued=merged_if_all_glued(pairs))


def compare_at(res, cutoff):
    """At one cutoff: pairs the model passes, how many of them the bar also passes, how many are new, the bar's
    pairs the model leaves out, notes of each vault with at least one, and the rank agreement on pairs both pass."""
    bar = res["bar"]
    passed = [p for p in res["pairs"] if p[2] >= cutoff]
    both = [p for p in passed if p[3] >= bar]
    n_bar = sum(1 for p in res["pairs"] if p[3] >= bar)
    rho = spearman([p[2] for p in both], [p[3] for p in both])
    tf = {(p[0], p[1]): p[3] for p in passed}
    return dict(cutoff=cutoff, pairs_passed=len(passed), also_at_or_above_the_bar=len(both), new=len(passed) - len(both),
                bar_pairs_left_out=n_bar - len(both), notes_in_a_with_one=len({p[0] for p in passed}),
                notes_in_b_with_one=len({p[1] for p in passed}),
                rank_agreement_on_pairs_both_pass=None if rho is None else round(rho, 4),
                glue=glue_counts([(p[0], p[1], p[2]) for p in passed], lambda a, b: tf[(a, b)] >= bar))


def counts_of(res, cutoffs=()):
    pairs = res["pairs"]
    m = [p[2] for p in pairs]
    t = [p[3] for p in pairs]
    split = lambda side: sum(1 for p in res[side]["pieces"] if len(p) > 1)
    tokens = lambda side: sorted(sum(p) for p in res[side]["pieces"])
    rho = spearman(m, t)
    return dict(notes_a=len(res["a"]["ids"]), notes_b=len(res["b"]["ids"]), pairs=len(pairs),
                notes_left_out_a=len(res["a"]["left_out"]), notes_left_out_b=len(res["b"]["left_out"]),
                notes_split_a=split("a"), notes_split_b=split("b"),
                tokens_per_note_max_a=tokens("a")[-1], tokens_per_note_max_b=tokens("b")[-1],
                model_scores=dist(m), bar=res["bar"], bar_pairs=sum(1 for x in t if x >= res["bar"]),
                rank_agreement_all_pairs=None if rho is None else round(rho, 4),
                at_cutoffs=[compare_at(res, c) for c in cutoffs])


# ------------------------------------------------------------------ rule B: the cutoff from inside each vault
# His choice of 2026-11-16 ("Yes, rule B"): inside each of the two vaults, take every pair of notes that are far
# apart in that vault's own links (no link either way and no linked note in common, so link distance 3 or more,
# or not joined at all); pool both vaults' far-apart pairs; the cutoff is the score that only `rate` of them reach
# (nearest rank: the value at position ceil((1 - rate) n) of the n scores sorted low to high). It reads no score
# between the two vaults.

def note_links(cb, root, ids):
    """Two-way links between the notes of one vault, from the reader's links_to edges (a link counts both ways)."""
    _, edges, _ = cb.build_vault(str(root))
    idx = {k: i for i, k in enumerate(ids)}
    adj = [set() for _ in ids]
    for s, t, kind in edges:
        if kind == "links_to" and s in idx and t in idx and s != t:
            adj[idx[s]].add(idx[t])
            adj[idx[t]].add(idx[s])
    return adj


def far_pairs(adj):
    """Pairs (i, j), i < j, with no link and no linked note in common."""
    out = []
    for i in range(len(adj)):
        near = set(adj[i])
        for v in adj[i]:
            near |= adj[v]
        out.extend((i, j) for j in range(i + 1, len(adj)) if j not in near)
    return out


def nearest_rank(scores, q):
    s = sorted(scores)
    return s[max(0, math.ceil(q * len(s)) - 1)]


def far_apart_cutoff(cb, res, root_a, root_b, rate):
    """Rule B on one run: the cutoff, and the counts it rests on."""
    scores, per = [], {}
    for side, root in (("a", root_a), ("b", root_b)):
        vecs, lo = res[side]["vecs"], res[side]["left_out"]
        fp = [(i, j) for i, j in far_pairs(note_links(cb, root, res[side]["ids"])) if i not in lo and j not in lo]
        per[side] = len(fp)
        scores += [dot(vecs[i], vecs[j]) for i, j in fp]
    need = math.ceil(1 / rate)
    if len(scores) < need:
        sys.exit(f"STOP: rule B needs at least {need} far-apart pairs inside the two vaults; they have {len(scores)}. Nothing written.")
    cut = nearest_rank(scores, 1 - rate)
    return cut, dict(rate=rate, far_pairs_a=per["a"], far_pairs_b=per["b"], far_pairs=len(scores),
                     far_pairs_at_or_above=sum(1 for s in scores if s >= cut))


# ------------------------------------------------------------------ the rules file fixed beforehand
NUM = r"([0-9]*\.?[0-9]+)"


def read_rules(path):
    """model, prefix, and exactly one of: "cutoff: <number>" or "cutoff_rule: far-apart <rate>" (rule B), with an
    optional "cutoff_expected: <number>" the rule must give again (to 0.000001) on the same vaults."""
    text = Path(path).read_text(encoding="utf-8")

    def one(key, pat, need):
        hits = re.findall(pat, text, re.M)
        if len(hits) > 1 or (need and not hits):
            sys.exit(f'STOP: the rules file must hold exactly one "{key}:" line; it holds {len(hits)}. Nothing written.')
        return hits[0] if hits else None

    got = dict(model=one("model", r"^model:\s*(\S+)\s*$", True), prefix=one("prefix", r'^prefix:\s*"(.*)"\s*$', True))
    cut = one("cutoff", rf"^cutoff:\s*{NUM}\s*$", False)
    rate = one("cutoff_rule", rf"^cutoff_rule:\s*far-apart\s+{NUM}\s*$", False)
    exp = one("cutoff_expected", rf"^cutoff_expected:\s*{NUM}\s*$", False)
    if (cut is None) == (rate is None):
        sys.exit('STOP: the rules file must hold exactly one of a "cutoff:" line or a "cutoff_rule: far-apart <rate>" line. Nothing written.')
    got["cutoff"] = None if cut is None else float(cut)
    got["rate"] = None if rate is None else float(rate)
    got["expected"] = None if exp is None else float(exp)
    if got["cutoff"] is not None and not 0 < got["cutoff"] <= 1:
        sys.exit("STOP: the rules file's cutoff is not above 0 and at most 1. Nothing written.")
    if got["rate"] is not None and not 0 < got["rate"] < 1:
        sys.exit("STOP: the rules file's far-apart rate is not between 0 and 1. Nothing written.")
    return got


# ------------------------------------------------------------------ known-answer tests
def selftest_math():
    """Checks that need no model: the address and call guards, ranks, the split of a long text."""
    fails = []
    for h in ("localhost", "0.0.0.0", "::1", "127.0.0.2", "10.0.0.1", "127.0.0.1.example.org", "example.org", ""):
        try:
            Ollama(host=h)
            fails.append(f"host {h!r} was not refused")
        except ValueError:
            pass
    try:
        Ollama().call("POST", "/api/pull", {"model": "x"})
        fails.append("a pull was not refused")
    except ValueError:
        pass
    except Exception as e:                                     # anything but a refusal before connecting is wrong
        fails.append(f"a pull was not refused before connecting: {e}")
    rho = spearman([1, 2, 3, 4, 5], [5, 6, 7, 8, 7])            # worked by hand: 8 / sqrt(95)
    if rho is None or abs(rho - 8 / math.sqrt(95)) > 1e-12:
        fails.append(f"rank agreement on the hand-worked case: got {rho}")
    if spearman([1, 1, 1], [1, 2, 3]) is not None:
        fails.append("rank agreement is given when one list has no spread")
    seen = []

    def fake(s):                                                # planted: a text of more than four words is too long
        seen.append(s)
        w = s.split()
        if len(w) > 4:
            raise OllamaError("the input length exceeds the context length")
        return [float(len(w)), 1.0], len(w)
    v, p = embed_text(fake, "P: ", "one two three four five six")       # P: one two three / P: four five six -> 4 words each
    if p != [4, 4] or abs(math.sqrt(sum(x * x for x in v)) - 1) > 1e-12 or not all(s.startswith("P: ") for s in seen):
        fails.append(f"a long text is not split in halves with the prefix on each piece: {p}, {seen}")
    v1, p1 = embed_text(fake, "P: ", "one two")
    if p1 != [3] or abs(v1[0] - 3 / math.sqrt(10)) > 1e-12:
        fails.append("a short text is not sent whole")
    path = [{1}, {0, 2}, {1, 3}, {2, 4}, {3}]                  # worked by hand: a chain 0-1-2-3-4; far apart = distance 3 or more
    if far_pairs(path) != [(0, 3), (0, 4), (1, 4)]:
        fails.append(f"far-apart pairs on a chain of five: got {far_pairs(path)}")
    if nearest_rank(list(range(1, 1001)), 1 - 0.001) != 999 or nearest_rank([5, 1, 4, 2, 3], 0.5) != 3:
        fails.append("the nearest-rank cutoff is not the hand-worked value")
    # worked by hand: greedy keeps (a1,b1) .9, skips (a2,b1) and (a1,b2), keeps (a3,b2) .7, skips (a2,b2); total 1.6, while the
    # best total is (a1,b2) + (a2,b1) = 1.65, so it is the stable matching, not the heaviest one. Each other's best: only (a1,b1).
    planted = [("a1", "b1", .9), ("a1", "b2", .8), ("a2", "b1", .85), ("a2", "b2", .5), ("a3", "b2", .7)]
    m = one_to_one(planted)
    blocking = [(a, b) for a, b, s in planted if (a, b, s) not in m
                and all(s > t for x, y, t in m if x == a) and all(s > t for x, y, t in m if y == b)]
    if [(a, b) for a, b, _ in m] != [("a1", "b1"), ("a3", "b2")] or blocking:
        fails.append(f"the one-to-one matching is not the hand-worked one, or a proposal blocks it: {m}, {blocking}")
    if [(a, b) for a, b, _ in mutual_best(planted)] != [("a1", "b1")]:
        fails.append(f"each other's best: got {mutual_best(planted)}")
    if merged_if_all_glued(planted) != dict(groups=1, a_notes_merged=3, b_notes_merged=2, largest_group_a=3, largest_group_b=2) or \
            merged_if_all_glued([("a1", "b1", 1), ("a2", "b2", 1)])["a_notes_merged"] != 0:
        fails.append(f"what gluing all proposals would merge: got {merged_if_all_glued(planted)}")
    return fails, 11


PLANTED = {
    "x": {
        "Receptors.md": "Metabotropic glutamate receptor 5 signaling shapes synaptic plasticity in the hippocampus during learning and memory.",
        "README.md": "Metabotropic glutamate receptor 5 signaling shapes synaptic plasticity in the hippocampus during learning and memory.",
        "Mitochondria.md": "Mitochondria make most of the energy of a cell by oxidative phosphorylation along their inner membrane.",
        "Sourdough.md": "A sourdough loaf needs flour, water, salt and a lively starter, then a long proof and a very hot oven.",
        "Tides long.md": " ".join(["The ocean tide rises and falls twice each day because the gravity of the moon pulls on the sea, "
                                     "and the sun adds a smaller pull, so spring tides come at new and full moon."] * 120),
    },
    "y": {
        "Receptors.md": "Metabotropic glutamate receptor 5 signaling shapes synaptic plasticity in the hippocampus during learning and memory.",
        "README.md": "Metabotropic glutamate receptor 5 signaling shapes synaptic plasticity in the hippocampus during learning and memory.",
        "Cell power.md": "The inner membrane of each mitochondrion drives ATP production through the electron transport chain, powering the cell.",
        "Moon and sea.md": "The pull of the moon's gravity raises the sea twice a day, giving high and low tides along the coast.",
        "Tax filing.md": "Quarterly estimated tax payments are due in April, June, September and January for self-employed filers.",
    },
}
RELATED = {("note:Receptors.md", "note:Receptors.md"), ("note:Mitochondria.md", "note:Cell power.md"), ("note:Tides long.md", "note:Moon and sea.md")}


def selftest_model(cb, bl, embed, prefix):
    """Planted notes with known answers, scored by the real model."""
    fails, report = [], {}
    with tempfile.TemporaryDirectory(prefix="vault_match_") as td:
        x, y = Path(td) / "x", Path(td) / "y"
        x.mkdir()
        y.mkdir()
        for folder, side in ((x, "x"), (y, "y")):
            for name, text in PLANTED[side].items():
                (folder / name).write_text(text, encoding="utf-8")
        res = match(cb, bl, embed, prefix, x, y)
        a, b = res["a"]["ids"], res["b"]["ids"]
        score = {(a[i], b[j]): s for i, j, s, _ in res["pairs"]}
        if any("note:README.md" in k for k in score) or len(score) != 16:     # planted: a README in each vault, same text as Receptors
            fails.append("a pair with a front-page note (README) was scored; the matcher must leave such notes out")
        twin = score[("note:Receptors.md", "note:Receptors.md")]
        report["identical_pair"] = round(twin, 9)
        if abs(twin - 1) > 1e-6:
            fails.append(f"two identical notes do not score 1: {twin}")
        if max(score.values()) != twin:
            fails.append("two identical notes are not the highest pair")
        for ka, kb in RELATED:
            best_b = max((s, k[1]) for k, s in score.items() if k[0] == ka)[1]
            best_a = max((s, k[0]) for k, s in score.items() if k[1] == kb)[1]
            if best_b != kb or best_a != ka:
                fails.append(f"a planted related pair is not each note's best partner: {ka} / {kb}")
        rel = [s for k, s in score.items() if k in RELATED]
        unrel = [s for k, s in score.items() if k not in RELATED]
        report["related_lowest"], report["unrelated_highest"] = round(min(rel), 4), round(max(unrel), 4)
        if not max(unrel) < min(rel):
            fails.append(f"an unrelated pair scores as high as a related one: {max(unrel):.4f} against {min(rel):.4f}")
        long_i = a.index("note:Tides long.md")
        pieces = res["a"]["pieces"][long_i]
        report["long_note_pieces"] = len(pieces)
        if len(pieces) < 2 or abs(math.sqrt(sum(t * t for t in res["a"]["vecs"][long_i])) - 1) > 1e-9:
            fails.append(f"the planted note longer than the model's context was not split into pieces of unit-length mean: {pieces}")
        res2 = match(cb, bl, embed, prefix, y, x)
        swapped = {(res2["b"]["ids"][j], res2["a"]["ids"][i]): s for i, j, s, _ in res2["pairs"]}
        diff = max(abs(swapped[k] - s) for k, s in score.items())
        report["largest_change_when_vaults_swap"] = diff
        if diff > 1e-9:
            fails.append(f"a pair's score depends on which vault is named first (by {diff})")
        t = PLANTED["x"]["Mitochondria.md"]
        v1, _ = embed(prefix + t)
        v2, _ = embed(prefix + t)
        v0, _ = embed(t)
        report["largest_change_on_repeat"] = max(abs(p - q) for p, q in zip(v1, v2))
        if report["largest_change_on_repeat"] > 1e-6:
            fails.append("the same text sent twice gives a different vector")
        if prefix and dot(unit(v1), unit(v0)) > 1 - 1e-6:
            fails.append("the prefix makes no difference to the vector, so it may not reach the model")
    return fails, 9, report


# ------------------------------------------------------------------ run
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crossfield", required=True, help="the study's home, which holds crossfield_bridge.py and crossfield_baseline.py")
    ap.add_argument("--a", help="the first vault's folder")
    ap.add_argument("--b", help="the second vault's folder")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--prefix", default=PREFIX)
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--rules", help="the rules file fixed beforehand (model, prefix, cutoff); needed to write")
    ap.add_argument("--out", help="the counts file to write (no note names, no pair's score)")
    ap.add_argument("--private", help="the private file to write (the proposed pairs; stays local)")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    try:
        cl = Ollama(a.host, a.port)
    except ValueError as e:
        sys.exit(f"STOP: {e}. Nothing read, nothing written.")
    fails, n0 = selftest_math()
    if fails:
        print("KNOWN-ANSWER TEST FAILED; nothing written:")
        print("\n".join("  " + f for f in fails))
        return 1
    cb, bl = vs.load(a.crossfield)
    writing = bool(a.out or a.private)
    if writing and not (a.out and a.private and a.rules):
        sys.exit("to write, give --rules, --out and --private together (--rules alone gives counts at its cutoff and writes nothing)")
    rules = read_rules(a.rules) if a.rules else None
    if rules and (rules["model"], rules["prefix"]) != (a.model, a.prefix):
        sys.exit("STOP: the rules file's model or prefix differs from this run's settings. Nothing written.")
    if writing:
        for p in (Path(a.out), Path(a.private)):
            if p.exists():
                sys.exit(f"refusing to overwrite an earlier result: {p}")
    t0 = time.time()
    try:
        facts = model_facts(cl, a.model)
        embed = ollama_embedder(cl, a.model, facts["embedding_length"])
        fails, n1, report = selftest_model(cb, bl, embed, a.prefix)
        if fails:
            print("KNOWN-ANSWER TEST FAILED; nothing written:")
            print("\n".join("  " + f for f in fails))
            return 1
        print(f"known-answer tests: all {n0 + n1} passed (identical pair {report['identical_pair']}; "
              f"lowest related {report['related_lowest']}; highest unrelated {report['unrelated_highest']})")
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
        res = match(cb, bl, embed, a.prefix, ra, rb)
    except OllamaDown as e:
        print(f"Ollama is not running ({e}). Start a local instance and try again. Nothing written.")
        return 3
    except OllamaError as e:
        print(f"Ollama answered with an error: {e}. Nothing written.")
        return 3
    cut, rule_b = None, None
    if rules and rules["rate"] is not None:
        cut, rule_b = far_apart_cutoff(cb, res, ra, rb, rules["rate"])
        if rules["expected"] is not None and abs(cut - rules["expected"]) > 1e-6:
            print(f"STOP: rule B gives {cut:.6f} on these vaults, not the {rules['expected']} the rules file expects: the vaults, "
                  f"the model or the prefix changed. Nothing written.")
            return 1
    elif rules:
        cut = rules["cutoff"]
    counts = counts_of(res, [cut] if rules else [])
    print(f"notes: {counts['notes_a']} and {counts['notes_b']}; pairs scored: {counts['pairs']}; "
          f"notes split to fit the model: {counts['notes_split_a']} and {counts['notes_split_b']}")
    print(f"notes left out by the rule on front pages and shared names: {counts['notes_left_out_a']} and {counts['notes_left_out_b']}")
    md = counts["model_scores"]
    print(f"model cosine: min {md['min']}, median {md['median']}, p90 {md['p90']}, p99 {md['p99']}, p99.9 {md['p99.9']}, max {md['max']}")
    print("pairs at or above each cut: " + ", ".join(f"{k}: {v}" for k, v in md["at_or_above"].items()))
    print(f"pairs at or above the TF-IDF bar {counts['bar']}: {counts['bar_pairs']}; rank agreement with TF-IDF over all pairs: "
          f"{counts['rank_agreement_all_pairs']}")
    if rule_b:
        print(f"rule B: {rule_b['far_pairs']} far-apart pairs inside the two vaults ({rule_b['far_pairs_a']} and {rule_b['far_pairs_b']}); "
              f"{rule_b['far_pairs_at_or_above']} of them reach the cutoff {cut:.6f}")
    if rules:
        k = counts["at_cutoffs"][0]
        print(f"at the cutoff {cut:.6f}: {k['pairs_passed']} pairs proposed ({k['also_at_or_above_the_bar']} also at or above the TF-IDF bar, "
              f"{k['new']} new); notes with one: {k['notes_in_a_with_one']} and {k['notes_in_b_with_one']}")
    if not writing:
        print("counts only; nothing written")
        return 0
    c = res
    proposed = sorted((p for p in c["pairs"] if p[2] >= cut), key=lambda p: (-p[2], c["a"]["ids"][p[0]], c["b"]["ids"][p[1]]))
    rules_path = Path(a.rules).resolve()
    how = (f"rule B: the score only {rules['rate']:g} of the far-apart pairs inside the two vaults reach (no link and no linked note "
           f"in common; both vaults pooled; nearest rank), here {cut:.6f}") if rule_b else f"{cut}, a number"
    out = dict(rule=f"cosine of the two notes' vectors from {a.model} with the prefix {a.prefix!r}, at or above the cutoff fixed beforehand "
                    f"in the rules file ({how}); the TF-IDF cosine is kept beside each pair as the bar",
               cutoff=cut, rule_b=rule_b, rules_file=str(rules_path), rules_sha256=hashlib.sha256(rules_path.read_bytes()).hexdigest(),
               model=facts, prefix=a.prefix, host=a.host, port=a.port, truncate=False,
               long_notes="split at word boundaries in halves until each piece fits; token-weighted mean of the pieces' vectors, scaled to length one",
               one_note_per_request=True, a=dict(root=str(ra)), b=dict(root=str(rb)),
               known_answer_tests_passed=n0 + n1, known_answer_report=report, ollama_calls=cl.calls,
               seconds=round(time.time() - t0, 1), **counts)
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    Path(a.private).write_text(json.dumps(dict(rule=out["rule"], model=dict(name=facts["name"], digest=facts["digest"]), prefix=a.prefix,
                                               cutoff=cut, bar=c["bar"], a=dict(root=str(ra)), b=dict(root=str(rb)),
                                               proposed=[dict(a=c["a"]["ids"][i], b=c["b"]["ids"][j], a_title=c["a"]["titles"][i],
                                                              b_title=c["b"]["titles"][j], score=s, tfidf=t, tfidf_at_or_above_bar=t >= c["bar"])
                                                         for i, j, s, t in proposed],
                                               all_pairs=dict(about="every pair the rule keeps: [index in a_ids, index in b_ids, model cosine, TF-IDF cosine]; "
                                                                    "notes left out (front pages, shared names) have no pair",
                                                              left_out_a=[c["a"]["ids"][i] for i in sorted(c["a"]["left_out"])],
                                                              left_out_b=[c["b"]["ids"][j] for j in sorted(c["b"]["left_out"])],
                                                              a_ids=c["a"]["ids"], b_ids=c["b"]["ids"], a_titles=c["a"]["titles"],
                                                              b_titles=c["b"]["titles"], pairs=[[i, j, s, t] for i, j, s, t in c["pairs"]])),
                                          ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"proposed at or above {cut}: {len(proposed)}")
    print(f"written: {a.out} and {a.private}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
