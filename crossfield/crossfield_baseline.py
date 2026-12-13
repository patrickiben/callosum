"""Tokenization, TF-IDF, cosine similarities and term contributions."""
import sys
sys.dont_write_bytecode = True        # importing the first step's script must leave no file beside it
import bisect, collections, hashlib, json, math, os, re, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import crossfield_bridge as cb        # the first step's script, used unchanged

OUT = os.path.join(HERE, 'out')
PRERUN = os.path.join(OUT, 'baseline_prerun_2026-11-14.md')
THRESHOLD = 0.30
CUTS = (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
QUANTILES = ((0.5, 'median'), (0.9, 'p90'), (0.99, 'p99'), (0.999, 'p99.9'))
TOP_TERMS = 5
STOP = frozenset('''
a about after all also an and any are as at be been being between both but by
can could did do does each for from had has have he her his how i if in into is
it its may more most no not of on or other our she should so some such than that
the their them then there these they this those through to up us very via was we
were what when where which while who why will with would you your
'''.split())
URL_RE = re.compile(r'https?://\S+|www\.\S+')
TOKEN_RE = re.compile(r'[^\W_]+')     # maximal runs of letters and digits


# ------------------------------------------------------------------ the measure
def tokens(text):
    s = unicodedata.normalize('NFKC', text or '')
    s = URL_RE.sub(' ', s)
    s = cb.strip_accents(s).casefold()
    return [t for t in TOKEN_RE.findall(s)
            if len(t) >= 2 and any(c.isalpha() for c in t) and t not in STOP]


def tfidf(docs):
    """Token lists -> (idf, one L2-normalized {term: weight} per document); df over these documents."""
    n = len(docs)
    tfs = [collections.Counter(d) for d in docs]
    df = collections.Counter()
    for tf in tfs:
        df.update(tf.keys())
    idf = {t: math.log((1 + n) / (1 + k)) + 1 for t, k in df.items()}
    vecs = []
    for tf in tfs:
        w = {t: c * idf[t] for t, c in tf.items()}
        norm = math.sqrt(sum(x * x for x in w.values()))
        vecs.append({t: x / norm for t, x in w.items()} if norm > 0 else {})
    return idf, vecs


def cosine(u, v):
    """Cosine of two L2-normalized sparse vectors; 0 when either is empty."""
    if not u or not v:
        return 0.0
    if len(u) > len(v):
        u, v = v, u
    return sum(x * v[t] for t, x in u.items() if t in v)


def contributions(u, v):
    """Each shared term's part of the cosine, largest first; they add up to the cosine."""
    return sorted(((t, x * v[t]) for t, x in u.items() if t in v), key=lambda p: (-p[1], p[0]))


# ------------------------------------------------------------------ known-answer tests
def prerun_rules():
    with open(PRERUN, encoding='utf-8') as f:
        text = f.read()
    m = re.search(r'^```stopwords\n(.*?)^```', text, re.M | re.S)
    t = re.search(r'^threshold:\s*([0-9.]+)\s*$', text, re.M)
    return (frozenset(m.group(1).split()) if m else None), (float(t.group(1)) if t else None)


def selftest():
    fails = []

    def check(name, ok, detail=''):
        print(('pass  ' if ok else 'FAIL  ') + name + ('  [' + detail + ']' if detail else ''))
        if not ok:
            fails.append(name)

    got = tokens('The Poincaré G₂-manifolds, 2024: see https://example.org/a [[Graph burning|burn]].')
    check('1 tokenizer', got == ['poincare', 'g2', 'manifolds', 'see', 'graph', 'burning', 'burn'], ' '.join(got))

    _, v = tfidf([tokens('graph burning number'), tokens('graph burning number'), tokens('cluster trial')])
    s = cosine(v[0], v[1])
    check('2 identical texts score 1', abs(s - 1) < 1e-12, repr(s))
    s = cosine(v[0], v[2])
    check('3 texts with no shared term score 0', s == 0.0, repr(s))

    _, v = tfidf([tokens('Graph, graph burning!'), tokens('The graph pushout.'), tokens('Cluster trial.')])
    s = cosine(v[0], v[1])
    check('4 pair worked by hand: 0.505824', abs(s - 0.505824) < 1e-5, '%.7f' % s)

    _, v = tfidf([tokens(''), tokens('graph'), tokens('2024 the of')])
    check('5 an empty text scores 0', cosine(v[0], v[1]) == 0.0 and cosine(v[2], v[1]) == 0.0 and cosine(v[0], v[0]) == 0.0)

    _, v = tfidf([tokens('graph burning graph pushout colimit'), tokens('graph pushout functor'), tokens('trial')])
    tot, s = sum(c for _, c in contributions(v[0], v[1])), cosine(v[0], v[1])
    check('6 contributions add up to the cosine', abs(tot - s) < 1e-12, '%.12f vs %.12f' % (tot, s))

    stop, thr = prerun_rules()
    check('pre-run file: same stop words', stop == STOP, '%s words' % (len(stop) if stop else 'no'))
    check('pre-run file: same threshold', thr == THRESHOLD, repr(thr))
    return fails

def canon(x):
    """The shape the first step's JSON has (tuples as lists, sets as sorted lists)."""
    return json.loads(json.dumps(x, default=sorted))


def rowkey(r):
    m = re.match(r'\d+', r)
    return (int(m.group()) if m else 10 ** 6, r)


def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def dist(scores):
    asc = sorted(scores)
    n = len(asc)
    d = dict(pairs=n, zeros=sum(1 for x in asc if x == 0.0), min=round(asc[0], 6))
    for q, name in QUANTILES:
        d[name] = round(asc[max(0, math.ceil(q * n) - 1)], 6)      # nearest rank
    d['max'] = round(asc[-1], 6)
    d['mean'] = round(sum(asc) / n, 6)
    d['at_or_above'] = {'%.1f' % c: n - bisect.bisect_left(asc, c) for c in CUTS}
    return d


# ------------------------------------------------------------------ the run
