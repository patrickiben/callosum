"""Exact distances through the join and group comparisons."""
import collections, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import crossfield_bridge as cb          # the first step's script, used unchanged
import crossfield_baseline as bl        # the TF-IDF baseline's script, used unchanged

DEPTH = 3
RULE_KEYS = ('cross_min', 'pairings_min', 'concentration_max', 'similar_cut', 'similar_max')


# ------------------------------------------------------------------ the pieces
def rules_from_text(text):
    sec = text.split('## Decision rules', 1)[1]
    out = {}
    for k in RULE_KEYS:
        m = re.search(r'^%s:\s*([0-9.]+)\s*$' % k, sec, re.M)
        if not m:
            raise ValueError('rule %s missing from the pre-run file' % k)
        out[k] = float(m.group(1))
    return out


def pair_classes(named, nbr, cites):
    """named {note: set(rows)} for every note; nbr {note: set(notes)}; cites {row: set(works)}.
    Returns (obvious set of (n, w), cross dict (n, w) -> set of rows r' that produce it)."""
    own = {n: set().union(*(cites.get(r, set()) for r in named[n])) if named[n] else set() for n in named}
    obvious = {(n, w) for n in named for w in own[n]}
    cross = collections.defaultdict(set)
    for n in sorted(named):
        for m in sorted(nbr.get(n, ())):
            if m == n:
                continue
            for r2 in sorted(named.get(m, ())):
                for w in cites.get(r2, ()):
                    if w not in own[n]:
                        cross[(n, w)].add(r2)
    return obvious, dict(cross)


def pairing(named_n, r2):
    return (','.join(sorted(named_n, key=bl.rowkey)) if named_n else 'none', r2)


def measures(named, cross, sim, cut):
    """Count, pairings, per-row shares, concentration, and similarity split for the cross-project pairs."""
    n = len(cross)
    pairings = {pairing(named[p[0]], r2) for p, rs in cross.items() for r2 in rs}
    per_row = collections.Counter(r2 for rs in cross.values() for r2 in rs)
    shares = {r: per_row[r] / n for r in per_row} if n else {}
    conc_row = max(sorted(shares), key=lambda r: shares[r]) if shares else None
    similar = sum(1 for p in cross if sim(p) >= cut)
    return dict(pairs=n, pairings=len(pairings), share_by_row=shares, concentration=(shares[conc_row] if conc_row else 0.0),
                concentration_row=conc_row, at_or_above_cut=similar, below_cut=n - similar)


def decide(m, R):
    n = m['pairs']
    share_sim = (m['at_or_above_cut'] / n) if n else 0.0
    if n < R['cross_min'] or m['concentration'] >= R['concentration_max'] or share_sim >= R['similar_max']:
        return 'RETHINK THE INPUTS'
    if n >= R['cross_min'] and m['pairings'] >= R['pairings_min'] and m['below_cut'] * 2 > n:
        return 'GO ON'
    return 'NEITHER'


def exact_cross_pairs(P, notes, works, depth):
    """(n, w) -> undirected distance, for notes and works within `depth` in the pushout P (inputs were disjoint)."""
    adj = collections.defaultdict(set)
    for s, t, *_ in P['edges']:
        if s != t:
            adj[s].add(t)
            adj[t].add(s)
    wclass = collections.defaultdict(set)
    for w in works:
        wclass[P['find'](('P', w))].add(w)
    out = {}
    for n in notes:
        src = P['find'](('V', n))
        dist, frontier = {src: 0}, [src]
        for d in range(1, depth + 1):
            nxt = []
            for x in frontier:
                for y in sorted(adj[x]):
                    if y not in dist:
                        dist[y] = d
                        nxt.append(y)
            frontier = nxt
        for c, dd in dist.items():
            for w in wclass.get(c, ()):
                out[(n, w)] = dd
    return out


# ------------------------------------------------------------------ known-answer tests
def selftest():
    ok = []

    def check(cond, what):
        ok.append((bool(cond), what))

    # pair classes on a tiny pair of graphs: notes a-b-c linked, d alone; R1 cites w1 w2, R2 cites w2 w3
    named = {'a': {'R1'}, 'b': {'R2'}, 'c': set(), 'd': {'R2'}}
    nbr = {'a': {'b'}, 'b': {'a', 'c'}, 'c': {'b'}, 'd': set()}
    cites = {'R1': {'w1', 'w2'}, 'R2': {'w2', 'w3'}}
    ob, cr = pair_classes(named, nbr, cites)
    check(ob == {('a', 'w1'), ('a', 'w2'), ('b', 'w2'), ('b', 'w3'), ('d', 'w2'), ('d', 'w3')}, 'obvious pairs: six, as worked by hand')
    check(cr == {('a', 'w3'): {'R2'}, ('b', 'w1'): {'R1'}, ('c', 'w2'): {'R2'}, ('c', 'w3'): {'R2'}}, 'cross-project pairs: four, as worked by hand')
    m = measures(named, cr, lambda p: 0.5 if p == ('a', 'w3') else 0.0, 0.1)
    check(m['pairs'] == 4 and m['pairings'] == 3, 'four pairs over three pairings: (R1,R2), (R2,R1), (none,R2)')
    check(m['concentration_row'] == 'R2' and abs(m['concentration'] - 0.75) < 1e-12, 'concentration: R2 in three of four')
    check(m['at_or_above_cut'] == 1 and m['below_cut'] == 3, 'one pair at or above the similarity cut, three below')
    # a self link and a note naming the row it links through add nothing new
    ob2, cr2 = pair_classes({'a': {'R1'}, 'b': {'R1'}}, {'a': {'a', 'b'}, 'b': {'a'}}, {'R1': {'w1'}})
    check(cr2 == {} and ob2 == {('a', 'w1'), ('b', 'w1')}, 'a work the note already reaches through its own row is not cross-project')

    # decision rules
    R = dict(cross_min=20, pairings_min=3, concentration_max=0.9, similar_cut=0.1, similar_max=0.9)
    mk = lambda n, pr, conc, sim: dict(pairs=n, pairings=pr, concentration=conc, at_or_above_cut=sim, below_cut=n - sim)
    check(decide(mk(10, 5, 0.5, 2), R) == 'RETHINK THE INPUTS', 'too few pairs: rethink')
    check(decide(mk(30, 3, 0.5, 12), R) == 'GO ON', 'enough pairs, three pairings, most below the cut: go on')
    check(decide(mk(30, 2, 0.5, 12), R) == 'NEITHER', 'two pairings only: neither')
    check(decide(mk(30, 5, 0.95, 3), R) == 'RETHINK THE INPUTS', 'one row carries 95%: rethink')
    check(decide(mk(30, 5, 0.5, 15), R) == 'NEITHER', 'exactly half below the cut is not more than half: neither')
    check(decide(mk(30, 5, 0.5, 27), R) == 'RETHINK THE INPUTS', '90% already similar: rethink')

    # rules parser
    txt = '# x\n## Decision rules\n\ncross_min: 20\npairings_min: 3\nconcentration_max: 0.90\nsimilar_cut: 0.1\nsimilar_max: 0.90\n'
    check(rules_from_text(txt) == R, 'rules read from the pre-run text')
    # distances through an identity glue: p - q -(mentions)- x, x glued to w1; R1 cites w1 and w2
    V1 = ['note:p', 'note:q', 'arxiv:x']
    E1 = [(0, 'note:p', 'note:q', 'links_to'), (1, 'note:q', 'arxiv:x', 'mentions')]
    V2 = ['paper:R1', 'work:w1', 'work:w2']
    E2 = [(0, 'paper:R1', 'work:w1', 'cites'), (1, 'paper:R1', 'work:w2', 'cites')]
    P = cb.pushout(V1, E1, V2, E2, [('arxiv:x', 'work:w1')])
    d = exact_cross_pairs(P, ['note:p', 'note:q'], ['work:w1', 'work:w2'], 3)
    check(d == {('note:q', 'work:w1'): 1, ('note:p', 'work:w1'): 2, ('note:q', 'work:w2'): 3}, 'distances through the glue: 1, 2, 3; the pair 4 apart is left out')

    bad = [w for good, w in ok if not good]
    for good, w in ok:
        print(('PASS ' if good else 'FAIL ') + w)
    if bad:
        sys.exit('known-answer tests failed: %d' % len(bad))
    return [w for _, w in ok]


# ------------------------------------------------------------------ helpers
def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def find_key(d, key):
    if isinstance(d, dict):
        if key in d:
            return d[key]
        for v in d.values():
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(d, list):
        for v in d:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2


def sim_summary(pairs, sim):
    xs = [sim(p) for p in pairs]
    return dict(pairs=len(xs), zero=sum(1 for x in xs if x == 0), median=(round(median(xs), 6) if xs else None),
                at_or_above_0_1=sum(1 for x in xs if x >= 0.1), at_or_above_0_3=sum(1 for x in xs if x >= 0.3))


# ------------------------------------------------------------------ the run
