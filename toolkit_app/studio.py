"""Callosum's local workspace. User files and analysis outputs live outside the source tree."""

import datetime as dt
from pathlib import Path
import re
import sys
import threading
import unicodedata
import lab
import records
from records import read, save, clean, uid, now, atomic, digest
import runs
import status
import vault_blend

ENGINE = status.ROOT / "crossfield"
EXAMPLES = [
    (
        "Maya’s interests",
        {
            "Hiking": "I like quiet trails with a view and a bit of [[Birdwatching]].",
            "Photography": "I carry an old camera on trips. My favorite things to shoot are [[Sunsets]] and [[Street art]].",
            "Cooking": "I love using herbs from my [[Balcony garden]] for weekend meals.",
            "Birdwatching": "An early morning walk is a good time to spot swifts and practice [[Photography]].",
            "Sunsets": "The footbridge by the river is my favorite place to watch the sky after [[Hiking]].",
            "Balcony garden": "I grow mint and basil. I trade my herbs at the [[Farmers market]].",
            "Farmers market": "Fresh bread and seasonal fruit on Sunday mornings. Good for [[Picnics]].",
            "Street art": "A walking tour of murals would be fun with a [[Sketchbook]].",
            "Picnics": "Pack fresh bread and fruit for a picnic in the park after [[Hiking]].",
            "Sketchbook": "Drawing little scenes from the day helps me notice details when [[Birdwatching]].",
            "Kayaking": "A different view of the city. Stay until dark for [[Sunsets]].",
            "Stargazing": "Find a dark place outside the city for [[Photography]].",
        },
    ),
    (
        "Leo’s interests",
        {
            "Hiking": "I like finding trails with a stop for [[Wild swimming]] or [[Outdoor drawing]].",
            "Photography": "My phone is full of [[Architecture]] and [[Night skies]].",
            "Cooking": "I learned to make pasta with fresh herbs from my [[Kitchen garden]].",
            "Wild swimming": "Find calm water on a [[Bike ride]].",
            "Outdoor drawing": "I draw plants and buildings in a notebook when I visit [[Botanical gardens]].",
            "Kitchen garden": "I grow mint and basil. I trade my herbs with neighbors and make fresh pasta.",
            "Architecture": "I enjoy looking at old bridges and buildings from the [[River walk]].",
            "Night skies": "Away from city lights I can spot stars and try long exposures with [[Photography]].",
            "Park lunches": "Pack fresh bread and fruit for a picnic in the park after [[Bike ride]].",
            "Bike ride": "An easy loop along the [[River walk]] and through the [[Botanical gardens]].",
            "Botanical gardens": "I enjoy the greenhouses, plant labels and [[Outdoor drawing]].",
            "River walk": "I walk along the river with friends and stop to watch birds before [[Cooking]].",
        },
    ),
]


def safe_title(text):
    title = unicodedata.normalize("NFC", " ".join(clean(text, 120).split()))
    if (
        not title
        or title.startswith(".")
        or re.search(r'[\\/\[\]#|:*?"<>]', title)
        or len(title.encode()) > 220
    ):
        raise ValueError(
            "Give each note a short, unique title without brackets, slashes or file punctuation."
        )
    return title


def files(root):
    if not root.is_dir():
        return []
    return sorted(
        p
        for p in root.rglob("*")
        if p.suffix.lower() == ".md"
        and p.is_file()
        and not any(part.startswith(".") for part in p.relative_to(root).parts)
        and not p.is_symlink()
    )


class Studio:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.library = self.root / "library.json"
        self.pins = self.root / "saved.json"
        self.forecasts = self.root / "forecasts.json"
        self.research = records.Records(self.root)
        self.lock = threading.RLock()
        self.scan = threading.Lock()
        self.recent = self.root / "last-pair.json"

    def state(self):
        out = []
        hidden = []
        for b in read(self.library, []):
            if b.get("archived"):
                hidden.append(b)
                continue
            root = Path(b["root"])
            out.append(dict(b, available=root.is_dir(), count=len(files(root))))
        return dict(
            brains=out,
            archived=hidden,
            questions=self.research.index(),
            saved=read(self.pins, []),
            forecasts=read(self.forecasts, []),
            today=dt.date.today().isoformat(),
            last=read(self.recent, []),
            location=str(self.root),
        )

    def get(self, key):
        for item in read(self.library, []):
            if item["id"] == key:
                return item
        raise ValueError("Choose a map from your library.")

    def register(self, name, path, kind):
        path = Path(path).resolve()
        existing = read(self.library, [])
        if kind == "linked":
            if self.root in path.parents or self.root == path or path in self.root.parents:
                raise ValueError("Choose just the notes folder, outside Callosum’s storage.")
            if not files(path):
                raise ValueError("Select a folder containing Markdown (.md) notes.")
            if any(
                x.is_symlink()
                for x in path.rglob("*")
                if not any(k.startswith(".") for k in x.relative_to(path).parts)
            ):
                raise ValueError(
                    "This folder contains linked files. Import copies of the notes instead."
                )
        for b in existing:
            if Path(b["root"]) == path:
                if b.get("archived"):
                    b["archived"] = False
                    save(self.library, existing)
                return b
        entry = dict(
            id=uid(),
            name=clean(name, 120).strip() or path.name,
            root=str(path),
            kind=kind,
            created=now(),
        )
        save(self.library, existing + [entry])
        return entry

    def create(self, name, notes, kind="local"):
        name = clean(name, 120).strip()
        if not name:
            raise ValueError("Give your map a name.")
        if not isinstance(notes, list) or not notes:
            raise ValueError("Add at least one note.")
        data = {}
        for n in notes:
            title = safe_title(n["title"])
            if title.casefold() in data:
                raise ValueError(f"Two notes have the title “{title}”. Give them distinct names.")
            data[title.casefold()] = (title, clean(n.get("body", ""), 2_000_000))
        path = self.root / "brains" / uid()
        path.mkdir(parents=True)
        for title, text in data.values():
            atomic(path / (title + ".md"), text)
        return self.register(name, path, kind)

    def list_notes(self, key):
        b = self.get(key)
        root = Path(b["root"])
        return [dict(file=str(p.relative_to(root)), title=p.stem) for p in files(root)]

    def map_view(self, key):
        item = self.get(key)
        root = Path(item["root"])
        if not root.is_dir():
            raise ValueError("This folder is unavailable. Reconnect the drive.")
        if any(f.is_symlink() for f in root.rglob("*") if f.suffix.lower() == ".md"):
            raise ValueError("Import copies of the notes instead of symbolic links.")
        cb = vault_blend.load_reader(ENGINE)
        nodes, edges, _ = cb.build_vault(str(root))
        ids = {k: None for k, n in nodes.items() if n["kind"] == "note"}
        ids = {k: i for i, k in enumerate(ids)}
        tips = lab.note_facts(root, nodes)
        return dict(
            notes=[
                dict(title=nodes[k]["label"], file=k[5:], text=tips.get(k, {}).get("x", "")) for k in ids
            ],
            edges=[
                [ids[x], ids[y]]
                for x, y, kind in edges
                if kind == "links_to" and x in ids and y in ids and x != y
            ],
        )

    def note(self, data, write=False):
        b = self.get(data["id"])
        if write and b["kind"] == "linked":
            raise ValueError("Linked folders are read-only.")
        root = Path(b["root"])
        current = data.get("file", "")
        if current:
            f = root / current
            if (
                unicodedata.normalize("NFC", str(f))
                not in {unicodedata.normalize("NFC", str(x)) for x in files(root)}
                or root not in f.resolve().parents
                or f.is_symlink()
            ):
                raise ValueError("This note is no longer in the map.")
        elif write:
            f = root / (safe_title(data["title"]) + ".md")
            if f.exists():
                raise ValueError(
                    "This title is already in use. Edit the original note or use another title."
                )
        else:
            raise ValueError("Choose a note.")
        previous = f.read_bytes() if current else b""
        if write:
            if current:
                if data.get("hash") != digest(previous):
                    raise ValueError("This note changed. Copy your edits and reopen it.")
                archive = self.root / "versions" / b["id"] / (digest(previous) + ".md")
                if not archive.exists():
                    atomic(archive, previous.decode("utf-8"))
            atomic(f, clean(data["body"], 2_000_000))
            previous = f.read_bytes()
        return dict(
            title=f.stem,
            file=str(f.relative_to(root)),
            body=previous.decode("utf-8", errors="replace"),
            hash=digest(previous),
        )

    def mentions(self, key, selection=None, expected=None):
        """Suggest explicit title mentions, skip links and fenced blocks. No inference."""
        item = self.get(key)
        if item["kind"] == "linked":
            raise ValueError("Make an editable copy to add links.")
        root = Path(item["root"])
        graph = self.map_view(key)
        notes = graph["notes"]
        cb = vault_blend.load_reader(ENGINE)
        titles = [Path(n["file"]).stem for n in notes]
        names = {}
        for i, t in enumerate(titles):
            if len(t) >= 3:
                names.setdefault(t.casefold(), []).append(i)
        unique = {k: v[0] for k, v in names.items() if len(v) == 1}
        words = sorted((titles[i] for i in unique.values()), key=len, reverse=True)
        if not words:
            return {"rows": []}
        if len(words) > 3000:
            raise ValueError("Use a smaller selection for title suggestions (up to 3,000 titles).")
        matcher = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, words)) + r")(?!\w)", re.I)
        pairs = set(map(tuple, graph["edges"]))
        rows = []
        versions = []
        for i, n in enumerate(notes):
            raw = (root / n["file"]).read_bytes()
            versions.append(digest(raw))
            _, body = cb.split_frontmatter(raw.decode("utf-8", errors="replace"))
            piece = cb.WIKI_RE.sub(" ", cb.FENCE_RE.sub(" ", body))
            for match in matcher.finditer(piece):
                j = unique.get(match.group().casefold())
                if j is None or i == j or (i, j) in pairs:
                    continue
                pairs.add((i, j))
                rows.append(
                    dict(
                        i=i,
                        j=j,
                        source=titles[i],
                        target=titles[j],
                        left=piece[max(0, match.start() - 76) : match.start()],
                        word=match.group(),
                        right=piece[match.end() : match.end() + 76],
                    )
                )
                if len(rows) >= 81:
                    break
            if len(rows) >= 81:
                break
        revision = digest(repr((titles, versions, rows)).encode())
        if selection is None:
            return dict(rows=rows[:80], more=len(rows) > 80, revision=revision)
        if expected != revision:
            raise ValueError("These notes changed. Find links again before adding them.")
        if (
            not selection
            or not isinstance(selection, list)
            or any(type(x) != int or not 0 <= x < min(len(rows), 80) for x in selection)
        ):
            raise ValueError("Choose at least one suggestion.")
        chosen = {}
        for ix in sorted(set(selection)):
            r = rows[ix]
            chosen.setdefault(r["i"], []).append("[[" + r["target"] + "]]")
        updates = []
        for i, links in chosen.items():
            draft = self.note(dict(id=key, file=notes[i]["file"]))
            if draft["hash"] != versions[i]:
                raise ValueError("These notes changed. Find links again.")
            draft["body"] = clean(draft["body"] + "\n\n" + " ".join(links) + "\n", 2_000_000)
            updates.append(dict(draft, id=key))
        for data in updates:
            self.note(data, True)
        return dict(added=len(set(selection)))

    def pair(self, data):
        a, b = self.get(data["a"]), self.get(data["b"])
        ra, rb = Path(a["root"]), Path(b["root"])
        if ra == rb or ra in rb.parents or rb in ra.parents:
            raise ValueError("Choose two separate folders without overlap.")
        home = self.root / "comparisons" / "-".join(sorted([a["id"], b["id"]]))
        return home, ra, rb

    def analyze(self, data):
        home, a, b = self.pair(data)
        home.mkdir(parents=True, exist_ok=True)
        kind = data.get("mode", "compare")
        if kind not in ("compare", "load", "connect", "similar"):
            raise ValueError("Unknown comparison mode.")
        latest = next(
            (x for x in lab.vault_blends(home) if x["a_root"] == str(a) and x["b_root"] == str(b)), None
        )
        messages = []
        if not latest and kind == "load":
            return dict(rebuild=True)
        if kind != "load":
            for root in (a, b):
                if not files(root):
                    raise ValueError("One of the selected maps is empty or unavailable.")
                if any(
                    p.is_symlink()
                    for p in root.rglob("*")
                    if not any(k.startswith(".") for k in p.relative_to(root).parts)
                ):
                    raise ValueError("Use a notes folder without symbolic links, or import copies.")

        def run(fn, paths):
            stamp = dt.datetime.now(dt.timezone.utc)
            while True:
                name = stamp.strftime("%Y%m%dT%H%M%SZ")
                if not any((home / p).exists() for p in paths(a, b, name)):
                    break
                stamp += dt.timedelta(seconds=1)
            result = fn(home, a, b, name, reader_home=ENGINE)
            if result["exit"]:
                lines = (result["stderr"] + "\n" + result["stdout"]).splitlines()
                detail = next((line for line in lines if "More internal links" in line), None)
                raise ValueError(
                    detail
                    or next((s for s in reversed(lines) if s.strip()), "Comparison incomplete.")[:300]
                )
            return result["result"].split("/")[-1]

        if kind == "compare" or not latest:
            file = run(runs.blend_vaults, runs.blend_paths)
            if len(files(a)) * len(files(b)) <= 1_000_000:
                try:
                    run(runs.similar_vaults, runs.similar_paths)
                except ValueError as e:
                    messages.append("Wording comparison unavailable. " + str(e))
            else:
                messages.append(
                    "Over one million potential pairs. Run wording comparison separately if needed."
                )
        else:
            file = latest["file"]
        if kind == "connect":
            run(runs.connect_vaults, runs.connect_paths)
        if kind == "similar":
            run(runs.similar_vaults, runs.similar_paths)
        result = lab.blend_payload(home, file)
        result["baseline"] = True
        for key in ["similar", "connect"]:
            entry = result[key]
            if entry and (not (entry.get("trace") or {}).get("holds") or entry.get("missing")):
                result[key] = None
                messages.append(
                    "Earlier "
                    + ("wording" if key == "similar" else "model")
                    + " results have changed inputs. Run again to refresh."
                )
        g, an, bn = lab._join_notes(home, file)
        marks = vault_blend.read_marks(lab.marks_path(home, a, b), a, b)
        ai, bi = {x: i for i, x in enumerate(an)}, {x: i for i, x in enumerate(bn)}
        result["decisions"] = [
            dict(a=ai[x], b=bi[y], mark=m)
            for (x, y), m in marks.items()
            if x in ai and y in bi and m != "unmarked"
        ]
        for side, keys in (("a", an), ("b", bn)):
            for n, key in zip(result[side]["nodes"], keys):
                if key.startswith("note:"):
                    n["file"] = key[5:]
        # A marks file created AFTER a run was absent from that run's inputs.
        mark_path = lab.marks_path(home, a, b)
        for key, runfile in [("graph", file), ("connect", (result.get("connect") or {}).get("file"))]:
            if not runfile:
                continue
            snap = home / "out" / (runfile + ".decisions")
            current = digest(mark_path.read_bytes()) if mark_path.exists() else "empty"
            if (key == "graph" and kind == "compare") or (key == "connect" and kind == "connect"):
                atomic(snap, current)
            elif snap.exists() and snap.read_text() != current:
                if key == "graph":
                    result["stale_join"] = True
                else:
                    result["connect"] = None
        result["stale"] = result["stale_join"] or not (result["graph_trace"] or {}).get("holds")
        if result["stale"]:
            for side in ("a", "b"):
                for node in result[side]["nodes"]:
                    for k in ("t", "x", "sec", "fm"):
                        node.pop(k, None)
        result["messages"] = messages + result["problems"]
        save(self.recent, [data["a"], data["b"]])
        return result

    def verify_inputs(self, home, file, a, b):
        for root in (a, b):
            if root.is_symlink() or any(
                v.is_symlink()
                for v in root.rglob("*")
                if not any(k.startswith(".") for k in v.relative_to(root).parts)
            ):
                raise ValueError("A linked folder changed. Import a copy without symbolic links.")
        snapshot = home / "out" / (file + ".decisions")
        marks = lab.marks_path(home, a, b)
        value = digest(marks.read_bytes()) if marks.exists() else "empty"
        if (
            not lab.PAIR.fullmatch(file)
            or not snapshot.is_file()
            or snapshot.read_text() != value
            or not (lab._trace_state(home, "out/" + file) or {}).get("holds")
        ):
            raise ValueError("The inputs changed. Refresh this comparison first.")

    def act_pair(self, data, action):
        home, ra, rb = self.pair(data)
        file = data["file"]
        self.verify_inputs(home, file, ra, rb)
        g, x, y = lab._pair_of(home, file, data["i"], data["j"])
        if (g["a"]["root"], g["b"]["root"]) != (str(ra), str(rb)):
            raise ValueError("Reopen this comparison.")
        if action == "mark":
            m = data["mark"]
            if m not in lab.MARKS:
                raise ValueError("Choose a valid relationship.")
            p = lab.marks_path(home, ra, rb)
            if m == "same" and any(
                k == "same" and (u == x or v == y) and (u, v) != (x, y)
                for (u, v), k in vault_blend.read_marks(p, ra, rb).items()
            ):
                raise ValueError(
                    "One of these notes already has a confirmed match. Clear that match first."
                )
            lab._append(
                p,
                dict(when=now(), by=status.RUNNER, run=file, mark=m, pair=[[str(ra), x], [str(rb), y]]),
            )
            return {"ok": True}
        cards = read(self.pins, [])
        identity = sorted([[data["a"], x], [data["b"], y]])
        if any(v["identity"] == identity for v in cards):
            return cards
        record = lab.set_kept(
            home, file, data["i"], data["j"], data["list"], data.get("score", ""), "yes"
        )
        a, b = g["a"]["nodes"][x], g["b"]["nodes"][y]
        card = dict(
            id=uid(),
            identity=identity,
            brains=[data["a"], data["b"]],
            date=now(),
            join=file,
            source=record,
            titles=[n.get("title_field") or n["label"] for n in (a, b)],
            kind=data["list"],
            why=clean(data["why"], 2000),
            note="",
        )
        save(self.pins, [card] + cards)
        return [card] + cards

    def action(self, op, data, picker):
        if op == "analyze":
            if not self.scan.acquire(blocking=False):
                raise ValueError("A comparison is already running.")
            try:
                return self.analyze(data)
            finally:
                self.scan.release()
        with self.lock:
            if op == "methods":
                import lenses

                home, a, b = self.pair(data)
                focus = data.get("focus")
                hops = data.get("hops", 2)
                strip_links = data.get("strip_links", True)

                def verify():
                    self.verify_inputs(home, data["file"], a, b)

                verify()
                try:
                    result = lenses.study(
                        home,
                        data["file"],
                        a,
                        b,
                        ENGINE,
                        focus=focus,
                        hops=hops,
                        strip_links=strip_links,
                    )
                except SystemExit as e:
                    raise ValueError("Cannot read this map. Refresh first.") from e
                verify()
                return result
            if op == "state":
                return self.state()
            if op == "create":
                return self.create(data["name"], data["notes"])
            if op == "mentions":
                return self.mentions(data["id"])
            if op == "add-mentions":
                return self.mentions(data["id"], data["indices"], data["revision"])
            if op == "map":
                return self.map_view(data["id"])
            if op == "notes":
                return self.list_notes(data["id"])
            if op in ("note", "edit-note"):
                return self.note(data, op == "edit-note")
            if op == "archive":
                rows = read(self.library, [])
                item = next((v for v in rows if v["id"] == data["id"]), None)
                if not item:
                    raise ValueError("Map unavailable.")
                if type(data["hide"]) != bool:
                    raise ValueError("Choose archive or restore.")
                item["archived"] = data["hide"]
                save(self.library, rows)
                return self.state()
            if op == "rename":
                rows = read(self.library, [])
                name = clean(data["name"], 120).strip()
                if not name:
                    raise ValueError("A name is required.")
                for r in rows:
                    if r["id"] == data["id"]:
                        r["name"] = name
                save(self.library, rows)
                return self.state()
            if op == "example":
                maps = read(self.library, [])
                sample = [b for b in maps if b["kind"] == "example"]
                if any(b.get("archived") for b in sample):
                    for b in sample:
                        b["archived"] = False
                    save(self.library, maps)
                for name, notes in EXAMPLES[len(sample) :]:
                    sample.append(
                        self.create(name, [dict(title=k, body=v) for k, v in notes.items()], "example")
                    )
                return sample
            if op in ("mark", "keep"):
                if self.scan.locked():
                    raise ValueError("Wait until the comparison finishes.")
                return self.act_pair(data, op)
            if op in ("forecast", "outcome"):
                ident = data["id"]
                history = read(self.forecasts, [])
                item = next((v for v in history if v["id"] == ident), None)
                day = dt.date.today()
                if op == "forecast":
                    if item:
                        raise ValueError("A forecast already exists for this idea.")
                    card = next((r for r in read(self.pins, []) if r["id"] == ident), None)
                    if not card or not card["note"].strip():
                        raise ValueError("Save a plan with a specific first step first.")
                    p = data.get("percent")
                    if type(p) != int or not 0 <= p <= 100:
                        raise ValueError("Give a whole percentage from 0 to 100.")
                    history.append(
                        dict(
                            id=ident,
                            event="first-step-14d/v1",
                            plan=card["note"],
                            percent=p,
                            at=now(),
                            date=day.isoformat(),
                            due=(day + dt.timedelta(days=14)).isoformat(),
                            outcome=None,
                            example=any(self.get(b)["kind"] == "example" for b in card["brains"]),
                        )
                    )
                else:
                    if not item or item["outcome"] is not None:
                        raise ValueError("No open forecast for this idea.")
                    answer = data["outcome"]
                    if answer not in ("yes", "no", "unknown"):
                        raise ValueError("Choose an outcome.")
                    if answer == "no" and day.isoformat() <= item["due"]:
                        raise ValueError("Leave this open until the end of the due date.")
                    item.update(outcome=answer, resolved=now())
                save(self.forecasts, history)
                return self.state()
            if op in ("annotate", "unkeep"):
                cards = read(self.pins, [])
                card = next((c for c in cards if c["id"] == data["id"]), None)
                if card is None:
                    raise ValueError("The pair was already removed.")
                if op == "annotate":
                    card["note"] = clean(data["note"])
                else:
                    if any(
                        v["id"] == card["id"] and v["outcome"] is None for v in read(self.forecasts, [])
                    ):
                        raise ValueError(
                            "Record the outcome or mark it unknown before removing this idea."
                        )
                    home, a, b = self.pair(dict(zip(("a", "b"), card["brains"])))
                    pair = dict(card["identity"])
                    lab._append(
                        lab.kept_path(home, a, b),
                        dict(
                            kept=False,
                            by=status.RUNNER,
                            when=now(),
                            join=card["join"],
                            pair=[[str(root), pair[key]] for root, key in zip((a, b), card["brains"])],
                        ),
                    )
                    save(self.root / "unsaved" / f"{card['id']}.json", card)
                    cards.remove(card)
                save(self.pins, cards)
                return cards
            if op == "new-question":
                ref = data.get("source", "")
                if ref and not any(r["id"] == ref for r in read(self.pins, [])):
                    raise ValueError("Select an existing saved pair.")
                return self.research.create(data["project"], data.get("lead", ""), ref)
            if op == "get-question":
                return self.research.get(data["id"])
            if op == "save-question":
                return self.research.update(data)
            if op == "export":
                return self.research.export(data)
            if op == "literature":
                return self.research.import_counts(data)
        raise ValueError("Unknown workspace action.")
