"""Private Stage 1 drafts, bibliographic counts and versioned handoffs."""

from __future__ import annotations
import csv
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import tempfile


def now():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def digest(b):
    return hashlib.sha256(b).hexdigest()


def uid():
    return secrets.token_hex(8)


def clean(value, limit=32000):
    if not isinstance(value, str) or len(value) > limit or "\0" in value:
        raise ValueError(f"Use text up to {limit:,} characters.")
    return value


def atomic(path, contents):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".writing-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(contents)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def save(path, data):
    atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def read(p, fallback):
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else fallback


def literature(data):
    """Count journals in an imported RIS or tabular search export, locally."""
    text = clean(data, 6_000_000).lstrip("\ufeff").strip()
    rows = []
    if re.search(r"(?m)^TY\s+- ", text):
        for block in re.split(r"(?m)^ER\s+-.*$", text):
            fields = dict(re.findall(r"(?m)^([A-Z0-9]{2})\s+- (.+)$", block))
            if not fields:
                continue
            field = lambda names: next((fields.get(k, "").strip() for k in names if fields.get(k)), "")
            rows.append((field(["JO", "JF", "T2", "JA"]), field(["DO"]), field(["TI", "T1"])))
    else:
        dialect = csv.excel_tab if "\t" in text.split("\n")[0] else csv.excel
        records = csv.DictReader(io.StringIO(text), dialect=dialect)
        for raw in records:
            row = {str(k).strip().lower(): str(v or "").strip() for k, v in raw.items()}
            field = lambda names: next((row[k] for k in names if row.get(k)), "")
            rows.append(
                (
                    field(
                        [
                            "journal",
                            "journal title",
                            "publication title",
                            "source title",
                            "source",
                            "publication",
                            "journal name",
                            "venue",
                            "container-title",
                        ]
                    ),
                    field(["doi", "digital object identifier"]),
                    field(["title", "article title"]),
                )
            )
    seen = set()
    stats = {}
    skipped = duplicates = 0
    for journal, doi, title in rows:
        j = " ".join(journal.split())
        if not j or len(j) > 300:
            skipped += 1
            continue
        doi = re.sub(r"(?i)^(https?://(dx\.)?doi\.org/|doi: *)", "", doi).casefold()
        key = ("doi", doi) if doi else ("title", " ".join(title.casefold().split())) if title else None
        if key and key in seen:
            duplicates += 1
            continue
        if key:
            seen.add(key)
        entry = stats.setdefault(j.casefold(), {"name": j, "count": 0})
        entry["count"] += 1
    if not stats:
        raise ValueError(
            "No journal names found. Use RIS or a CSV with a Journal, Source title or Publication title column."
        )
    return dict(
        rows=len(rows),
        skipped=skipped,
        duplicates=duplicates,
        journals=sorted(stats.values(), key=lambda r: (-r["count"], r["name"])),
        sha256=digest(data.encode()),
        date=now()[:10],
    )


FIELDS = {
    "project": "Study name",
    "lead": "Initial question",
    "origin": "Source and competing explanation",
    "search": "Prior art and search strategy",
    "control": "Known work, search control and remaining gap",
    "conflict": "Overlap with other work and submission restrictions",
    "route": "Article type, submission route, timing and fallback",
    "release": "Dissemination plan",
    "shape": "How readers and venue requirements change this study",
    "question": "Final research question",
    "estimand": "Estimand or precise proposition",
    "stakes": "Who needs the answer and why",
    "outcomes": "Consequences of positive, negative and uncertain answers",
    "done": "Done means",
    "dead": "Dead means",
    "feasible": "Feasibility, access and cost",
    "obligations": "Method, evidence and reporting commitments",
    "risk": "Biggest risk and cheapest decisive test",
    "choice": "Author decision",
    "decision": "Reason and timing relative to measurement",
    "author": "Decision made by",
}
VFIELDS = {
    "name": "Outlet or channel",
    "role": "Choice",
    "audience": "Readership and scope",
    "rule": "Relevant policy and article requirements",
    "source": "Official page",
    "date": "Date checked",
    "implication": "Design consequence",
    "snapshot": "Saved policy file digest",
}
ROUTE_DETAILS = {
    "medium": "Format",
    "access": "Access, timing, cost and rights",
    "fit": "Reason for this option",
    "barrier": "Constraint or incompatibility",
}
OUTLET_FIELDS = {**VFIELDS, **ROUTE_DETAILS}
REQUIRED = (
    "project",
    "lead",
    "search",
    "control",
    "route",
    "release",
    "shape",
    "question",
    "estimand",
    "stakes",
    "outcomes",
    "done",
    "dead",
    "obligations",
    "choice",
    "decision",
    "author",
)


def present(value):
    return value.strip().casefold() not in (
        "",
        "open",
        "tbd",
        "unknown",
        "n/a",
        "?",
        "pending",
        "-",
        "none",
    )


def gaps(q):
    notes = [FIELDS[k] for k in REQUIRED if not present(q.get(k, ""))]
    chosen = [j for j in q["venues"] if j["role"] == "target"]
    if len(chosen) != 1:
        notes.append("One primary manuscript outlet")
    else:
        notes.extend(
            "Target · " + label
            for k, label in VFIELDS.items()
            if k not in ("snapshot", "role") and not present(chosen[0].get(k, ""))
        )
        if chosen[0].get("barrier", "").strip():
            notes.append("Resolve the primary outlet constraint")
    for i, v in enumerate(q["venues"], 1):
        if v["role"] == "share":
            if v.get("barrier", "").strip():
                notes.append(f"Resolve channel {i} constraint")
            for k in ("name", "audience", "implication"):
                if not present(v.get(k, "")):
                    notes.append(f"Channel {i} · " + VFIELDS[k])
    if q.get("choice") != "start" or not q.get("decided"):
        notes.append("Decision to start")
    return notes


def make_plan(q):
    p = {
        k: q.get(k, "")
        for k in [
            "project",
            "lead",
            "search",
            "route",
            "release",
            "shape",
            "question",
            "estimand",
            "stakes",
            "outcomes",
            "done",
            "dead",
            "obligations",
            "choice",
            "decision",
        ]
    }
    p["lead"] += "\n" + q["origin"]
    p["search"] += "\n" + q["control"]
    p["journals"] = "\n\n".join(
        "\n".join(f"{label} · {v[k]}" for k, label in OUTLET_FIELDS.items() if v.get(k))
        for v in q["venues"]
    )
    if p["choice"] == "start" and gaps(q):
        p["choice"] = ""
        p["decision"] += "\nStart held for review · " + " · ".join(gaps(q))
    p["decision"] += f"\n{q['author']} · {q.get('decided', '')}"
    p["obligations"] += "\n" + q["feasible"] + "\n" + q["risk"]
    p["route"] += "\n" + q["conflict"]
    return dict(schema="study-plan/2", plan=p, recheck={})


def documents(q):
    def group(title, keys):
        return [f"## {title}"] + [f"### {FIELDS[k]}\n\n{q[k].strip() or 'Open'}" for k in keys.split()]

    ref = q.get("source")
    stamp = f"Callosum · {q['id']} · revision {q['version']} · saved {q['updated']}"
    intro = [
        f"# Question record · {q['project'] or 'Untitled'}",
        stamp,
        "Private working record. The author decides which claims the evidence supports.",
        f"Opened {q['created']}. Decision recorded {q.get('decided') or 'pending'}.",
        f"Source · saved pair {ref} (private). Its discovery score does not establish novelty or usefulness."
        if ref
        else "Source · direct entry",
    ]
    report = (
        intro
        + group("RQ0–RQ2 · Lead and evidence", "lead origin search control")
        + ["## RQ7 · Potential journals"]
    )
    for c in q.get("counts", []):
        report.append(
            f"Literature import · {c['date']} · {c['rows']} entries · {c['duplicates']} repeats · {c['skipped']} missing or unusable outlets · SHA-256 {c['sha256']}"
        )
        report.append("\n".join(f"- {r['name']} ({r['count']})" for r in c["journals"]))
    if not q["venues"]:
        report.append("Manuscript outlet open.")
    for v in q["venues"]:
        report.append(f"### {v['name'] or 'Unnamed'} · {v['role']}")
        report.extend(
            f"{label} — {v.get(k) or 'Open'}"
            for k, label in OUTLET_FIELDS.items()
            if k not in ("name", "role") and (k in VFIELDS or v.get(k))
        )
    report += group("Submission and dissemination", "route release shape")
    report += group("RQ3–RQ5 · Fit, stakes and feasibility", "conflict stakes outcomes feasible risk")
    report += group(
        "RQ6 · Author decision and precise target",
        "question estimand done dead obligations choice author decision",
    )
    missing = gaps(q)
    report += [
        "## Handoff status",
        "Open items\n\n" + "\n".join("- " + k for k in missing)
        if missing
        else "Author selected start. Scientific adequacy and evidence still require review.",
    ]
    docs = {
        "QUESTION_RECORD.md": "\n\n".join(report) + "\n",
        "Study-plan.json": json.dumps(make_plan(q), indent=2, ensure_ascii=False) + "\n",
    }
    if not missing:
        methods = [
            "# Process ledger · " + q["project"],
            stamp,
            "Research plan. Preserve the original question record and date any departure.",
            "## RP9 · Study location and provenance\n\nOpen",
            *group("RP0 · Stage 1 commitments", "question estimand stakes outcomes done dead"),
            "### Deciding methodological question\n\nOpen",
            "### Outlet and dissemination evidence\n\n" + make_plan(q)["plan"]["journals"],
            *group("RP2 · Design obligations", "route release shape obligations feasible"),
            "### How will the method identify the target?\n\nSpecify design or proof, estimator, assumptions, comparison, time, precision and sensitivity checks. Price an alternative.",
            "| Target or constraint | Method | Check | Article location or public output |\n|---|---|---|---|\n| | | | |",
            *group("RP1 · Risk to test first", "risk"),
            "### Before a run\n\nRecord a dated go, stop and rethink rule. Keep estimated, actual and verification costs separate.",
            "## Communicating the result\n\nState the target and reader stakes in the abstract and opening. At the close, answer on the same terms with uncertainty and limits. Test the hardest step with a fresh reader before sharing.",
        ]
        docs["PROCESS_LEDGER.md"] = "\n\n".join(methods) + "\n"
    return docs


class Records:
    def __init__(self, root):
        self.root = root / "questions"
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, ident):
        if not re.fullmatch(r"[a-f0-9]{16}", ident):
            raise ValueError("Unknown question.")
        return self.root / ident

    def index(self):
        out = []
        for file in self.root.glob("*/current.json"):
            q = read(file, {})
            out.append(
                {
                    k: q[k]
                    for k in (
                        "id",
                        "version",
                        "project",
                        "lead",
                        "question",
                        "choice",
                        "updated",
                        "source",
                    )
                }
            )
        return sorted(out, key=lambda q: q["updated"], reverse=True)

    def get(self, ident):
        q = read(self.path(ident) / "current.json", None)
        if not q:
            raise ValueError("This question is missing.")
        return q

    def write(self, q):
        d = self.path(q["id"])
        q["updated"] = now()
        q["version"] += 1
        q["missing"] = gaps(q)
        save(d / "current.json", q)
        return q

    def create(self, project, lead, source):
        q = dict.fromkeys(FIELDS, "")
        q.update(
            id=uid(),
            created=now(),
            project=clean(project, 200).strip(),
            lead=clean(lead).strip(),
            source=source,
            version=0,
            decided="",
            venues=[],
            counts=[],
        )
        if not q["lead"] and not q["project"]:
            raise ValueError("Name the project or write your starting question.")
        return self.write(q)

    def current(self, data):
        q = self.get(data["id"])
        if q["version"] != data["version"]:
            raise ValueError(
                "This draft changed in a different tab. Copy your unsaved text before reloading."
            )
        return q

    def update(self, data):
        q = self.current(data)
        changes = {k: clean(data["fields"][k], 200 if k == "project" else 32000) for k in FIELDS}
        if changes["choice"] not in ("", "start", "park", "drop"):
            raise ValueError("Choose start, park or drop.")
        if not isinstance(data["venues"], list) or len(data["venues"]) > 60:
            raise ValueError("Limit the comparison to 60 journals.")
        venues = []
        for row in data["venues"]:
            v = {k: clean(row.get(k, "")) for k in OUTLET_FIELDS}
            if v["role"] not in ("target", "alternative", "candidate", "share"):
                raise ValueError("Unknown outlet role.")
            if v["role"] == "target" and v["medium"] not in (
                "",
                "Journal article",
                "Conference paper",
                "Preprint",
                "Report",
                "Other manuscript",
            ):
                raise ValueError(
                    "Choose a manuscript format for the primary outlet. Add other products as dissemination channels."
                )
            if v["date"]:
                if dt.date.fromisoformat(v["date"]) > dt.date.today():
                    raise ValueError("Policy checks must be dated today or earlier.")
            if v["source"] and not re.fullmatch(
                r"https?://[^/\s:@]+(?::\d+)?(?:[/?#][^\s]*)?", v["source"]
            ):
                raise ValueError("Use a journal URL beginning with https:// or http://.")
            venues.append(v)
        if sum(v["role"] == "target" for v in venues) > 1:
            raise ValueError("Choose one target.")
        changed = any(q[k] != changes[k] for k in FIELDS) or q["venues"] != venues
        if changed:
            if q["choice"] or any(
                changes[k] != q[k] for k in ["question", "estimand", "route", "stakes", "decision"]
            ):
                save(self.path(q["id"]) / "versions" / f"{q['version']:06}.json", q)
            scope_changed = q["venues"] != venues or any(
                changes[k] != q[k] for k in FIELDS if k not in ("decision", "choice", "author")
            )
            if scope_changed and q["choice"] == "start" and changes["choice"] == "start":
                changes["choice"] = ""
            if (
                changes["choice"] != q["choice"]
                or changes["decision"] != q["decision"]
                or changes["author"] != q["author"]
            ):
                q["decided"] = now() if changes["choice"] else ""
            q.update(changes, venues=venues)
            self.write(q)
        return q

    def import_counts(self, data):
        q = self.current(data)
        c = literature(data["data"])
        if c["sha256"] not in [x["sha256"] for x in q["counts"]]:
            if q["choice"] == "start":
                save(self.path(q["id"]) / "versions" / f"{q['version']:06}.json", q)
                q["choice"] = q["decided"] = ""
            q["counts"].append(c)
            self.write(q)
        return q

    def export(self, data):
        q = self.current(data)
        docs = documents(q)
        if len(docs["Study-plan.json"].encode("utf8")) > 5_000_000:
            raise ValueError(
                "Plans can be up to 5 MB. Shorten long entries before exporting."
            )
        d = self.path(q["id"]) / "exports" / f"revision-{q['version']:06}"
        d.mkdir(exist_ok=True, parents=True)
        for name, body in docs.items():
            file = d / name
            if file.exists() and file.read_text(encoding="utf-8") != body:
                raise ValueError(
                    "The exported copy was edited outside Callosum. It has been preserved. Save a new revision to export again."
                )
        for name, body in docs.items():
            if not (d / name).exists():
                atomic(d / name, body)
        return dict(directory=str(d), docs=docs)
