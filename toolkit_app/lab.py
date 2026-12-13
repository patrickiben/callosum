"""Read traced graph comparisons, decisions and saved pairs."""
import sys

sys.dont_write_bytecode = True

import datetime
import json
import os
import re
import tempfile
from pathlib import Path

import status

GRAPH_FILE = "out/bridge_private.json"
BRIDGES_FILE = "out/bridges_private.json"
BRAINS = status.HERE / "brains.json"


def _read(home, rel):
    p = Path(home) / rel
    if not p.is_file():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def _trace_state(home, rel):
    """'holds', the trace tool's findings, or 'no trace', for the trace whose results name this file."""
    tp = Path(home) / (rel + status.rt.SUFFIX)
    if tp.is_file():
        try:
            _, trace, directory = status.rt.load(tp)
            if any(item.get("path") == rel for item in trace.get("results", [])):
                findings, _ = status.rt.findings_of(trace, directory, tp)
                return dict(result=rel, written=trace.get("written"), holds=not findings, findings=findings)
        except (SystemExit, Exception):
            return dict(result=rel, written=None, holds=False, findings=["Review record unavailable"])
    for t in status.traces(home)["traces"]:
        tp = Path(home) / t["trace"]
        try:
            _, tr, _ = status.rt.load(tp)
        except (SystemExit, Exception):
            continue
        if any(e.get("path") == rel for e in tr.get("results", [])):
            return dict(result=t["result"], written=t["written"], holds=t["holds"], findings=t["findings"])
    return None


_FM = re.compile(r"---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", re.S)


def _plain(md):
    """Markdown as plain reading text: links show their words, marks and headings' hashes go."""
    s = re.sub(r"!?\[\[([^\]|]*\|)?([^\]]*)\]\]", r"\2", md)
    s = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"`{1,3}", "", s)
    s = re.sub(r"(\*\*|__|\*|_)(?=\S)(.+?)(?<=\S)\1", r"\2", s)
    return " ".join(s.replace(">", " ").split())


def note_facts(root, nodes):
    """What each note says about itself, read from the vault on this Mac: its title, its front-matter fields (a field with
    one value in every note of the vault says nothing and is left out), its opening passage, and its section headings.
    {node id: dict(t=title, fm={field: value}, x=opening, sec=[headings])}; {} when the vault is not on disk."""
    if not root or not Path(root).is_dir():
        return {}
    base, raw = Path(root).resolve(), {}
    for nid, n in nodes.items():
        if n.get("kind") != "note" or not str(nid).startswith("note:"):
            continue
        f = (base / str(nid)[5:]).resolve()
        if base not in f.parents or not f.is_file():
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        m, fm = _FM.match(text), {}
        body = text[m.end():] if m else text
        for line in (m.group(1).splitlines() if m else []):
            mm = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", line)
            if mm and mm.group(2).strip():
                fm[mm.group(1).lower()] = mm.group(2).strip().strip("'\"")
        lines = body.strip().splitlines()
        if lines and lines[0].startswith("# "):
            lines = lines[1:]
        sec = [_plain(l.lstrip("#")) for l in lines if re.match(r"^#{2,3} ", l)][:10]
        paras, cur = [], []
        for l in lines:
            if l.startswith("#") or not l.strip():
                if cur:
                    paras.append(" ".join(cur)); cur = []
                if l.startswith("#") and paras:
                    break
                continue
            cur.append(l.strip())
        if cur:
            paras.append(" ".join(cur))
        x = _plain(" ".join(paras))
        raw[nid] = dict(t=fm.pop("title", "") or n.get("title_field") or n.get("label", ""), fm=fm, x=x[:700] + ("…" if len(x) > 700 else ""), sec=sec)
    seen = {}
    for v in raw.values():
        for k, val in v["fm"].items():
            seen.setdefault(k, set()).add(val)
    same = {k for k, vals in seen.items() if len(vals) == 1 and len(raw) > 1}
    for v in raw.values():
        v["fm"] = {k: (val[:160] + "…" if len(val) > 160 else val) for k, val in v["fm"].items() if k not in same}
    return raw


def _notes(home):
    return sum(1 for f in home.rglob("*.md") if not any(part.startswith(".") for part in f.relative_to(home).parts))


def brains_on_disk(path=None):
    """Whole brains this Mac holds, from brains.json: each a folder of Markdown notes."""
    p = Path(path or BRAINS)
    rows = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    out = []
    for r in rows:
        home = Path(r["home"])
        out.append(dict(id=status.study_id(r["home"]), name=r["name"], home=str(home), exists=home.is_dir(),
                        notes_on_disk=_notes(home) if home.is_dir() else None))
    return out


def find_brain(bid, path=None):
    for b in brains_on_disk(path):
        if b["id"] == bid:
            return b
    raise LookupError("No brain with that id is on the shelf.")


def add_brain(home, name, path=None, today=None):
    """Put one whole vault on the shelf. Refuses a folder with no Markdown notes, and one already there."""
    p = Path(path or BRAINS)
    home = Path(home).expanduser().resolve()
    name = (name or "").strip() or home.name.replace("_", " ")
    if not home.is_dir():
        raise ValueError(f"Not a folder: {home}")
    if len(name) > 120:
        raise ValueError("The name is longer than 120 characters.")
    n = _notes(home)
    if n == 0:
        raise ValueError(f"No Markdown notes in this folder, so it is not a vault this page can read: {home}")
    rows = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
    if any(Path(r["home"]) == home for r in rows):
        raise ValueError(f"This brain is already on the shelf: {home}")
    rows.append(dict(name=name, home=str(home), added=today or datetime.date.today().isoformat()))
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".brains.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, p)
    return dict(id=status.study_id(str(home)), name=name, home=str(home), notes_on_disk=n)


PAIR = re.compile(r"vault_blend_[A-Za-z0-9-]+__[A-Za-z0-9-]+_(\d{8}T\d{6}Z)_counts\.json")


def vault_blends(home):
    """The newest recorded blend of each pair of vaults, from the study's out/ folder."""
    d, out = Path(home) / "out", {}
    for f in (sorted(d.glob("vault_blend_*_counts.json")) if d.is_dir() else []):
        m = PAIR.fullmatch(f.name)
        if not m:
            continue
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            key = (c["a"]["root"], c["b"]["root"])
        except (ValueError, KeyError, TypeError):
            continue
        prev = out.get(key)
        if prev is None or m.group(1) > prev["stamp"]:
            out[key] = dict(file=f.name, stamp=m.group(1), a_root=key[0], b_root=key[1], matches=c.get("matches"))
    return list(out.values())


SIM = re.compile(r"vault_similar_[A-Za-z0-9-]+__[A-Za-z0-9-]+_(\d{8}T\d{6}Z)_counts\.json")


def similar_runs(home):
    """The newest recorded similar-notes run of each pair of vaults."""
    d, out = Path(home) / "out", {}
    for f in (sorted(d.glob("vault_similar_*_counts.json")) if d.is_dir() else []):
        m = SIM.fullmatch(f.name)
        if not m:
            continue
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            key = (c["a"]["root"], c["b"]["root"])
        except (ValueError, KeyError, TypeError):
            continue
        prev = out.get(key)
        if prev is None or m.group(1) > prev["stamp"]:
            out[key] = dict(file=f.name, stamp=m.group(1), a_root=key[0], b_root=key[1], candidates=c.get("candidates"),
                            pairs=c.get("pairs"), threshold=c.get("threshold"))
    return list(out.values())


MARKS = ("same", "related", "no", "unmarked")      # same: identity, joins the glue; related: a link, never glue
CONFIRMED = "confirmed same by the author"


def _slug(p):
    return re.sub(r"[^A-Za-z0-9]+", "-", Path(p).name).strip("-") or "vault"


def marks_path(home, root_x, root_y):
    """The author's marks for one pair of vaults: one file, whichever vault is named first, kept across re-runs."""
    x, y = sorted([_slug(root_x), _slug(root_y)])
    return Path(home) / "out" / f"vault_marks_{x}__{y}.jsonl"


def read_marks(home, root_x, root_y):
    """The newest mark of each pair of notes, and the number of lines that could not be read."""
    p, cur, bad = marks_path(home, root_x, root_y), {}, 0
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                m = json.loads(line)
                key = frozenset((r, n) for r, n in m["pair"])
                if len(key) != 2 or m["mark"] not in MARKS:
                    raise ValueError
                cur[key] = m["mark"]
            except (ValueError, KeyError, TypeError):
                bad += 1
    return cur, bad


def _run_candidates(home, name):
    if not SIM.fullmatch(name or ""):
        raise LookupError("That is not a similar-notes run of this study.")
    ppath = Path(home) / "out" / name.replace("_counts.json", "_private.json")
    if not ppath.is_file():
        raise LookupError("That run's private file is not on disk.")
    return json.loads(ppath.read_text(encoding="utf-8"))


def _candidate(home, name, n):
    g = _run_candidates(home, name)
    try:
        c = g["candidates"][int(n)]
        if int(n) < 0:
            raise IndexError
    except (ValueError, IndexError):
        raise LookupError("That candidate is not in this run.") from None
    return g, c


def add_mark(home, name, n, mark, by=None, when=None):
    """Append the author's mark for one candidate of one run. Nothing is ever rewritten: a change of mind is a new line."""
    if mark not in MARKS:
        raise ValueError("A mark is same, related, no, or unmarked.")
    g, c = _candidate(home, name, n)
    p = marks_path(home, g["a"]["root"], g["b"]["root"])
    line = json.dumps(dict(when=when or status.rt.now(), by=by or status.RUNNER, run=name, mark=mark,
                           pair=[[g["a"]["root"], c["a"]], [g["b"]["root"], c["b"]]]), ensure_ascii=False)
    with open(p, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())
    return dict(file=p.name, mark=mark)


def add_glue_mark(home, name, n, mark, by=None, when=None):
    """Append the author's word on one glue pair of one join: same (keep it), related (make it a link), no (leave it out)."""
    if mark not in MARKS:
        raise ValueError("A mark is same, related, no, or unmarked.")
    if not PAIR.fullmatch(name or ""):
        raise LookupError("That is not a join of this study.")
    ppath = Path(home) / "out" / name.replace("_counts.json", "_private.json")
    if not ppath.is_file():
        raise LookupError("That join's private file is not on disk.")
    g = json.loads(ppath.read_text(encoding="utf-8"))
    try:
        m = g["matches"][int(n)]
        if int(n) < 0:
            raise IndexError
    except (ValueError, IndexError):
        raise LookupError("That glue pair is not in this join.") from None
    p = marks_path(home, g["a"]["root"], g["b"]["root"])
    line = json.dumps(dict(when=when or status.rt.now(), by=by or status.RUNNER, run=name, of="glue", mark=mark,
                           pair=[[g["a"]["root"], m["a"]], [g["b"]["root"], m["b"]]]), ensure_ascii=False)
    with open(p, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())
    return dict(file=p.name, mark=mark)


def note_path(home, name, n, side):
    """The file of one note of one candidate, only if it is inside the vault the run read."""
    if side not in ("a", "b"):
        raise LookupError("Name the first or the second note.")
    g, c = _candidate(home, name, n)
    root = Path(g[side]["root"]).resolve()
    nid = c[side]
    if not nid.startswith("note:"):
        raise LookupError("That candidate does not name a note.")
    f = (root / nid[len("note:"):]).resolve()
    if root not in f.parents or not f.is_file():
        raise LookupError("That note is no longer in its vault.")
    return f


CONNECT = re.compile(r"vault_connect_[A-Za-z0-9-]+__[A-Za-z0-9-]+_(\d{8}T\d{6}Z)_counts\.json")


def _connect_runs(home):
    """The newest connections run of each pair of vaults."""
    d, out = Path(home) / "out", {}
    for f in (sorted(d.glob("vault_connect_*_counts.json")) if d.is_dir() else []):
        m = CONNECT.fullmatch(f.name)
        if not m:
            continue
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            key = (c["a"]["root"], c["b"]["root"])
        except (ValueError, KeyError, TypeError):
            continue
        if key not in out or m.group(1) > out[key]["stamp"]:
            out[key] = dict(file=f.name, stamp=m.group(1), counts=c)
    return out


def _connect_private(home, name):
    if not CONNECT.fullmatch(name or ""):
        raise LookupError("That is not a connections run of this study.")
    ppath = Path(home) / "out" / name.replace("_counts.json", "_private.json")
    if not ppath.is_file():
        raise LookupError("That run's private file is not on disk.")
    return json.loads(ppath.read_text(encoding="utf-8"))


def add_proposed_mark(home, name, n, mark, by=None, when=None):
    """The author's word on one proposed same-thing pair of a connections run: same (glue it at the next join), no
    (never the same thing), or unmarked (clear). One line added to his marks file, never rewritten."""
    if mark not in ("same", "no", "unmarked"):
        raise ValueError("A mark here is same, no, or unmarked.")
    g = _connect_private(home, name)
    try:
        q = g["proposed"][int(n)]
        if int(n) < 0:
            raise IndexError
    except (ValueError, IndexError):
        raise LookupError("That proposed pair is not in this run.") from None
    p = marks_path(home, g["a"]["root"], g["b"]["root"])
    line = json.dumps(dict(when=when or status.rt.now(), by=by or status.RUNNER, run=name, of="proposed", mark=mark,
                           pair=[[g["a"]["root"], q["a"]], [g["b"]["root"], q["b"]]]), ensure_ascii=False)
    with open(p, "a", encoding="utf-8") as f:
        f.write(line + "\n")
        f.flush()
        os.fsync(f.fileno())
    return dict(file=p.name, mark=mark)


def _connect_for(home, a_root, b_root, aix, bix):
    """The newest connections run for this pair, placed on the join's nodes, with the author's marks as they are now."""
    runs_ = _connect_runs(home)
    r = max((v for k,v in runs_.items() if set(k) == {a_root,b_root}), key=lambda v:v["file"][-28:], default=None)
    if not r:
        return None
    g = _connect_private(home, r["file"])
    swapped = g["a"]["root"] != a_root                    # the run named the two vaults in the other order
    marks, _ = read_marks(home, a_root, b_root)
    mk = lambda x, y: marks.get(frozenset(((g["a"]["root"], x), (g["b"]["root"], y))))

    def place(t):
        pa, pb = (t["b"], t["a"]) if swapped else (t["a"], t["b"])
        return dict(l=t["l"], k=t["k"], links=t["links"], glued=t["glued"], p=t["p"], a=aix.get(pa), b=bix.get(pb))
    items, lost = [], 0
    for c in g["connections"]:
        x, y = (c["b"], c["a"]) if swapped else (c["a"], c["b"])
        if x not in aix or y not in bix:
            lost += 1
            continue
        items.append(dict(a=aix[x], b=bix[y], a_title=c["b_title"] if swapped else c["a_title"], b_title=c["a_title"] if swapped else c["b_title"],
                          chance=round(float(c["chance"]), 3), sim=round(float(c["wording"]), 3), shared=c["shared"], through=[place(t) for t in c["through"]]))
    prop = [dict(n=k, a=aix.get(q["b"] if swapped else q["a"]), b=bix.get(q["a"] if swapped else q["b"]), mark=(lambda m: None if m in (None, "unmarked") else m)(mk(q["a"], q["b"])),
                 a_title=q["b_title"] if swapped else q["a_title"], b_title=q["a_title"] if swapped else q["b_title"], wording=round(float(q["wording"]), 3))
            for k, q in enumerate(g["proposed"])]
    c = r["counts"]
    return dict(file=r["file"], items=items, lost=lost, proposed=prop, at_least=c["connections"]["at_least"], pairs=c["connections"]["pairs"],
                folds_higher=c["heldout_auc"]["folds_combination_higher"], heldout=c['heldout_auc'], coefficients=c['coefficients'], calibration=c['calibration_heldout'], inside=c['inside'], trace=_trace_state(home, "out/" + r["file"]))


# ------------------------------------------------------------------ kept pairs, and taking one to stage one as a question
# Keep: the author marks a pair of notes as worth thinking about, from any list. One line per press, in a file for the
# pair of vaults, never rewritten. Take to stage one: his question, in his own words, opens a question record from stage
# one's own template, read from disk as it stands. The app fills only lines it knows; no title of a private note goes
# into the record (the template's rule), so the pair is named by its line in the kept file.
LISTS = {"manual": "Picked together", "across": "Across the brains", "matches": "Matches by name", "pairs": "Two links apart", "similar": "Similar notes"}


def kept_path(home, root_x, root_y):
    x, y = sorted([_slug(root_x), _slug(root_y)])
    return Path(home) / "out" / f"vault_kept_{x}__{y}.jsonl"


def _join_notes(home, name):
    """A recorded join's private file and its nodes in the order the page numbers them."""
    if not PAIR.fullmatch(name or ""):
        raise LookupError("That is not a join of this study.")
    ppath = Path(home) / "out" / name.replace("_counts.json", "_private.json")
    if not ppath.is_file():
        raise LookupError("That join's private file is not on disk.")
    g = json.loads(ppath.read_text(encoding="utf-8"))
    return g, list(g["a"]["nodes"]), list(g["b"]["nodes"])


def _pair_of(home, name, a, b):
    g, an, bn = _join_notes(home, name)
    try:
        ia, ib = int(a), int(b)
        if ia < 0 or ib < 0:
            raise IndexError
        x, y = an[ia], bn[ib]
    except (ValueError, IndexError):
        raise LookupError("That pair is not in this join.") from None
    if g["a"]["nodes"][x].get("kind") != "note" or g["b"]["nodes"][y].get("kind") != "note":
        raise LookupError("Only a pair of notes can be kept.")
    return g, x, y


def _number(v):
    if v in ("", None):
        return None
    f = float(v)
    if not 0 <= f <= 1000:
        raise ValueError("That number is out of range.")
    return round(f, 4)


def read_kept(home, root_a, root_b):
    """The pairs kept now, oldest first: {(id in a, id in b): entry}, with the record each was taken to, if any."""
    p, cur = kept_path(home, root_a, root_b), {}
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                m = json.loads(line)
                where = {r: n for r, n in m["pair"]}
                key = (where[str(root_a)], where[str(root_b)])
            except (ValueError, KeyError, TypeError):
                continue
            if m.get("kept") is True:
                cur[key] = dict(m)
            elif m.get("kept") is False:
                cur.pop(key, None)
            elif m.get("record") and key in cur:
                cur[key]["record"] = m["record"]
    return cur


def _append(p, entry):
    p.parent.mkdir(exist_ok=True)
    n = sum(1 for _ in p.open(encoding="utf-8")) + 1 if p.is_file() else 1
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(entry, line=n), ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    return n


def set_kept(home, name, a, b, list_key, number, keep, when=None):
    """Keep or un-keep one pair of notes of a join. One line added; nothing rewritten."""
    if list_key not in LISTS:
        raise ValueError("That list is not one of the page's lists.")
    if keep not in ("yes", "no"):
        raise ValueError("Keep is yes or no.")
    g, x, y = _pair_of(home, name, a, b)
    p = kept_path(home, g["a"]["root"], g["b"]["root"])
    n = _append(p, dict(when=when or status.rt.now(), by=status.RUNNER, kept=keep == "yes", list=list_key, number=_number(number),
                        join=name, pair=[[g["a"]["root"], x], [g["b"]["root"], y]]))
    return dict(file=p.name, kept=keep == "yes", line=n)


def _kept_for(home, a_root, b_root, aix, bix):
    out = []
    for (x, y), e in read_kept(home, a_root, b_root).items():
        if x in aix and y in bix:
            out.append(dict(a=aix[x], b=bix[y], list=e.get("list"), list_name=LISTS.get(e.get("list"), ""), number=e.get("number"),
                            when=e.get("when", "")[:10], line=e.get("line"), record=e.get("record")))
    return out


def _similar_for(home, a_root, b_root, aix, bix):
    """The newest similar-notes run for this pair, with its candidates placed on the blend's nodes.
    A pair's score stays in the private file: it is not passed to the page."""
    runs_ = [r for r in similar_runs(home) if {r["a_root"], r["b_root"]} == {a_root, b_root}]
    if not runs_:
        return None
    r = max(runs_, key=lambda x: x["stamp"])
    ppath = Path(home) / "out" / r["file"].replace("_counts.json", "_private.json")
    if not ppath.is_file():
        return dict(file=r["file"], candidates=[], lost=0, missing=True, count=r["candidates"], pairs=r["pairs"], threshold=r["threshold"],
                    trace=_trace_state(home, "out/" + r["file"]))
    g = json.loads(ppath.read_text(encoding="utf-8"))
    swapped = g["a"]["root"] != a_root
    cands, lost = [], 0
    marks, bad_lines = read_marks(home, a_root, b_root)
    for n, c in enumerate(g.get("candidates", [])):
        a, b, at, bt = (c["b"], c["a"], c["b_title"], c["a_title"]) if swapped else (c["a"], c["b"], c["a_title"], c["b_title"])
        if a in aix and b in bix:
            mk = marks.get(frozenset(((g["a"]["root"], c["a"]), (g["b"]["root"], c["b"]))))
            cands.append(dict(n=n, a=aix[a], b=bix[b], a_title=at, b_title=bt, words=list(c.get("words", [])), score=round(float(c.get("score", 0)), 3),
                              mark=None if mk in (None, "unmarked") else mk, side_a="b" if swapped else "a", side_b="a" if swapped else "b"))
        else:
            lost += 1
    cands.sort(key=lambda k: -k["score"])                 # his standing choice: scores shown, the list in score order
    return dict(file=r["file"], candidates=cands, lost=lost, missing=False, marks_file=marks_path(home, a_root, b_root).name, unreadable_marks=bad_lines, count=r["candidates"], pairs=r["pairs"], threshold=r["threshold"],
                trace=_trace_state(home, "out/" + r["file"]))


def blend_payload(home, name):
    """One recorded blend of two vaults, in the shape the page draws."""
    if not PAIR.fullmatch(name or ""):
        raise LookupError("That is not a blend result of this study.")
    cpath = Path(home) / "out" / name
    ppath = Path(home) / "out" / name.replace("_counts.json", "_private.json")
    if not cpath.is_file() or not ppath.is_file():
        raise LookupError("That blend's two result files are not both on disk.")
    c, g = json.loads(cpath.read_text(encoding="utf-8")), json.loads(ppath.read_text(encoding="utf-8"))
    problems, sides = [], {}
    for side in ("a", "b"):
        nodes = g[side]["nodes"]
        ix = {k: i for i, k in enumerate(nodes)}
        edges = [(ix[s], ix[t]) for s, t, _ in g[side]["edges"] if s in ix and t in ix]
        if len(edges) != len(g[side]["edges"]):
            problems.append(f"links in the {'first' if side == 'a' else 'second'} brain that name a node not in it: {len(g[side]['edges']) - len(edges)}")
        root = g[side]["root"]
        nf = note_facts(root, nodes)
        sides[side] = (ix, dict(name=Path(root).name.replace("_", " "), root=root, edges=edges,
                                nodes=[dict(dict(k=n.get("kind"), l=n.get("label", ""), f=n.get("folder")), **nf.get(key, {})) for key, n in nodes.items()],
                                notes=sum(1 for n in nodes.values() if n.get("kind") == "note")))
    marks_now, _ = read_marks(home, g["a"]["root"], g["b"]["root"])
    glue = []
    for i, m in enumerate(g["matches"]):
        if m.get("a") in sides["a"][0] and m.get("b") in sides["b"][0]:
            ex = [h for h in m["how"] if h[0] != CONFIRMED]
            ha, hb = (ex or m["how"])[0]
            mk = marks_now.get(frozenset(((g["a"]["root"], m["a"]), (g["b"]["root"], m["b"]))))
            glue.append(dict(n=i, a=sides["a"][0][m["a"]], b=sides["b"][0][m["b"]], kind=ha if ha == hb else ha + " = " + hb, confirmed=any(h[0]==CONFIRMED for h in m["how"]),
                             exact=bool(ex), mark=None if mk in (None, "unmarked") else mk))
        else:
            problems.append("a glue point names a node that is not in the graphs")
    if len(g["matches"]) != c.get("matches"):
        problems.append("the counts file and the private file disagree on the number of shared items")
    aix, bix, ra, rb = sides["a"][0], sides["b"][0], g["a"]["root"], g["b"]["root"]
    links = [[aix[x], bix[y]] for x, y in g.get("links", []) if x in aix and y in bix]
    tri = lambda key: None if g.get(key) is None else [[aix[x], bix[y], k] for x, y, k in g[key] if x in aix and y in bix]
    marks, _ = read_marks(home, ra, rb)                    # what he has marked now, against what this join used
    now = lambda v: {k for k, mk in marks.items() if mk == v}
    j_same = {frozenset(((ra, m["a"]), (rb, m["b"]))) for m in g["matches"] if any(h[0] == CONFIRMED for h in m["how"])}
    j_rel = {frozenset(((ra, x), (rb, y))) for x, y in g.get("links", [])}
    j_all = {frozenset(((ra, m["a"]), (rb, m["b"]))) for m in g["matches"]}
    pending = dict(same=len(now("same") - j_same), related=len(now("related") - j_rel), withdrawn=len((j_same - now("same")) | (j_rel - now("related"))),
                   glue_out=len(j_all & (now("no") | now("related"))))      # glue pairs he has since rejected or made links
    scored, scored_lost = None, 0                          # pairs two links apart, in the join's own score order
    if g.get("scored") is not None:
        an_, bn_ = g["a"]["nodes"], g["b"]["nodes"]
        title = lambda nodes, k: nodes[k].get("title_field") or nodes[k].get("label", "")
        item = lambda t: (an_[t["a"]] if t.get("a") in an_ else bn_.get(t.get("b"), {}))
        scored = []
        for r in g["scored"]:
            if r.get("a") not in aix or r.get("b") not in bix:
                scored_lost += 1
                continue
            scored.append(dict(a=aix[r["a"]], b=bix[r["b"]], a_title=title(an_, r["a"]), b_title=title(bn_, r["b"]), score=round(float(r["ra"]), 3),
                               shared=r["cn"], ra=r["ra"], aa=r["aa"], ja=r["ja"], sim=None if r.get("sim") is None else round(float(r["sim"]), 3),
                               through=[dict(l=item(t).get("label", ""), k=item(t).get("kind", ""), links=t["links"],
                                             a=aix.get(t.get("a")), b=bix.get(t.get("b"))) for t in r["through"]]))
        if scored_lost:
            problems.append(f"scored pairs that name a note not in this join: {scored_lost}")
    sim = _similar_for(home, g["a"]["root"], g["b"]["root"], sides["a"][0], sides["b"][0])
    conn = _connect_for(home, g["a"]["root"], g["b"]["root"], sides["a"][0], sides["b"][0])
    kept = _kept_for(home, g["a"]["root"], g["b"]["root"], sides["a"][0], sides["b"][0])
    if conn and conn["lost"]:
        problems.append(f"connections that name a note not in this join: {conn['lost']}")
    if sim and sim["lost"]:
        problems.append(f"similar-note candidates that name a note not in this blend: {sim['lost']}")
    return dict(home=str(home), kind="vaults", recorded=True, file=name,
                ambiguous=[dict(a=aix[x], b=bix[y]) for x,y in g.get("ambiguous",[]) if x in aix and y in bix], similar=sim, connect=conn, kept=kept, links=links, depth=3,
                exact=c.get("matches_exact", len(g["matches"])), confirmed=c.get("matches_confirmed", 0),
                indirect=dict(counts=c.get("indirect"), pairs=tri("indirect")),
                indirect_links=dict(counts=c.get("indirect_with_related_links"), pairs=tri("indirect_with_related_links")),
                pending=pending, stale_join=any(pending.values()), scored=scored, scored_info=c.get("scored"),
                baseline=(Path(home) / "crossfield_baseline.py").is_file(), rule=c.get("rule", ""), a=sides["a"][1], b=sides["b"][1], glue=glue,
                glued_classes=c["joined"]["glued_classes"], joined=c["joined"], by_kind=c.get("matches_by_kind", {}), bridges=[],
                bridge_rule=False, bridges_recorded=False, problems=problems,
                graph_trace=_trace_state(home, "out/" + name), bridges_trace=None)


def laboratory(home, brains_path=None):
    """Both graphs, the glue, and the bridges, with every inconsistency counted instead of hidden."""
    g, b = None, None   # the papers-and-manuscripts brain is not part of the standalone app (was: _read(home, GRAPH_FILE), _read(home, BRIDGES_FILE))
    out = dict(home=str(home), graph_file=GRAPH_FILE, bridges_file=BRIDGES_FILE,
               graph_trace=_trace_state(home, GRAPH_FILE), bridges_trace=_trace_state(home, BRIDGES_FILE),
               brains=brains_on_disk(brains_path), recorded=g is not None, kind="papers", bridge_rule=True,
               reader=(Path(home) / "crossfield_bridge.py").is_file(), vault_blends=vault_blends(home))
    if g is None:
        return out
