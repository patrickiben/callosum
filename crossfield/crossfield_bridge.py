"""Read Markdown graphs and form pushouts of directed labeled multigraphs."""
import collections, hashlib, json, os, posixpath, re, sys, unicodedata, urllib.parse, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
VAULT = None
# ------------------------------------------------------------------ text helpers
def sd(counter):
    """A counter as a dict sorted by key, so outputs do not depend on set order."""
    return dict(sorted(counter.items()))

def nfc(s):
    return unicodedata.normalize('NFC', s)

def strip_accents(s):
    s = unicodedata.normalize('NFKD', s)
    return unicodedata.normalize('NFC', ''.join(c for c in s if not unicodedata.combining(c)))

def match_brace(s, k):
    """Index of the brace closing the one at s[k], or None."""
    depth, j, n = 0, k, len(s)
    while j < n:
        c = s[j]
        if c == '\\':
            j += 2
            continue
        if c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return None

def drop_cmds(s, names):
    pat = re.compile(r'\\(?:' + '|'.join(names) + r')\*?\s*(?:\[[^\]]*\])?\s*\{')
    out, i = [], 0
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            return ''.join(out)
        out.append(s[i:m.start()])
        j = match_brace(s, m.end() - 1)
        i = (j + 1) if j is not None else m.end()

_ACC1 = re.compile(r'\\[\'"`^~=.]\s*\{?\s*([A-Za-z])\s*\}?')
_ACC2 = re.compile(r'\\[cvuHkrbdt]\s*\{\s*([A-Za-z])\s*\}')
_SPEC = re.compile(r'\\(ss|ae|AE|oe|OE|aa|AA|o|O|l|L|i|j)(?![A-Za-z])')

def strip_latex(s):
    s = drop_cmds(s, ['thanks', 'footnote', 'label', 'url', 'vspace', 'hspace'])
    s = re.sub(r'\\href\s*\{[^{}]*\}', ' ', s)
    s = _ACC1.sub(r'\1', s)
    s = _ACC2.sub(r'\1', s)
    s = _SPEC.sub(lambda m: {'aa': 'a', 'AA': 'A'}.get(m.group(1), m.group(1)), s)
    s = s.replace('\\\\', ' ').replace('~', ' ')
    s = re.sub(r'\\([&%$#_{}])', r'\1', s)
    s = re.sub(r'\\[A-Za-z]+\*?', ' ', s)
    s = re.sub(r'\\.', ' ', s)
    return re.sub(r'[{}$^_]', '', s)

def norm_title(s, latex=False):
    """Lowercase, punctuation removed, spaces collapsed (accents dropped, LaTeX markup removed)."""
    if not s:
        return ''
    s = nfc(s)
    if latex:
        s = strip_latex(s)
    s = strip_accents(unicodedata.normalize('NFKC', s)).casefold()
    s = ''.join(c if c.isalnum() else ' ' for c in s)
    return ' '.join(s.split())

# ------------------------------------------------------------------ identifiers
DOI_RE = re.compile(r'10\.\d{4,9}/[^\s"<>{}\\|\[\]&?#]+', re.I)

def clean_doi(d):
    d = urllib.parse.unquote(d).strip().rstrip('.,;:\'"*')
    for close, opn in ((')', '('), (']', '[')):
        while d.endswith(close) and d.count(close) > d.count(opn):
            d = d[:-1].rstrip('.,;:\'"*')
    return d.lower()

def find_dois(text):
    t = re.sub(r'\\([_%#&$])', r'\1', text)
    return {d for d in (clean_doi(m.group(0)) for m in DOI_RE.finditer(t)) if len(d) > 8}

ARX_NEW = re.compile(r'(?:arxiv\s*[:.]?\s*(?:abs/|pdf/)?|arxiv\.org/(?:abs|pdf|html)/)(\d{4}\.\d{4,5})(?:v\d+)?', re.I)
ARX_OLD = re.compile(r'(?:arxiv\s*[:.]?\s*|arxiv\.org/(?:abs|pdf)/)([a-z][a-z\-]*(?:\.[a-z]{2})?/\d{7})(?:v\d+)?', re.I)

def find_arxiv(text):
    out = {m.group(1) for m in ARX_NEW.finditer(text)}
    out |= {re.sub(r'^([a-z\-]+)\.[a-z]{2}/', r'\1/', m.group(1).lower()) for m in ARX_OLD.finditer(text)}
    return out

def arxiv_from_dois(dois):
    out = set()
    for d in dois:
        m = re.match(r'10\.48550/arxiv\.(.+)$', d)
        if m:
            out |= find_arxiv('arXiv:' + m.group(1))
    return out

OA_RE = re.compile(r'openalex\.org/(?:[a-z]+/)?([WASICTPF]\d{3,})\b', re.I)

def find_openalex(text):
    return {m.group(1).upper() for m in OA_RE.finditer(text)}

# ------------------------------------------------------------------ Obsidian notes
WIKI_RE = re.compile(r'(!?)\[\[([^\[\]\n]+?)\]\]')

def parse_wikilink(inner):
    """[[Note]], [[Note|alias]], [[Note#heading]], [[Note#h|alias]], [[Note\\|alias]] -> 'Note'; [[#h]] -> ''."""
    target = re.split(r'\\?\|', inner, maxsplit=1)[0]
    target = target.split('#', 1)[0].strip()
    if target.lower().endswith('.md'):
        target = target[:-3]
    return target

TAG_RE = re.compile(r'(?:(?<=\s)|^)#([^\s#!@$%^&*()=+\[\]{};:\'",.<>?\\|`~]+)', re.M)

def inline_tags(body):
    out = set()
    for m in TAG_RE.finditer(body):
        t = m.group(1).strip('/')
        if t and not re.fullmatch(r'[\d/]+', t):
            out.add(t.casefold())
    return out

def split_frontmatter(text):
    if text.startswith('---'):
        m = re.match(r'---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)', text, re.S)
        if m:
            return m.group(1), text[m.end():]
    return '', text

def fm_tags(fm):
    tags, lines, i = set(), fm.splitlines(), 0
    while i < len(lines):
        m = re.match(r'^(?:tags?|Tags?)\s*:\s*(.*)$', lines[i])
        if m:
            rest, vals = m.group(1).strip(), []
            if rest:
                vals = [v for v in re.split(r'[,\s]+', rest.strip('[]')) if v]
            else:
                j = i + 1
                while j < len(lines) and re.match(r'^\s*-\s*', lines[j]):
                    vals.append(re.sub(r'^\s*-\s*', '', lines[j]))
                    j += 1
                i = j - 1
            for v in vals:
                v = v.strip().strip('\'"').lstrip('#').strip()
                if v:
                    tags.add(v.casefold())
        i += 1
    return tags

FENCE_RE = re.compile(r'^(```|~~~).*?^\1[^\n]*$', re.M | re.S)

def strip_code(s):
    return re.sub(r'`[^`\n]*`', ' ', FENCE_RE.sub(' ', s))

# ------------------------------------------------------------------ reference lists
def parse_bib_fields(s):
    f, i, n = {}, 0, len(s)
    name_re, bare_re, sep_re = re.compile(r'\s*,?\s*([A-Za-z][\w\-:.]*)\s*=\s*'), re.compile(r'[^,]*'), re.compile(r'\s*(?:#[^,]*)?\s*,?')
    while i < n:
        m = name_re.match(s, i)
        if not m:
            break
        name, i = m.group(1).lower(), m.end()
        if i < n and s[i] == '{':
            j = match_brace(s, i)
            if j is None:
                break
            val, i = s[i + 1:j], j + 1
        elif i < n and s[i] == '"':
            j, depth = i + 1, 0
            while j < n and not (s[j] == '"' and depth == 0):
                if s[j] == '{':
                    depth += 1
                elif s[j] == '}':
                    depth -= 1
                elif s[j] == '\\':
                    j += 1
                j += 1
            val, i = s[i + 1:j], j + 1
        else:
            m2 = bare_re.match(s, i)
            val, i = m2.group(0).strip(), m2.end()
        f[name] = ' '.join(val.split())
        i = sep_re.match(s, i).end()
    return f

def parse_bib(text):
    entries, pos, pat = {}, 0, re.compile(r'@\s*([A-Za-z]+)\s*\{')
    while True:
        m = pat.search(text, pos)
        if not m:
            return entries
        end = match_brace(text, m.end() - 1)
        if end is None:
            return entries
        body, pos, typ = text[m.end():end], end + 1, m.group(1).lower()
        if typ in ('comment', 'string', 'preamble'):
            continue
        key, _, rest = body.partition(',')
        entries.setdefault(key.strip(), {'type': typ, 'fields': parse_bib_fields(rest), 'raw': body})

CITE_RE = re.compile(r'\\[A-Za-z]*cite[A-Za-z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}')

def cited_keys(text):
    keys, every = set(), False
    for m in CITE_RE.finditer(text):
        for k in m.group(1).split(','):
            k = k.strip()
            if k == '*':
                every = True
            elif k:
                keys.add(k)
    return keys, every

def inline_bibitems(text):
    items = []
    for m in re.finditer(r'\\begin\{thebibliography\}', text):
        e = text.find('\\end{thebibliography}', m.end())
        block = text[m.end(): e if e >= 0 else len(text)]
        parts = re.split(r'\\bibitem\s*(?:\[[^\]]*\])?\s*\{[^}]*\}', block)
        items += [' '.join(p.split()) for p in parts[1:] if p.strip()]
    return items

def tex_references_section(text):
    m = re.search(r'\\(?:sub)*section\*?\{References\}', text)
    if not m:
        return []
    rest = text[m.end():]
    stop = re.search(r'\\(?:sub)*section\*?\{|\\end\{document\}', rest)
    block = rest[:stop.start()] if stop else rest
    items = re.split(r'\\item\b', block)
    return [' '.join(re.sub(r'\\(?:begin|end)\{[^}]*\}', ' ', p).split()) for p in items[1:] if p.strip()]

def md_references(text):
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r'^(#{1,6})\s+(?:\d+[.)]?\s*)?(References|Bibliography|Works cited|Literature cited)\s*$', ln.strip(), re.I)
        if not m:
            continue
        level, entries, cur = len(m.group(1)), [], []
        for ln2 in lines[i + 1:]:
            h = re.match(r'^(#{1,6})\s', ln2)
            if h and len(h.group(1)) <= level:
                break
            s = ln2.strip()
            if not s:
                if cur:
                    entries.append(' '.join(cur))
                    cur = []
                continue
            lm = re.match(r'^(?:[-*+]|\d+[.)]|\[\d+\])\s+', s)
            if lm:
                if cur:
                    entries.append(' '.join(cur))
                    cur = []
                s = s[lm.end():]
            cur.append(s)
        if cur:
            entries.append(' '.join(cur))
        return [e for e in entries if len(e) > 15]
    return []

VAN_ITEM = re.compile(r"^(?:[^\W\d_][\w'\u2019\-]+(?:\s[^\W\d_][\w'\u2019\-]+)*\s[A-Z]{1,3}|et al|[^\W\d_][\w'\u2019\-]+ et al)$")

def is_vancouver_authors(seg):
    items = [x.strip() for x in seg.split(',') if x.strip()]
    return bool(items) and all(VAN_ITEM.match(x) for x in items)

def looks_like_author(p):
    return bool(re.search(r'(?:^|\s)[A-Z]\.', p)) or p.startswith(('and ', '& ')) or 'et al' in p

PARTICLES = {'van', 'von', 'de', 'der', 'den', 'di', 'da', 'du', 'le', 'la', 'del', 'dos', 'al', 'el', 'jr', 'jr.', 'et', 'al.'}

def is_name(part):
    toks = part.split()
    if not toks or len(toks) > 6:
        return False
    for t in toks:
        if t.lower() in PARTICLES or re.fullmatch(r'(?:[A-Z]\.)+(?:-[A-Z]\.)*', t):
            continue
        if t[0].isupper() and re.fullmatch(r"[^\W\d_][\w'\u2019\-]*\.?", t):
            continue
        return False
    return True

def author_only(pre):
    pre = pre.strip().rstrip(',.;: ')
    parts = [x.strip() for x in re.split(r',|;|\band\b|&', pre) if x.strip()]
    return all(is_name(x) for x in parts)

def find_italic(raw, latex):
    """(start, inner) of the first italic span, or None."""
    if latex:
        m = re.search(r'\\(?:emph|textit|textsl)\s*\{', raw)
        if m:
            j = match_brace(raw, m.end() - 1)
            if j:
                return m.start(), raw[m.end():j]
        m = re.search(r'\{\\(?:it|em|sl)\s+([^{}]+)\}', raw)
        return (m.start(), m.group(1)) if m else None
    m = re.search(r'(?<![*\w])[*_]([^*_]+?)[*_](?![*\w])', raw)
    return (m.start(), m.group(1)) if m else None

def title_from_free_text(raw, latex):
    """One title per free-text reference, by a fixed cascade. Returns (title, how)."""
    rq = _ACC2.sub(r'\1', _ACC1.sub(r'\1', raw)) if latex else raw      # so the accent \\" is not read as a quote
    for pat in (r"``(.+?)''", r'\u201c(.+?)\u201d', r'"([^"]+?)"', r'\\enquote\{([^{}]+)\}'):
        m = re.search(pat, rq, re.S)
        if m and len(m.group(1).split()) >= 2:
            return m.group(1), 'quoted'
    plain = ' '.join((strip_latex(raw) if latex else raw).split())
    m = re.search(r'\(\s*(?:\d{4}[a-z]?|n\.\s?d\.)[^)]{0,40}\)\.\s+', plain)          # APA: (2014). Title.
    if m:
        rest = plain[m.end():]
        e = re.search(r'[.?!](?=\s|$)', rest)
        cand = rest[:e.end()] if e else rest
        if len(cand.split()) >= 2:
            return cand, 'apa'
    segs = re.split(r'(?<=[.?!])\s+', plain)                                         # Vancouver: Authors. Title. Journal.
    if len(segs) >= 2 and is_vancouver_authors(segs[0].rstrip('.')):
        k = 2 if (len(segs) >= 3 and re.fullmatch(r'\(?\d{4}[a-z]?\)?\.?', segs[1])) else 1   # PeerJ: Authors. 2018. Title.
        if len(segs[k].split()) >= 2:
            return segs[k], 'vancouver'
    span = find_italic(raw, latex)
    if span:
        s0, inner = span
        pre = ' '.join((strip_latex(raw[:s0]) if latex else raw[:s0]).split())
        if author_only(pre):                                   # Authors, \emph{Title}, Journal  -> the italic is the title
            if len(inner.split()) >= 2:
                return inner, 'italic'
        else:                                                  # Authors. Title. \textit{Journal} -> the title precedes it
            segs = [x for x in re.split(r'(?<=[.?!])\s+', pre.strip()) if x]
            cand = segs[-1] if segs else ''
            if len(cand.split()) < 3 and len(segs) >= 2:
                cand = segs[-2] + ' ' + cand
            if len(cand.split()) >= 2:
                return cand, 'before italic'
    for part in re.split(r',\s+', plain):                                           # last resort: first non-author segment
        p = part.strip()
        if not p or looks_like_author(p):
            continue
        if len(p.split()) >= 2:
            return re.split(r'(?<=[.?!])\s+', p)[0], 'comma'
        break
    return '', ''

RELIABLE = {'bib title field', 'quoted', 'apa', 'vancouver'}

# ------------------------------------------------------------------ sources (file or zip member)
def s_exists(s):
    if s[0] == 'fs':
        return os.path.isfile(s[1])
    try:
        with zipfile.ZipFile(s[1]) as z:
            return s[2] in z.namelist()
    except (OSError, zipfile.BadZipFile):
        return False

def s_read(s):
    if s[0] == 'fs':
        with open(s[1], encoding='utf-8', errors='replace') as f:
            return f.read()
    with zipfile.ZipFile(s[1]) as z:
        return z.read(s[2]).decode('utf-8', errors='replace')

def s_near(s, name):
    if s[0] == 'fs':
        return ('fs', os.path.normpath(os.path.join(os.path.dirname(s[1]), name)))
    return ('zip', s[1], posixpath.normpath(posixpath.join(posixpath.dirname(s[2]), name)))

def s_label(s):
    p = s[1] if s[0] == 'fs' else s[1] + '!/' + s[2]
    return p.replace(HOME, '~')

def tex_gather(s, seen):
    seen.add(s)
    text = re.sub(r'(?<!\\)%.*', '', s_read(s))
    files, missing = [s], []
    for m in re.finditer(r'\\(?:input|include|subfile)\s*\{([^}]+)\}', text):
        name = m.group(1).strip()
        c = s_near(s, name if name.endswith('.tex') else name + '.tex')
        if c in seen:
            continue
        if s_exists(c):
            t2, f2, m2 = tex_gather(c, seen)
            text, files, missing = text + '\n' + t2, files + f2, missing + m2
        else:
            missing.append(name)
    return text, files, missing

def tex_title(text):
    for pat, ok in ((r'\\title\s*(?:\[[^\]]*\])?\s*\{', 1), (r'\\textbf\\newline\s*\{', 1), (r'\\section\*?\s*\{', 5)):
        m = re.search(pat, text)                 # \title; the PLOS template; pandoc's title-as-first-section (5+ words)
        if m:
            j = match_brace(text, m.end() - 1)
            t = ' '.join(strip_latex(text[m.end():j]).split()) if j else ''
            if len(t.split()) >= ok:
                return t
    return ''

def md_title(text):
    fm, body = split_frontmatter(text)
    m = re.search(r'^title\s*:\s*["\']?(.+?)["\']?\s*$', fm, re.M)
    if m:
        return m.group(1).strip()
    m = re.search(r'^#\s+(.+?)\s*#*\s*$', body, re.M)
    return m.group(1).strip() if m else ''

def refs_from_source(s):
    """Reference records of one source: list of (kind, key, raw, latex, bibfields-or-None)."""
    name = s[1] if s[0] == 'fs' else s[2]
    if name.lower().endswith('.md'):
        text = s_read(s)
        ents = md_references(text)
        return dict(records=[('Markdown References section', str(i + 1), e, False, None) for i, e in enumerate(ents)],
                    files=[s], missing=[], missing_keys=0, title=md_title(text),
                    kinds=['Markdown References section'] if ents else [])
    text, files, missing = tex_gather(s, set())
    recs, kinds, missing_keys = [], [], 0
    bibnames = []
    for m in re.finditer(r'\\(?:bibliography|addbibresource)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}', text):
        bibnames += [b.strip() for b in m.group(1).split(',') if b.strip()]
    if bibnames:
        bibs = {}
        for b in bibnames:
            c = s_near(s, b if b.endswith('.bib') else b + '.bib')
            if s_exists(c):
                files.append(c)
                for k, v in parse_bib(s_read(c)).items():
                    bibs.setdefault(k, v)
            else:
                missing.append(b if b.endswith('.bib') else b + '.bib')
        keys, every = cited_keys(text)
        for k in (sorted(bibs) if every else sorted(keys)):
            if k in bibs:
                recs.append(('.bib named by the source', k, bibs[k]['raw'], True, bibs[k]['fields']))
            else:
                missing_keys += 1
        kinds.append('.bib named by the source')
    items = inline_bibitems(text)
    if items:
        recs += [('inline thebibliography', str(i + 1), e, True, None) for i, e in enumerate(items)]
        kinds.append('inline thebibliography')
    if not bibnames and not items:
        c = s_near(s, 'references.bib')
        if s_exists(c):
            files.append(c)
            bibs = parse_bib(s_read(c))
            keys, every = cited_keys(text)
            for k in (sorted(bibs) if every else sorted(keys)):
                if k in bibs:
                    recs.append(('references.bib beside the source', k, bibs[k]['raw'], True, bibs[k]['fields']))
                else:
                    missing_keys += 1
            kinds.append('references.bib beside the source')
        else:
            items = tex_references_section(text)
            if items:
                recs += [('References section in the source', str(i + 1), e, True, None) for i, e in enumerate(items)]
                kinds.append('References section in the source')
    return dict(records=recs, files=files, missing=missing, missing_keys=missing_keys, title=tex_title(text), kinds=kinds)

def make_record(row, src, kind, key, raw, latex, fields):
    if fields is not None:
        title, how = fields.get('title', ''), ('bib title field' if fields.get('title') else '')
        dois = find_dois(fields.get('doi', '')) | find_dois(raw)
        arx = find_arxiv(raw)
        ep = fields.get('eprint', '')
        if ep and ('arxiv' in (fields.get('archiveprefix', '') + fields.get('eprinttype', '')).lower()
                   or re.fullmatch(r'\d{4}\.\d{4,5}(v\d+)?', ep)):
            arx |= find_arxiv('arXiv:' + ep)
    else:
        title, how = title_from_free_text(raw, latex)
        dois, arx = find_dois(raw), find_arxiv(raw)
    arx |= arxiv_from_dois(dois)
    tnorm = norm_title(title, latex)
    strong = {('doi', d) for d in dois} | {('arxiv', a) for a in arx}
    if tnorm and how in RELIABLE:
        strong.add(('title', tnorm))
    return dict(row=row, src=src, kind=kind, key=key, raw=raw, latex=latex, title=' '.join(title.split()), how=how,
                tnorm=tnorm, dois=sorted(dois), arxivs=sorted(arx), strong=sorted(strong))

# ------------------------------------------------------------------ union-find, pushout
class UF:
    def __init__(self):
        self.p = {}

    def add(self, x):
        self.p.setdefault(x, x)

    def find(self, x):
        self.add(x)
        r = x
        while self.p[r] != r:
            r = self.p[r]
        while self.p[x] != r:
            self.p[x], x = r, self.p[x]
        return r

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra
        return ra

def pushout(V1, E1, V2, E2, S_nodes, S_edges=()):
    """Pushout of G1 <- S -> G2 in directed labeled multigraphs. E = [(eid, src, dst, label)].
    S_nodes = [(v1, v2)], S_edges = [(e1, e2)]: the node and edge maps of S, given as pairs."""
    uf = UF()
    for v in V1:
        uf.add(('V', v))
    for v in V2:
        uf.add(('P', v))
    for a, b in S_nodes:
        uf.union(('V', a), ('P', b))
    members = collections.defaultdict(list)
    for x in list(uf.p):
        members[uf.find(x)].append(x)
    side = lambda m: 'shared' if len({s for s, _ in m}) == 2 else ('vault' if m[0][0] == 'V' else 'papers')
    origin = {r: side(m) for r, m in members.items()}
    ef, img = UF(), {}
    for sd, EE in (('V', E1), ('P', E2)):
        for eid, s, t, lab in EE:
            ef.add((sd, eid))
            img[(sd, eid)] = (uf.find((sd, s)), uf.find((sd, t)), lab)
    for a, b in S_edges:
        ef.union(('V', a), ('P', b))
    emembers = collections.defaultdict(list)
    for x in list(ef.p):
        emembers[ef.find(x)].append(x)
    edges = []
    for r in sorted(emembers):
        m = emembers[r]
        ims = {img[x] for x in m}
        if len(ims) != 1:
            raise ValueError('S glues edges whose endpoints or labels differ: the square does not commute')
        s, t, lab = ims.pop()
        edges.append((s, t, lab, side(m), sorted(m)))
    for a, b in S_nodes:
        assert uf.find(('V', a)) == uf.find(('P', b))
    return dict(members=members, origin=origin, edges=edges, find=uf.find)

def components(P):
    adj = collections.defaultdict(set)
    for s, t, *_ in P['edges']:
        adj[s].add(t)
        adj[t].add(s)
    seen, comps = set(), []
    for r in sorted(P['members']):
        if r in seen:
            continue
        seen.add(r)
        stack, comp = [r], []
        while stack:
            x = stack.pop()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    stack.append(y)
        comps.append(comp)
    return comps

def summarize(P, comps):
    o = collections.Counter(P['origin'].values())
    both = [c for c in comps if any(P['origin'][r] == 'shared' for r in c)
            or ({P['origin'][r] for r in c} >= {'vault', 'papers'})]
    return dict(nodes=len(P['members']), edges=len(P['edges']), glued_classes=o['shared'], vault_only=o['vault'],
                papers_only=o['papers'], shared_edges=sum(1 for e in P['edges'] if e[3] == 'shared'),
                loops=sum(1 for e in P['edges'] if e[0] == e[1]), components=len(comps), components_with_both_sides=len(both))

def reaching(P, E2, paper_ids):
    out = {}
    for pid in paper_ids:
        direct = P['origin'][P['find'](('P', pid))] == 'shared'
        via = sorted({t for (_, s, t, lab) in E2 if s == pid and lab == 'cites' and P['origin'][P['find'](('P', t))] == 'shared'})
        out[pid] = (direct, via)
    return out

# ------------------------------------------------------------------ known-answer tests
def selftest():
    fails = []

    def eq(name, got, want):
        if got != want:
            fails.append(f'{name}: got {got!r}, want {want!r}')

    eq('wikilink plain', parse_wikilink('Note'), 'Note')
    eq('wikilink alias', parse_wikilink('Note|alias'), 'Note')
    eq('wikilink heading', parse_wikilink('Note#Heading'), 'Note')
    eq('wikilink heading+alias', parse_wikilink('Note#Heading|alias'), 'Note')
    eq('wikilink table pipe', parse_wikilink('Note\\|alias'), 'Note')
    eq('wikilink same note', parse_wikilink('#Heading'), '')
    eq('wikilink .md path', parse_wikilink('folder/Note.md'), 'folder/Note')
    eq('wikilink embed found', [m.group(2) for m in WIKI_RE.finditer('see ![[Pic]] and [[A|b]]')], ['Pic', 'A|b'])
    eq('doi url', find_dois('https://doi.org/10.1000/ABC.'), {'10.1000/abc'})
    eq('doi parens', find_dois('(doi:10.1016/S0140-6736(20)30183-5).'), {'10.1016/s0140-6736(20)30183-5'})
    eq('doi latex', find_dois('10.1000/a\\_b'), {'10.1000/a_b'})
    eq('doi query', find_dois('id=10.1371/journal.pone.0123456&type=x'), {'10.1371/journal.pone.0123456'})
    eq('arxiv new', find_arxiv('arXiv:2307.07697v2'), {'2307.07697'})
    eq('arxiv url', find_arxiv('https://arxiv.org/abs/2509.21710'), {'2509.21710'})
    eq('arxiv old', find_arxiv('arXiv:hep-th/9901001v1'), {'hep-th/9901001'})
    eq('arxiv old subclass', find_arxiv('arXiv:math.DG/0702389'), {'math/0702389'})
    eq('arxiv datacite doi', arxiv_from_dois(find_dois('10.48550/arXiv.2307.07697')), {'2307.07697'})
    eq('openalex', find_openalex('https://openalex.org/W2741809807'), {'W2741809807'})
    eq('title punct', norm_title('Graph Burning: A New Model!'), 'graph burning a new model')
    eq('title latex math', norm_title('G$_2$ manifolds', latex=True), 'g2 manifolds')
    eq('title latex accent', norm_title('Schr{\\"o}dinger', latex=True), 'schrodinger')
    eq('title utf accent', norm_title('Schr\u00f6dinger'), 'schrodinger')
    eq('tags inline', inline_tags('x #tag1 and #nested/tag, not#this\n# heading #123 (#paren)'), {'tag1', 'nested/tag'})
    eq('tags fm list', fm_tags('tags: [a, b]'), {'a', 'b'})
    eq('tags fm block', fm_tags('title: x\ntags:\n  - x\n  - "#y"'), {'x', 'y'})
    eq('code stripped', inline_tags(strip_code('```\n#notatag\n```\n`#no` #yes')), {'yes'})
    eq('frontmatter split', split_frontmatter('---\ntags: [a]\n---\nbody')[1], 'body')
    bib = parse_bib('@article{k1, title = {Graph {B}urning}, doi = "10.1080/15427951.2015.1103339", year = 2014}\n'
                    '@comment{x}\n@misc{k2, eprint={2307.07697}, archivePrefix={arXiv}}')
    eq('bib keys', sorted(bib), ['k1', 'k2'])
    eq('bib title', bib['k1']['fields'].get('title'), 'Graph {B}urning')
    eq('bib year bare', bib['k1']['fields'].get('year'), '2014')
    r1 = make_record('t', 's', 'bib', 'k1', bib['k1']['raw'], True, bib['k1']['fields'])
    eq('record bib', (r1['tnorm'], r1['dois']), ('graph burning', ['10.1080/15427951.2015.1103339']))
    r2 = make_record('t', 's', 'bib', 'k2', bib['k2']['raw'], True, bib['k2']['fields'])
    eq('record eprint', r2['arxivs'], ['2307.07697'])
    eq('cite keys', cited_keys('\\citep[p.~3]{a, b}\\citet{c}\\nocite{d} \\textcite{e}'), ({'a', 'b', 'c', 'd', 'e'}, False))
    eq('nocite all', cited_keys('\\nocite{*}')[1], True)
    eq('bibitems', inline_bibitems('\\begin{thebibliography}{9}\\bibitem{a} A one.\n\\bibitem[X]{b} B two.\\end{thebibliography}'),
       ['A one.', 'B two.'])
    eq('md refs', md_references('# T\n\n## 13. References\n\n- Alpha, A. (2020). One title here. J.\n- Beta, B. (2021). Two title here. K.\n\n## Next\n- no'),
       ['Alpha, A. (2020). One title here. J.', 'Beta, B. (2021). Two title here. K.'])
    tt = lambda raw, latex: (norm_title(title_from_free_text(raw, latex)[0], latex), title_from_free_text(raw, latex)[1])
    eq('apa title', tt('Bonato, A., Janssen, J., & Roshanbin, E. (2014). Burning a graph as a model of social contagion. In WAW (pp. 13-22).', False),
       ('burning a graph as a model of social contagion', 'apa'))
    eq('vancouver title', tt('Avsec Z, Latysheva N, Cheng J, et al.~Advancing regulatory variant effect prediction with AlphaGenome. Nature. 2026;1:1.', True),
       ('advancing regulatory variant effect prediction with alphagenome', 'vancouver'))
    eq('italic title', tt('D.~D. Joyce, \\emph{Compact Riemannian 7-manifolds with holonomy $G_2$. I}, J. Differential Geom. \\textbf{43} (1996) 291--328.', True),
       ('compact riemannian 7 manifolds with holonomy g2 i', 'italic'))
    eq('quoted title', tt("S. Donaldson, ``Two-forms on four-manifolds and elliptic equations,'' in Inspired by S. S. Chern", True),
       ('two forms on four manifolds and elliptic equations', 'quoted'))
    eq('comma title', tt('R. L. Bryant, Some remarks on G2-structures, Proc. Gokova (2006) 75-109.', True),
       ('some remarks on g2 structures', 'comma'))

    eq('before-italic title', tt('Hudgens, M.~G.\\ \\& Halloran, M.~E. Toward causal inference with interference. \\textit{J. Am. Stat. Assoc.} \\textbf{103}, 832--842 (2008).', True),
       ('toward causal inference with interference', 'before italic'))
    eq('before one-word italic', tt('Granger, C.~W.~J. Investigating causal relations by econometric models and cross-spectral methods. \\textit{Econometrica} \\textbf{37}, 424--438 (1969).', True),
       ('investigating causal relations by econometric models and cross spectral methods', 'before italic'))
    eq('italic book title', tt('D.D. Joyce, \\emph{Compact Manifolds with Special Holonomy}. Oxford University Press, Oxford (2000)', True),
       ('compact manifolds with special holonomy', 'italic'))
    eq('peerj title', tt('Argelaguet R, Velten B, Arnol D, Stegle O. 2018. Multi-Omics Factor Analysis: a framework for unsupervised integration of multi-omics data sets. Molecular Systems Biology 14(6):e8124.', False),
       ('multi omics factor analysis a framework for unsupervised integration of multi omics data sets', 'vancouver'))
    eq('comma title cut', tt("R. Pin\\v{c}\\'ak, A. Pigazzini, Geometric origin of a stable black hole remnant from torsion in $G_2$-manifold geometry. Gen. Relativ. Gravit. \\textbf{58}, 29 (2026).", True),
       ('geometric origin of a stable black hole remnant from torsion in g2 manifold geometry', 'comma'))
    eq('accent not a quote', tt('P. Topiwala, \\emph{K\\"ahler metrics on the K3 surface}, J. Geom. (2020).', True), ('kahler metrics on the k3 surface', 'italic'))
    eq('plos title', tex_title('{\\Large\n\\textbf\\newline{A false floor: what X}\n}'), 'A false floor: what X')
    eq('vspace title', tex_title('\\title{\\vspace{-2.5em}G2 nets}'), 'G2 nets')
    # pushout, by hand before the run:
    V1, E1 = ['a', 'b', 'c', 'd', 't'], [('e1', 'a', 'b', 'links_to'), ('e2', 'b', 'c', 'links_to'),
                                         ('e3', 'c', 'd', 'links_to'), ('e4', 'a', 't', 'tagged')]
    V2, E2 = ['p', 'q', 'x', 'y', 'z'], [('f1', 'p', 'x', 'cites'), ('f2', 'p', 'y', 'cites'), ('f3', 'q', 'z', 'cites')]
    cases = {
        # A: many-to-one (b and c both match x), plus d~y.  Classes {b,c,x} {d,y} {a} {t} {p} {q} {z}.
        'A many-to-one': ([('b', 'x'), ('c', 'x'), ('d', 'y')],
                          dict(nodes=7, edges=7, glued_classes=2, vault_only=2, papers_only=3, shared_edges=0, loops=1,
                               components=2, components_with_both_sides=1), {'p': True, 'q': False}),
        # B: one-to-one.  10 - 2 = 8 nodes.
        'B one-to-one': ([('b', 'x'), ('d', 'y')],
                         dict(nodes=8, edges=7, glued_classes=2, vault_only=3, papers_only=3, shared_edges=0, loops=0,
                              components=2, components_with_both_sides=1), {'p': True, 'q': False}),
        # C: one vault node to two papers nodes (b~x, b~z) joins q's part to the rest.
        'C one-to-many': ([('b', 'x'), ('b', 'z')],
                          dict(nodes=8, edges=7, glued_classes=1, vault_only=4, papers_only=3, shared_edges=0, loops=0,
                               components=1, components_with_both_sides=1), {'p': True, 'q': True}),
    }
    for name, (S, want, want_reach) in cases.items():
        P = pushout(V1, E1, V2, E2, S)
        eq('pushout ' + name, summarize(P, components(P)), want)
        eq('reach ' + name, {k: (v[0] or bool(v[1])) for k, v in reaching(P, E2, ['p', 'q']).items()}, want_reach)
    # D: an edge in S.  u->v (r) and s->t (r) glued along u~s, v~t: 3 nodes, 1 + 2 - 1 = 2 edges, one shared.
    P = pushout(['u', 'v'], [('g1', 'u', 'v', 'r')], ['s', 't', 'k'], [('h1', 's', 't', 'r'), ('h2', 's', 'k', 'q')],
                [('u', 's'), ('v', 't')], [('g1', 'h1')])
    eq('pushout D edge in S', summarize(P, components(P)),
       dict(nodes=3, edges=2, glued_classes=2, vault_only=0, papers_only=1, shared_edges=1, loops=0,
            components=1, components_with_both_sides=1))
    # E: an edge map whose endpoints are not glued must be refused (the square would not commute).
    try:
        pushout(['u', 'v'], [('g1', 'u', 'v', 'r')], ['s', 't'], [('h1', 's', 't', 'r')], [('u', 's')], [('g1', 'h1')])
        fails.append('pushout E: a non-commuting edge map was accepted')
    except ValueError:
        pass
    # F: a tiny vault, by hand. A links [[B: c]] (title field), [[B c|alias]] (file name), [[A#h]] (itself), [[Missing]].
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix='kat_vault_', dir=HERE)
    try:
        with open(os.path.join(tmp, 'A.md'), 'w', encoding='utf-8') as f:
            f.write('---\ntitle: A\n---\n# A\nSee [[B: c]], [[B c|alias]], [[A#h]] and [[Missing]]. doi:10.1080/15427951.2015.1103339\n')
        with open(os.path.join(tmp, 'B c.md'), 'w', encoding='utf-8') as f:
            f.write('---\ntitle: B: c\ntags: [t1]\n---\nText #t2 and `#not`.\n')
        vn, ve, vs = build_vault(tmp)
        eq('vault F nodes', sorted(vn), ['doi:10.1080/15427951.2015.1103339', 'note:A.md', 'note:B c.md', 'tag:t1', 'tag:t2', 'unresolved:missing'])
        eq('vault F edges', ve, [('note:A.md', 'doi:10.1080/15427951.2015.1103339', 'mentions'), ('note:A.md', 'note:A.md', 'links_to'),
                                 ('note:A.md', 'note:B c.md', 'links_to'), ('note:A.md', 'unresolved:missing', 'links_to'),
                                 ('note:B c.md', 'tag:t1', 'tagged'), ('note:B c.md', 'tag:t2', 'tagged')])
        eq('vault F link stats', (vs['link occurrences resolved by file name'], vs['link occurrences resolved by title field'],
                                  vs['link occurrences unresolved']), (2, 1, 1))
    finally:
        shutil.rmtree(tmp)
    return fails

# ------------------------------------------------------------------ the two graphs
def build_vault(root=None):
    root = root or VAULT
    files = []
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if not d.startswith('.') and d != '__pycache__')
        files += [os.path.join(dp, f) for f in sorted(fns) if f.lower().endswith('.md')]
    rels = [nfc(os.path.relpath(f, root)) for f in files]
    texts = {}
    for f, r in zip(files, rels):
        with open(f, encoding='utf-8', errors='replace') as fh:
            texts[r] = fh.read()
    by_name, by_path, by_title, fm_title = collections.defaultdict(list), {}, collections.defaultdict(list), {}
    for r in rels:
        stem = r[:-3]
        by_path[stem.casefold()] = r
        by_name[posixpath.basename(stem).casefold()].append(r)
        m = re.search(r'^title\s*:\s*(.+?)\s*$', split_frontmatter(texts[r])[0], re.M)
        if m:
            fm_title[r] = nfc(m.group(1).strip().strip('\'"'))
            by_title[fm_title[r].casefold()].append(r)

    def pick(c, src_rel):
        if len(c) == 1:
            return c[0]
        same = [p for p in c if posixpath.dirname(p) == posixpath.dirname(src_rel)]
        return same[0] if same else min(c, key=lambda p: (p.count('/'), p))

    def resolve(tgt, src_rel):
        """Obsidian's rule first (file name or path); then the vault builder's rule (the note's title field)."""
        key = nfc(tgt).replace('\\', '/').strip('/').casefold()
        c = sorted(p for k, p in by_path.items() if k == key or k.endswith('/' + key)) if '/' in key else sorted(by_name.get(key, []))
        if c:
            return pick(c, src_rel), 'file name', len(c)
        c = sorted(by_title.get(nfc(tgt).strip().casefold(), []))
        if c:
            return pick(c, src_rel), 'title field', len(c)
        return None, '', 0

    nodes, edges, st = {}, set(), collections.Counter()

    def node(nid, kind, label, **kw):
        if nid not in nodes:
            nodes[nid] = dict(kind=kind, label=label, **kw)
        return nid

    for r in rels:
        node('note:' + r, 'note', posixpath.basename(r)[:-3], folder=(r.split('/')[0] if '/' in r else '(top level)'),
             title_field=fm_title.get(r, ''))
    for f, r in zip(files, rels):
        src = 'note:' + r
        text = texts[r]
        fm, body = split_frontmatter(text)
        body_nc = strip_code(body)
        for m in WIKI_RE.finditer(fm + '\n' + body_nc):
            st['link occurrences'] += 1
            tgt = parse_wikilink(m.group(2))
            if not tgt:
                st['link occurrences to a heading in the same note (skipped)'] += 1
                continue
            hit, how, n = resolve(tgt, r)
            if hit:
                st['link occurrences resolved by ' + how] += 1
                if n > 1:
                    st['link occurrences resolved among several same-named notes'] += 1
                edges.add((src, 'note:' + hit, 'links_to'))
            else:
                st['link occurrences unresolved'] += 1
                edges.add((src, node('unresolved:' + nfc(tgt).casefold(), 'unresolved', tgt), 'links_to'))
        for t in sorted(fm_tags(fm) | inline_tags(body_nc)):
            edges.add((src, node('tag:' + t, 'tag', t), 'tagged'))
        dois = find_dois(text)
        for d in sorted(dois):
            edges.add((src, node('doi:' + d, 'identifier', d, idkind='doi'), 'mentions'))
        for a in sorted(find_arxiv(text) | arxiv_from_dois(dois)):
            edges.add((src, node('arxiv:' + a, 'identifier', a, idkind='arxiv'), 'mentions'))
        for w in sorted(find_openalex(text)):
            edges.add((src, node('openalex:' + w, 'identifier', w, idkind='openalex'), 'mentions'))
    return nodes, sorted(edges), st
