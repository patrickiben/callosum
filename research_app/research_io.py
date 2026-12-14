"""Research knowledge-graph I/O: BibTeX, RIS, GraphML, JSON-LD, CSV, and LaTeX booktabs exports.

Pure Python standard library. Fails loud on malformed input or unsafe XML constructs (DTD/ENTITY).
"""

import csv
import io
import json
import re
import unicodedata
import xml.etree.ElementTree as ET

import graph_diagnostics as gd
import lab
import vault_blend

XML_UNSAFE_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.I)
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _is_escaped(text, pos):
    """Return True iff text[pos] is preceded by an odd number of backslashes."""
    bs = 0
    k = pos - 1
    while k >= 0 and text[k] == "\\":
        bs += 1
        k -= 1
    return (bs % 2) == 1

_LATEX_ESC = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_LATEX_ESC_RE = re.compile("|".join(re.escape(k) for k in _LATEX_ESC))


def latex_escape(val):
    """Escape arbitrary plain text for safe inclusion inside a LaTeX tabular cell."""
    s = " ".join(str(val if val is not None else "—").split())
    return _LATEX_ESC_RE.sub(lambda m: _LATEX_ESC[m.group(0)], s)


def format_latex_table(caption, label, headers, align, rows, note=""):
    """Build a standalone, publication-ready booktabs LaTeX table environment."""
    if len(headers) != len(align):
        raise ValueError("LaTeX table header count must match column alignment specification.")
    lines = [
        "% Requires \\usepackage{booktabs}",
        "\\begin{table}[htbp]",
        "  \\centering",
        f"  \\caption{{{latex_escape(caption)}}}",
        f"  \\label{{{re.sub(r'[^A-Za-z0-9_:-]', '', str(label or 'tab:callosum'))}}}",
        f"  \\begin{{tabular}}{{{align}}}",
        "    \\toprule",
        "    " + " & ".join(latex_escape(h) for h in headers) + r" \\",
        "    \\midrule",
    ]
    for r in rows:
        lines.append("    " + " & ".join(latex_escape(c) for c in r) + r" \\")
    lines.append("    \\bottomrule")
    lines.append("  \\end{tabular}")
    if note:
        lines.append(f"  \\par\\smallskip\\footnotesize\\emph{{Note.}} {latex_escape(note)}")
    lines.append("\\end{table}")
    return "\n".join(lines) + "\n"


def _clean_title(text, fallback="Untitled"):
    t = unicodedata.normalize("NFC", " ".join(str(text or "").split()))
    t = re.sub(r'[\\/\[\]#|:*?"<>]', " ", t)
    t = " ".join(t.split()).lstrip(".")
    if not t:
        t = fallback
    t = t[:110].strip()
    while len(t.encode("utf-8")) > 200:
        t = t[:-1].strip()
    return t or fallback


def _unique_title(desired, used):
    base = _clean_title(desired)
    cand = base
    n = 2
    while cand.casefold() in used:
        suffix = f" ({n})"
        cand = base[: 110 - len(suffix)].strip() + suffix
        n += 1
    used.add(cand.casefold())
    return cand


def _yaml_escape(val):
    s = " ".join(str(val or "").splitlines()).strip()
    if not s:
        return '""'
    if re.search(r'[:#"\'\[\]{},&*!?|><%@`]', s) or s.lower() in ("true", "false", "null", "yes", "no"):
        return json.dumps(s, ensure_ascii=False)
    return s


def _build_md(frontmatter, body_lines, links):
    parts = []
    if frontmatter:
        fm = ["---"]
        for k, v in frontmatter.items():
            if v is None or v == "":
                continue
            key = re.sub(r"[^A-Za-z0-9_-]", "_", str(k)).strip("_")
            if not key:
                continue
            if isinstance(v, list):
                items = [str(x).strip() for x in v if str(x).strip()]
                if items:
                    fm.append(f"{key}: [{', '.join(_yaml_escape(x) for x in items)}]")
            else:
                fm.append(f"{key}: {_yaml_escape(v)}")
        if len(fm) > 1:
            fm.append("---")
            parts.append("\n".join(fm))
    body = "\n\n".join(line.strip() for line in body_lines if str(line or "").strip())
    if body:
        parts.append(body)
    seen = set()
    link_lines = []
    for target in links:
        t = str(target or "").strip()
        if not t or t.casefold() in seen:
            continue
        seen.add(t.casefold())
        link_lines.append(f"[[{t}]]")
    if link_lines:
        parts.append("\n".join(link_lines))
    return "\n\n".join(parts) + ("\n" if parts else "")


def _strip_tex(s):
    s = re.sub(r"\\[a-zA-Z]+\s*\{([^{}]*)\}", r"\1", str(s or ""))
    s = re.sub(r"[{}]", "", s)
    return " ".join(s.split())


def _records_to_literature_notes(records, source_label, link_authors=True, link_venues=True, link_keywords=True):
    """Materialize structured publication records into Markdown notes + entity hubs."""
    used = set()
    notes = {}
    hub_nodes = {}

    def ensure_hub(kind_label, raw_name):
        clean = _clean_title(raw_name)
        canon = (kind_label, clean.casefold())
        if canon not in hub_nodes:
            t = _unique_title(clean, used)
            hub_nodes[canon] = t
            notes[t] = dict(
                fm={"type": kind_label, "source": source_label},
                body=[f"{kind_label.title()} entity node extracted from {source_label}."],
                links=[],
            )
        return hub_nodes[canon]

    for rec in records:
        title = _unique_title(rec.get("title") or rec.get("citekey") or "Untitled Record", used)
        fm = {"type": "publication", "entry_type": rec.get("entry_type", "article")}
        for k in ("citekey", "year", "venue", "doi", "url", "publisher"):
            if rec.get(k):
                fm[k] = rec[k]
        if rec.get("authors"):
            fm["authors"] = rec["authors"]
        if rec.get("keywords"):
            fm["keywords"] = rec["keywords"]

        body = []
        if rec.get("abstract"):
            body.append(rec["abstract"])
        else:
            bits = [
                ", ".join(rec.get("authors", [])[:4]),
                rec.get("year"),
                rec.get("venue"),
            ]
            summary = " · ".join(b for b in bits if b)
            if summary:
                body.append(summary)

        links = []
        if link_authors:
            for a in rec.get("authors", []):
                if a and a.lower() != "others":
                    links.append(ensure_hub("author", a))
        if link_venues and rec.get("venue"):
            links.append(ensure_hub("venue", rec["venue"]))
        if link_keywords:
            for kw in rec.get("keywords", []):
                if len(kw) >= 2:
                    links.append(ensure_hub("keyword", kw))
        for cit in rec.get("cites", []):
            if cit:
                links.append(_clean_title(cit))
        notes[title] = dict(fm=fm, body=body, links=links)

    out = [dict(title=t, body=_build_md(spec["fm"], spec["body"], spec["links"])) for t, spec in notes.items()]
    return dict(notes=out, entries=len(records), hubs=len(hub_nodes))


def parse_bibtex(text, link_authors=True, link_venues=True, link_keywords=True):
    """Parse BibTeX entries into a knowledge graph of papers and optional author/venue/keyword hubs."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("BibTeX input is empty.")
    entries = []
    i = 0
    n = len(text)
    while i < n:
        at = text.find("@", i)
        if at < 0:
            break
        m = re.match(r"@([A-Za-z]+)\s*([{(])", text[at:])
        if not m:
            i = at + 1
            continue
        etype = m.group(1).lower()
        opener = m.group(2)
        closer = "}" if opener == "{" else ")"
        pos = at + m.end()
        if etype in ("comment", "preamble", "string"):
            depth = 1
            in_quote = False
            while pos < n and depth > 0:
                ch = text[pos]
                if ch == '"' and not _is_escaped(text, pos):
                    in_quote = not in_quote
                elif not in_quote:
                    if ch == opener:
                        depth += 1
                    elif ch == closer:
                        depth -= 1
                pos += 1
            if depth != 0:
                raise ValueError(f"Unclosed BibTeX @{etype} block near character {at}.")
            i = pos
            continue
        comma = text.find(",", pos)
        if comma < 0:
            raise ValueError(f"Malformed BibTeX entry near character {at}.")
        citekey = text[pos:comma].strip()
        if not citekey or any(c in citekey for c in "{}\n\r"):
            raise ValueError(f"Malformed BibTeX citation key near character {at}.")
        pos = comma + 1
        fields = {}
        while pos < n:
            while pos < n and text[pos] in " \t\r\n,":
                pos += 1
            if pos >= n:
                raise ValueError(f"Unclosed BibTeX entry @{etype}{{{citekey}}}.")
            if text[pos] == closer:
                pos += 1
                break
            fm = re.match(r"([A-Za-z0-9_.:-]+)\s*=\s*", text[pos:])
            if not fm:
                snippet = text[pos : pos + 24].strip()
                raise ValueError(f"Malformed BibTeX field near '{snippet}' in entry {citekey}.")
            fkey = fm.group(1).lower()
            pos += fm.end()
            val_parts = []
            while pos < n:
                while pos < n and text[pos] in " \t\r\n":
                    pos += 1
                if pos >= n:
                    break
                ch = text[pos]
                if ch == "{":
                    depth = 1
                    start = pos + 1
                    pos += 1
                    while pos < n and depth > 0:
                        if text[pos] == "{" and not _is_escaped(text, pos):
                            depth += 1
                        elif text[pos] == "}" and not _is_escaped(text, pos):
                            depth -= 1
                        pos += 1
                    if depth != 0:
                        raise ValueError(f"Unbalanced braces in BibTeX entry {citekey}, field {fkey}.")
                    val_parts.append(text[start : pos - 1])
                elif ch == '"':
                    pos += 1
                    start = pos
                    depth = 0
                    while pos < n:
                        if text[pos] == "{" and not _is_escaped(text, pos):
                            depth += 1
                        elif text[pos] == "}" and not _is_escaped(text, pos):
                            depth = max(0, depth - 1)
                        elif text[pos] == '"' and depth == 0 and not _is_escaped(text, pos):
                            break
                        pos += 1
                    if pos >= n:
                        raise ValueError(f"Unclosed quote in BibTeX entry {citekey}, field {fkey}.")
                    val_parts.append(text[start:pos])
                    pos += 1
                else:
                    bm = re.match(r"[^,}\)\s#]+", text[pos:])
                    if not bm:
                        break
                    val_parts.append(bm.group(0))
                    pos += bm.end()
                while pos < n and text[pos] in " \t\r\n":
                    pos += 1
                if pos < n and text[pos] == "#":
                    pos += 1
                    continue
                break
            fields[fkey] = _strip_tex(" ".join(val_parts))
        entries.append((etype, citekey, fields))
        i = pos

    if not entries:
        raise ValueError("No BibTeX entries found. Expecting @article{...} or similar blocks.")

    records = []
    for etype, citekey, f in entries:
        authors = [
            a.strip()
            for a in re.split(r"\s+and\s+", f.get("author", ""), flags=re.I)
            if a.strip()
        ]
        keywords = [
            kw.strip()
            for kw in re.split(r"[;,]", f.get("keywords", ""))
            if kw.strip()
        ]
        records.append(
            dict(
                entry_type=etype,
                citekey=citekey,
                title=f.get("title") or citekey,
                authors=authors,
                year=f.get("year", ""),
                venue=f.get("journal") or f.get("booktitle") or "",
                doi=f.get("doi", ""),
                url=f.get("url", ""),
                publisher=f.get("publisher", ""),
                keywords=keywords,
                abstract=f.get("abstract", ""),
            )
        )
    return _records_to_literature_notes(records, "BibTeX", link_authors, link_venues, link_keywords)


def parse_ris(text, link_authors=True, link_venues=True, link_keywords=True):
    """Parse RIS bibliographic exports (TY .. ER blocks) into a literature knowledge graph."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("RIS input is empty.")
    cleaned = text.lstrip("\ufeff")
    if not re.search(r"(?m)^TY\s+-\s+", cleaned):
        raise ValueError("No RIS records found. Expecting lines starting with 'TY  - '.")
    records = []
    cur = None
    last_tag = None
    for raw_line in cleaned.splitlines():
        line = raw_line.rstrip()
        if not line.strip():
            continue
        m = re.match(r"^([A-Z0-9]{2})\s+-\s?(.*)$", line)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            if tag == "TY":
                if cur is not None:
                    records.append(cur)
                cur = {"TY": [val]}
                last_tag = "TY"
            elif tag == "ER":
                if cur is not None:
                    records.append(cur)
                cur = None
                last_tag = None
            elif cur is not None:
                cur.setdefault(tag, []).append(val)
                last_tag = tag
        elif cur is not None and last_tag in ("AB", "N2", "TI", "T1"):
            cur[last_tag][-1] = (cur[last_tag][-1] + " " + line.strip()).strip()
    if cur is not None:
        records.append(cur)
    if not records:
        raise ValueError("No non-empty RIS records found.")

    parsed = []
    for idx, r in enumerate(records, 1):
        first = lambda tags: next((r[t][0] for t in tags if r.get(t) and r[t][0]), "")
        all_vals = lambda tags: [v for t in tags for v in r.get(t, []) if v]
        year_raw = first(["PY", "Y1", "DA"])
        ym = re.search(r"\b(1[89]\d{2}|20\d{2})\b", year_raw)
        kws = []
        for raw_kw in all_vals(["KW"]):
            for piece in re.split(r"[;,]", raw_kw):
                if piece.strip():
                    kws.append(piece.strip())
        parsed.append(
            dict(
                entry_type=first(["TY"]).lower() or "jour",
                citekey=first(["ID", "AN"]) or f"ris_{idx}",
                title=first(["TI", "T1", "CT"]) or f"RIS Record {idx}",
                authors=all_vals(["AU", "A1", "A2"]),
                year=ym.group(1) if ym else year_raw[:4],
                venue=first(["JO", "JF", "T2", "JA", "BT"]),
                doi=first(["DO"]),
                url=first(["UR", "L1"]),
                publisher=first(["PB"]),
                keywords=kws,
                abstract=" ".join(all_vals(["AB", "N2"])),
            )
        )
    return _records_to_literature_notes(parsed, "RIS", link_authors, link_venues, link_keywords)


def parse_graphml(text):
    """Parse GraphML XML safely (rejecting DOCTYPE/ENTITY) into notes and directed wikilinks."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("GraphML input is empty.")
    if XML_UNSAFE_RE.search(text):
        raise ValueError("XML DOCTYPE/ENTITY declarations are not allowed.")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid GraphML XML: {exc}") from None

    def tag_local(el):
        return el.tag.rsplit("}", 1)[-1]

    keys = {}
    for el in root.iter():
        if tag_local(el) == "key":
            kid = el.attrib.get("id")
            if kid:
                keys[kid] = el.attrib.get("attr.name") or kid

    graph_el = next((el for el in root.iter() if tag_local(el) == "graph"), None)
    if graph_el is None:
        raise ValueError("No <graph> element found in GraphML file.")

    used = set()
    id_to_title = {}
    node_meta = {}
    for el in graph_el:
        if tag_local(el) != "node":
            continue
        nid = el.attrib.get("id")
        if not nid:
            raise ValueError("A GraphML <node> is missing its id attribute.")
        attrs = {}
        for child in el:
            if tag_local(child) == "data":
                kname = keys.get(child.attrib.get("key", ""), child.attrib.get("key", "attr"))
                attrs[kname] = (child.text or "").strip()
        raw_label = attrs.get("label") or attrs.get("title") or attrs.get("name") or nid
        title = _unique_title(raw_label, used)
        id_to_title[nid] = title
        node_meta[nid] = dict(title=title, attrs=attrs, links=[])

    if not id_to_title:
        raise ValueError("GraphML file contains no <node> elements.")

    default_directed = graph_el.attrib.get("edgedefault", "directed").strip().lower() != "undirected"
    edge_count = 0
    for el in graph_el:
        if tag_local(el) != "edge":
            continue
        src = el.attrib.get("source")
        dst = el.attrib.get("target")
        if src not in id_to_title or dst not in id_to_title:
            raise ValueError(f"GraphML edge references unknown node ({src} -> {dst}).")
        if src == dst:
            continue
        dir_attr = el.attrib.get("directed")
        is_dir = default_directed if dir_attr is None else (dir_attr.strip().lower() != "false")
        node_meta[src]["links"].append(id_to_title[dst])
        edge_count += 1
        if not is_dir:
            node_meta[dst]["links"].append(id_to_title[src])
            edge_count += 1

    notes = []
    for nid, spec in node_meta.items():
        attrs = dict(spec["attrs"])
        desc = attrs.pop("description", "") or attrs.pop("note", "") or attrs.pop("text", "")
        fm = {"graphml_id": nid}
        for k, v in attrs.items():
            if k.lower() not in ("label", "title", "name") and v:
                fm[k] = v
        notes.append(dict(title=spec["title"], body=_build_md(fm, [desc] if desc else [], spec["links"])))
    return dict(notes=notes, nodes=len(notes), edges=edge_count)


def parse_jsonld(text):
    """Parse JSON-LD (@graph or node object/array) into notes and directed links."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("JSON-LD input is empty.")
    try:
        doc = json.loads(text)
    except ValueError as exc:
        raise ValueError(f"Invalid JSON-LD: {exc}") from None
    if isinstance(doc, dict) and isinstance(doc.get("@graph"), list):
        items = doc["@graph"]
    elif isinstance(doc, list):
        items = doc
    elif isinstance(doc, dict):
        items = [doc]
    else:
        raise ValueError("JSON-LD must be an object, array, or contain a @graph array.")
    items = [x for x in items if isinstance(x, dict)]
    if not items:
        raise ValueError("No node objects found in JSON-LD input.")

    used = set()
    id_to_title = {}
    records_list = []
    for pos, obj in enumerate(items):
        oid = str(obj.get("@id") or obj.get("id") or f"node_{pos + 1}")
        raw_name = (
            obj.get("name")
            or obj.get("title")
            or obj.get("rdfs:label")
            or obj.get("label")
            or oid.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        )
        if isinstance(raw_name, dict):
            raw_name = raw_name.get("@value") or oid
        elif isinstance(raw_name, list) and raw_name:
            raw_name = raw_name[0]
        title = _unique_title(raw_name, used)
        id_to_title[oid] = title
        records_list.append((oid, title, obj))

    notes = []
    edge_count = 0
    for oid, title, obj in records_list:
        fm = {"jsonld_id": oid}
        if "@type" in obj:
            tval = obj["@type"]
            fm["type"] = ", ".join(tval) if isinstance(tval, list) else str(tval)
        body = []
        links = []

        def collect_ref(val):
            nonlocal edge_count
            if isinstance(val, dict) and "@id" in val:
                ref = str(val["@id"])
                if ref in id_to_title and id_to_title[ref] != title:
                    links.append(id_to_title[ref])
                    edge_count += 1
                    return True
            if isinstance(val, str) and val in id_to_title and id_to_title[val] != title:
                links.append(id_to_title[val])
                edge_count += 1
                return True
            return False

        for k, v in obj.items():
            if k in ("@context", "@id", "id", "@type", "name", "title", "rdfs:label", "label"):
                continue
            if k in ("description", "abstract", "note", "text") and isinstance(v, str):
                body.append(v)
                continue
            if isinstance(v, list):
                scalars = []
                for elem in v:
                    if not collect_ref(elem) and isinstance(elem, (str, int, float, bool)):
                        scalars.append(str(elem))
                if scalars:
                    fm[k] = scalars
            elif not collect_ref(v) and isinstance(v, (str, int, float, bool)):
                fm[k] = str(v)
        notes.append(dict(title=title, body=_build_md(fm, body, links)))
    return dict(notes=notes, nodes=len(notes), edges=edge_count)


def parse_edgelist_csv(text):
    """Parse a CSV or TSV edge list (source,target[,weight,note]) or node table (title,links,body)."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("CSV/TSV input is empty.")
    cleaned = text.lstrip("\ufeff").strip()
    first_line = cleaned.splitlines()[0]
    dialect = csv.excel_tab if "\t" in first_line else csv.excel
    rows = list(csv.reader(io.StringIO(cleaned), dialect=dialect))
    if len(rows) < 2:
        raise ValueError("CSV/TSV requires a header row and at least one data row.")
    header = [c.strip().lower() for c in rows[0]]

    def col_idx(candidates):
        for c in candidates:
            if c in header:
                return header.index(c)
        return -1

    src_i = col_idx(["source", "from", "u", "citing", "head"])
    dst_i = col_idx(["target", "to", "v", "cited", "tail"])
    title_i = col_idx(["title", "node", "name", "label", "topic"])
    links_i = col_idx(["links", "neighbors", "targets", "cites"])
    body_i = col_idx(["body", "note", "abstract", "description", "text"])

    used = set()
    canon_to_title = {}
    node_map = {}

    def ensure_node(raw):
        clean = _clean_title(raw)
        ck = clean.casefold()
        if ck not in canon_to_title:
            t = _unique_title(clean, used)
            canon_to_title[ck] = t
            node_map[t] = dict(body=[], links=[])
        return canon_to_title[ck]

    edge_count = 0
    if src_i >= 0 and dst_i >= 0:
        for r in rows[1:]:
            if max(src_i, dst_i) >= len(r):
                continue
            s_raw, d_raw = r[src_i].strip(), r[dst_i].strip()
            if not s_raw or not d_raw:
                continue
            u = ensure_node(s_raw)
            v = ensure_node(d_raw)
            if u != v:
                node_map[u]["links"].append(v)
                edge_count += 1
            if body_i >= 0 and body_i < len(r) and r[body_i].strip():
                node_map[u]["body"].append(r[body_i].strip())
    elif title_i >= 0:
        for r in rows[1:]:
            if title_i >= len(r) or not r[title_i].strip():
                continue
            u = ensure_node(r[title_i].strip())
            if body_i >= 0 and body_i < len(r) and r[body_i].strip():
                node_map[u]["body"].append(r[body_i].strip())
            if links_i >= 0 and links_i < len(r) and r[links_i].strip():
                for target in re.split(r"[;|,]", r[links_i]):
                    if target.strip():
                        v = ensure_node(target.strip())
                        if u != v:
                            node_map[u]["links"].append(v)
                            edge_count += 1
    else:
        raise ValueError("CSV/TSV header must contain either (source, target) or (title[, links, body]).")

    if not node_map:
        raise ValueError("No valid nodes or edges found in CSV/TSV.")
    notes = [
        dict(title=t, body=_build_md({}, list(dict.fromkeys(spec["body"]))[:5], spec["links"]))
        for t, spec in node_map.items()
    ]
    return dict(notes=notes, nodes=len(notes), edges=edge_count)


def export_vault(root, name, engine, fmt):
    """Export a single vault as GraphML, JSON-LD, BibTeX, CSV, or LaTeX centrality table."""
    diag = gd.analyze_vault(root, engine)
    cb = vault_blend.load_reader(engine)
    nodes, edges, _ = cb.build_vault(str(root))
    note_keys = sorted(k for k, v in nodes.items() if v["kind"] == "note")
    facts = lab.note_facts(root, nodes)
    _, raw_fm = gd._scan_raw_notes(root, note_keys)
    idx = {k: i for i, k in enumerate(note_keys)}
    row_by_file = {r["file"]: r for r in diag["nodes"]}
    dir_edges = sorted(
        {(idx[u], idx[v]) for u, v, kind in edges if kind == "links_to" and u in idx and v in idx and u != v}
    )

    if fmt == "graphml":
        g_root = ET.Element("graphml", xmlns="http://graphml.graphdrawing.org/xmlns")
        key_defs = [
            ("d_label", "node", "label", "string"),
            ("d_file", "node", "file", "string"),
            ("d_sha", "node", "sha256", "string"),
            ("d_in", "node", "in_degree", "int"),
            ("d_out", "node", "out_degree", "int"),
            ("d_pr", "node", "pagerank", "double"),
            ("d_btw", "node", "betweenness_undir", "double"),
            ("d_dbtw", "node", "betweenness_dir", "double"),
            ("d_clu", "node", "clustering", "double"),
            ("d_ap", "node", "is_articulation", "boolean"),
        ]
        for kid, for_t, aname, atype in key_defs:
            ET.SubElement(g_root, "key", {"id": kid, "for": for_t, "attr.name": aname, "attr.type": atype})
        g_el = ET.SubElement(g_root, "graph", {"id": _clean_title(name, "Callosum"), "edgedefault": "directed"})
        for i, k in enumerate(note_keys):
            rel = k[5:]
            row = row_by_file[rel]
            nel = ET.SubElement(g_el, "node", {"id": f"n{i}"})
            vals = [
                ("d_label", row["title"]),
                ("d_file", rel),
                ("d_sha", row["sha256"]),
                ("d_in", str(row["in_deg"])),
                ("d_out", str(row["out_deg"])),
                ("d_pr", f"{row['pagerank']:.10f}"),
                ("d_btw", "" if row["betweenness"] is None else f"{row['betweenness']:.10f}"),
                ("d_dbtw", "" if row["directed_betweenness"] is None else f"{row['directed_betweenness']:.10f}"),
                ("d_clu", f"{row['clustering']:.10f}"),
                ("d_ap", "true" if row["is_articulation"] else "false"),
            ]
            for dk, dv in vals:
                if dv != "":
                    d = ET.SubElement(nel, "data", {"key": dk})
                    d.text = _XML_CTRL_RE.sub("", dv)
        for ei, (u, v) in enumerate(dir_edges):
            ET.SubElement(g_el, "edge", {"id": f"e{ei}", "source": f"n{u}", "target": f"n{v}"})
        ET.indent(g_root, space="  ")
        return dict(
            filename=f"{_clean_title(name, 'vault')}.graphml",
            mime="application/xml",
            content='<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(g_root, encoding="unicode") + "\n",
        )

    if fmt == "jsonld":
        graph_items = []
        out_map = {i: [] for i in range(len(note_keys))}
        for u, v in dir_edges:
            out_map[u].append(f"urn:callosum:node:{v}")
        for i, k in enumerate(note_keys):
            rel = k[5:]
            row = row_by_file[rel]
            fact = facts.get(k, {})
            item = {
                "@id": f"urn:callosum:node:{i}",
                "@type": "Topic",
                "name": row["title"],
                "file": rel,
                "sha256": row["sha256"],
                "inDegree": row["in_deg"],
                "outDegree": row["out_deg"],
                "pagerank": round(row["pagerank"], 10),
                "clustering": round(row["clustering"], 10),
                "isArticulationPoint": row["is_articulation"],
            }
            if row["betweenness"] is not None:
                item["betweennessUndirected"] = round(row["betweenness"], 10)
                item["betweennessDirected"] = round(row["directed_betweenness"], 10)
            if fact.get("x"):
                item["description"] = fact["x"]
            if raw_fm.get(k):
                item["frontmatter"] = raw_fm[k]
            if out_map[i]:
                item["linksTo"] = [{"@id": target} for target in out_map[i]]
            graph_items.append(item)
        doc = {
            "@context": {
                "schema": "https://schema.org/",
                "name": "schema:name",
                "description": "schema:description",
                "linksTo": {"@id": "https://callosum.local/ns#linksTo", "@type": "@id"},
            },
            "name": name,
            "fingerprint": diag["fingerprint"],
            "summary": diag["summary"],
            "@graph": graph_items,
        }
        return dict(
            filename=f"{_clean_title(name, 'vault')}.jsonld",
            mime="application/ld+json",
            content=json.dumps(doc, indent=2, ensure_ascii=False) + "\n",
        )

    if fmt == "csv_nodes":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(
            [
                "title",
                "file",
                "sha256",
                "in_degree",
                "out_degree",
                "undirected_degree",
                "pagerank",
                "betweenness_undirected",
                "betweenness_directed",
                "clustering",
                "is_articulation",
                "unkeyed",
                "scc_size",
                "wcc_id",
            ]
        )
        for r in diag["nodes"]:
            w.writerow(
                [
                    r["title"],
                    r["file"],
                    r["sha256"],
                    r["in_deg"],
                    r["out_deg"],
                    r["undir_deg"],
                    f"{r['pagerank']:.10f}",
                    "" if r["betweenness"] is None else f"{r['betweenness']:.10f}",
                    "" if r["directed_betweenness"] is None else f"{r['directed_betweenness']:.10f}",
                    f"{r['clustering']:.10f}",
                    r["is_articulation"],
                    r["unkeyed"],
                    r["scc_size"],
                    r["wcc_id"],
                ]
            )
        return dict(
            filename=f"{_clean_title(name, 'vault')}-nodes.csv",
            mime="text/csv",
            content=buf.getvalue(),
        )

    if fmt == "csv_edges":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["source", "target", "source_file", "target_file"])
        titles = [facts.get(k, {}).get("t") or nodes[k].get("title_field") or nodes[k]["label"] for k in note_keys]
        for u, v in dir_edges:
            w.writerow([titles[u], titles[v], note_keys[u][5:], note_keys[v][5:]])
        return dict(
            filename=f"{_clean_title(name, 'vault')}-edges.csv",
            mime="text/csv",
            content=buf.getvalue(),
        )

    if fmt == "bibtex":
        def bib_safe(val):
            return " ".join(str(val or "").replace("{", "(").replace("}", ")").split())

        blocks = []
        used_keys = set()
        for i, k in enumerate(note_keys):
            fact = facts.get(k, {})
            fm = raw_fm.get(k) or {}
            title = fact.get("t") or nodes[k].get("title_field") or nodes[k]["label"]
            etype = re.sub(r"[^a-z]", "", str(fm.get("entry_type", "misc")).lower()) or "misc"
            base_ck = (
                re.sub(r"[^A-Za-z0-9_-]", "", str(fm.get("citekey", "")))
                or re.sub(r"[^A-Za-z0-9]+", "_", title).strip("_")[:32]
                or f"node_{i + 1}"
            )
            ck = base_ck
            n_idx = 2
            while ck.lower() in used_keys:
                ck = f"{base_ck}_{n_idx}"
                n_idx += 1
            used_keys.add(ck.lower())
            lines = [f"@{etype}{{{ck},", f"  title = {{{bib_safe(title)}}},"]
            for fk in ("author", "authors", "year", "journal", "venue", "booktitle", "doi", "url", "publisher", "keywords"):
                if fm.get(fk):
                    out_k = "author" if fk == "authors" else "journal" if fk == "venue" else fk
                    lines.append(f"  {out_k} = {{{bib_safe(fm[fk])}}},")
            if fact.get("x"):
                lines.append(f"  note = {{{bib_safe(fact['x'][:300])}}},")
            lines[-1] = lines[-1].rstrip(",")
            lines.append("}")
            blocks.append("\n".join(lines))
        return dict(
            filename=f"{_clean_title(name, 'vault')}.bib",
            mime="application/x-bibtex",
            content="\n\n".join(blocks) + "\n",
        )

    if fmt == "latex":
        s = diag["summary"]
        rows = [
            [
                r["title"],
                str(r["in_deg"]),
                str(r["out_deg"]),
                f"{r['pagerank']:.5f}",
                "—" if r["betweenness"] is None else f"{r['betweenness']:.5f}",
                f"{r['clustering']:.4f}",
                "yes" if r["is_articulation"] else "no",
            ]
            for r in diag["nodes"][:25]
        ]
        note = (
            f"|V| = {s['notes']}, |E_dir| = {s['directed_edges']}, |E_undir| = {s['undirected_edges']}, "
            f"reciprocity = {100 * s['reciprocity']:.1f}%, WCCs = {s['wcc_count']}, SCCs = {s['scc_count']} "
            f"({s['cycle_scc_count']} cyclic), triangles = {s['triangles']}, transitivity = {s['transitivity']:.4f}. "
            f"Tree SHA-256: {diag['fingerprint']['tree_sha256'][:16]}."
        )
        tex = format_latex_table(
            caption=f"Exact node centrality and cut diagnostics for {name} (top {len(rows)} by PageRank).",
            label=f"tab:diag-{_clean_title(name, 'vault').lower().replace(' ', '-')}",
            headers=["Node", "k_in", "k_out", "PageRank", "Betweenness", "Clustering", "Cut"],
            align="lrrrrrc",
            rows=rows,
            note=note,
        )
        return dict(
            filename=f"{_clean_title(name, 'vault')}-diagnostics.tex",
            mime="application/x-tex",
            content=tex,
        )

    raise ValueError(f"Unknown export format: {fmt}")
