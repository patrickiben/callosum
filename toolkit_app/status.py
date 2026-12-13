"""Every read the toolkit app makes: the stages, the studies, and each study's traces.

The traces are read with result_trace.py's own functions (find_traces, load, findings_of), imported by path from this folder.
Standard library only, no network.
"""
import sys

sys.dont_write_bytecode = True          # no __pycache__ beside the tools

import datetime
import hashlib
import importlib.util
import json
import os
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent                      # toolkit_app
ROOT = HERE.parent                                          # the project folder
TRACE_TOOL = HERE / "result_trace.py"
# MAP_BUILDER: the suite's stage map is not part of the standalone app
MANUAL = ROOT / "manual"                                    # no manual folder in the standalone app
STUDIES = HERE / "studies.json"
RUNNER = "Callosum"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rt = _load("result_trace", TRACE_TOOL)
# bm = _load("build_map", MAP_BUILDER)    # the suite's stage map: not part of the standalone app


def stages():
    """The five stages in suite order, as the map builder holds them."""
    return []      # the suite's five stages are not part of the standalone app
    # return [dict(n=s["n"], word=s["word"], name=s["name"], status=s["status"]) for s in bm.STAGES]


def manual_pages():
    """Manual pages that exist today, by file name."""
    return sorted(p.name for p in MANUAL.glob("*.html")) if MANUAL.is_dir() else []


# ---------- studies ----------

def study_id(home):
    return hashlib.sha256(str(home).encode("utf-8")).hexdigest()[:16]


def read_studies(path=None):
    p = Path(path or STUDIES)
    if not p.exists():
        return []
    rows = json.loads(p.read_text(encoding="utf-8"))
    return [dict(id=study_id(r["home"]), name=r["name"], home=r["home"], added=r["added"]) for r in rows]


def find_study(sid, path=None):
    for s in read_studies(path):
        if s["id"] == sid:
            return s
    raise LookupError("No study with that id is in the list.")


def add_study(home, name, path=None, today=None):
    """Append one study. Refuses a home that is not a folder or is already in the list."""
    p = Path(path or STUDIES)
    home = Path(home).expanduser().resolve()
    name = (name or "").strip() or home.name
    if not home.is_dir():
        raise ValueError(f"Not a folder: {home}")
    if len(name) > 120:
        raise ValueError("The name is longer than 120 characters.")
    before = p.read_bytes() if p.exists() else b"[]"
    rows = json.loads(before.decode("utf-8"))
    if any(Path(r["home"]) == home for r in rows):
        raise ValueError(f"This folder is already in the list: {home}")
    rows.append(dict(name=name, home=str(home), added=today or datetime.date.today().isoformat()))
    now = p.read_bytes() if p.exists() else b"[]"
    if now != before:                                         # the file changed in between: refuse, write nothing
        raise ValueError("studies.json changed while adding. Nothing was written; try again.")
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".studies.", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, p)
    return dict(id=study_id(str(home)), name=name, home=str(home), added=rows[-1]["added"])


def study_row(s):
    """What step one reads for the Studies screen: the two records and the traces."""
    home = Path(s["home"])
    row = dict(s, exists=home.is_dir())
    row["question_record"] = (home / "QUESTION_RECORD.md").is_file()
    row["process_ledger"] = (home / "PROCESS_LEDGER.md").is_file()
    if home.is_dir():
        ts = traces(home)
        row["traces"] = len(ts["traces"])
        row["not_holding"] = sum(1 for t in ts["traces"] if not t["holds"])
    else:
        row["traces"] = row["not_holding"] = None
    return row


# ---------- traces ----------

def follow_log(tp):
    """The follow log beside a trace, named as result_trace.record() names it."""
    s = str(tp)
    return Path(s[: -len(rt.SUFFIX)] + ".trace.followed.jsonl") if s.endswith(rt.SUFFIX) else Path(s + ".followed.jsonl")


def read_follows(tp):
    log = follow_log(tp)
    out = []
    if log.is_file():
        for i, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                out.append(dict(line=i, entry=json.loads(line)))
            except ValueError:
                out.append(dict(line=i, raw=line))
    return out


def traces(home):
    """Every current trace under the home, read with the trace tool's own functions."""
    home = Path(home).resolve()
    cur, old = rt.find_traces(home)
    rows = []
    for tp in cur:
        result = str(tp)[: -len(rt.SUFFIX)]
        r = dict(trace=str(tp.relative_to(home)), result=str(Path(result).relative_to(home)),
                 earlier=sum(1 for o in old if o.name.startswith(Path(result).name + ".trace.")))
        try:
            _, t, h = rt.load(tp)
            found, n = rt.findings_of(t, h, tp)
            r.update(written=t.get("written"), by=t.get("by"), holds=not found, findings=found, files=n)
        except SystemExit as ex:                               # load() exits when a trace is missing
            r.update(written=None, by=None, holds=False, findings=[f"could not be read: {ex}"], files=0)
        except Exception as ex:
            r.update(written=None, by=None, holds=False, findings=[f"could not be read: {type(ex).__name__}: {ex}"], files=0)
        r["follows"] = read_follows(tp)
        rows.append(r)
    return dict(home=str(home), traces=rows)


def trace_in_home(home, rel):
    """The absolute trace path for a relative one, only when find_traces lists it as a current trace."""
    home = Path(home).resolve()
    cur, _ = rt.find_traces(home)
    for tp in cur:
        if str(tp.relative_to(home)) == rel:
            return tp
    raise LookupError("That trace is not a current trace under this study's home.")
