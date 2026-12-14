'use strict';
const head = (tag, title, buttons = '') =>
  `<div class="between title"><div><div class="over">${esc(tag)}</div><h1>${esc(title)}</h1></div><div class="row">${buttons}</div></div>`;
const formEnd = (labelTxt, action, id = '') =>
  `<div class="row end pad">${btn('Cancel', 'close', '', 'plain')}${btn(labelTxt, action, 'tick', 'primary', id, 'data-submit')}</div>`;

let diagData = null,
  diagTab = 'centrality',
  diagTerm = '',
  diffData = null,
  diffPicks = ['', ''],
  importFmt = 'bibtex',
  importPreview = null;

function renderDiagCentralityTable() {
  const d = diagData;
  const q = diagTerm.trim().toLowerCase();
  const filtered = d.nodes.filter(
    (r) => !q || r.title.toLowerCase().includes(q) || r.file.toLowerCase().includes(q),
  );
  return `<div class="tablewrap" role="region" tabindex="0" aria-label="Exact node centrality table"><table>
      <thead><tr>
        <th>Node</th>
        <th class="num">k_in</th>
        <th class="num">k_out</th>
        <th class="num">PageRank</th>
        <th class="num">Undir. Btw</th>
        <th class="num">Dir. Btw</th>
        <th class="num">Clust.</th>
        <th>Flags</th>
        <th>SHA-256</th>
      </tr></thead>
      <tbody>
        ${filtered
          .slice(0, 200)
          .map((r) => {
            const flags = [
              r.is_articulation ? 'cut' : '',
              r.scc_size > 1 ? `SCC(${r.scc_size})` : '',
              r.unkeyed ? 'unkeyed' : '',
            ]
              .filter(Boolean)
              .join(' · ');
            return `<tr>
              <th>${esc(r.title)}<br><small class="mono">${esc(r.file)}</small></th>
              <td class="num">${r.in_deg}</td>
              <td class="num">${r.out_deg}</td>
              <td class="num">${fmt(r.pagerank, 5)}</td>
              <td class="num">${r.betweenness == null ? '—' : fmt(r.betweenness, 4)}</td>
              <td class="num">${r.directed_betweenness == null ? '—' : fmt(r.directed_betweenness, 4)}</td>
              <td class="num">${fmt(r.clustering, 3)}</td>
              <td class="mono">${esc(flags || '—')}</td>
              <td class="mono">${esc(r.sha256.slice(0, 10))}</td>
            </tr>`;
          })
          .join('')}
      </tbody>
    </table></div>
    ${filtered.length > 200 ? `<p class="smalltxt">Showing top 200 of ${filtered.length} matching vertices; export Nodes CSV for full precision.</p>` : ''}`;
}

function renderDiagModal() {
  if (!diagData) return;
  const d = diagData,
    s = d.summary,
    fp = d.fingerprint,
    pm = s.pagerank_meta;

  let body = '';
  if (diagTab === 'centrality') {
    body = `<input type="search" id="diagSearch" placeholder="Filter ${d.nodes.length} notes by title or path…" aria-label="Filter centrality rows" value="${esc(diagTerm)}">
      <div id="diagTableHost">${renderDiagCentralityTable()}</div>`;
  } else if (diagTab === 'cuts') {
    body = `<div class="two">
      <div class="miniStat">
        <strong>Articulation cut vertices (${d.articulation_points.length})</strong>
        <p class="smalltxt">Vertices whose removal strictly increases the number of connected components in the undirected skeleton.</p>
        ${
          d.articulation_points.length
            ? `<p class="mono" style="margin-top:8px">${d.articulation_points.map(esc).join(' · ')}</p>`
            : '<p class="smalltxt" style="margin-top:8px">None (every component is biconnected or trivial).</p>'
        }
      </div>
      <div class="miniStat">
        <strong>Bridge cut edges (${s.bridge_count})</strong>
        <p class="smalltxt">Undirected edges belonging to zero simple cycles (Tarjan lowlink &gt; discovery index).</p>
        ${
          d.bridges.length
            ? `<p class="mono" style="margin-top:8px">${d.bridges.map(([u, v]) => `${esc(u)} — ${esc(v)}`).join('<br>')}</p>`
            : '<p class="smalltxt" style="margin-top:8px">None.</p>'
        }
      </div>
    </div>
    <div class="miniStat">
      <strong>Directed cycle SCCs (${s.cycle_scc_count} non-trivial of ${s.scc_count} total SCCs)</strong>
      <p class="smalltxt">Strongly connected components with |SCC| ≥ 2 computed by iterative Tarjan DFS.</p>
      ${
        d.cycle_sccs.length
          ? d.cycle_sccs
              .map(
                (comp, idx) =>
                  `<p class="mono" style="margin-top:6px"><strong>SCC ${idx + 1} (${comp.length}):</strong> ${comp.map(esc).join(' ↔ ')}</p>`,
              )
              .join('')
          : '<p class="smalltxt" style="margin-top:8px">Graph is a directed acyclic graph (DAG) modulo self-loops.</p>'
      }
      ${d.self_loops.length ? `<p class="smalltxt mono" style="margin-top:6px">Self-loops (${d.self_loops.length}): ${d.self_loops.map(esc).join(', ')}</p>` : ''}
    </div>`;
  } else {
    body = `<div class="two">
      <div class="miniStat">
        <strong>Unresolved [[wikilink]] targets (${s.dead_link_targets} targets, ${s.dead_link_refs} references)</strong>
        ${
          d.dead_links.length
            ? `<div class="tablewrap"><table><thead><tr><th>Target</th><th class="num">Refs</th><th>Citing notes</th></tr></thead><tbody>${d.dead_links
                .slice(0, 40)
                .map(
                  (dl) =>
                    `<tr><th class="mono">[[${esc(dl.target)}]]</th><td class="num">${dl.count}</td><td>${esc(dl.sources.join(', '))}</td></tr>`,
                )
                .join('')}</tbody></table></div>`
            : '<p class="smalltxt" style="margin-top:6px">Zero broken internal wikilinks.</p>'
        }
      </div>
      <div class="miniStat">
        <strong>YAML frontmatter schema (${s.notes_with_frontmatter} of ${s.notes} notes) &amp; tags (${s.tag_count})</strong>
        ${
          d.frontmatter_keys.length
            ? `<p class="mono" style="margin-top:6px">${d.frontmatter_keys.map((fk) => `${esc(fk.key)} (${fk.count}/${s.notes})`).join(' · ')}</p>`
            : '<p class="smalltxt" style="margin-top:6px">No YAML frontmatter keys detected.</p>'
        }
        ${
          d.tags.length
            ? `<p class="mono" style="margin-top:8px">Tags: ${d.tags.map((t) => `#${esc(t.tag)} (${t.count})`).join(' · ')}</p>`
            : ''
        }
      </div>
    </div>
    <div class="three">
      <div class="miniStat">
        <strong>Orphans (${s.orphan_count})</strong>
        <p class="smalltxt">k_in = k_out = 0</p>
        <p class="mono" style="margin-top:6px">${d.orphans.length ? d.orphans.map(esc).join(' · ') : 'None'}</p>
      </div>
      <div class="miniStat">
        <strong>Directed sinks (${s.sink_count}) &amp; sources (${s.source_count})</strong>
        <p class="smalltxt">Sinks (k_in &gt; 0, k_out = 0): <span class="mono">${d.sinks.length ? d.sinks.slice(0, 18).map(esc).join(', ') : 'None'}</span></p>
        <p class="smalltxt" style="margin-top:4px">Sources (k_out &gt; 0, k_in = 0): <span class="mono">${d.sources.length ? d.sources.slice(0, 18).map(esc).join(', ') : 'None'}</span></p>
      </div>
      <div class="miniStat">
        <strong>Pushout-unkeyed notes (${s.unkeyed_count})</strong>
        <p class="smalltxt">Generic front pages (index/readme/home) or duplicate basenames withheld from automatic title gluing &amp; Rule B:</p>
        <p class="mono" style="margin-top:6px">${d.unkeyed_notes.length ? d.unkeyed_notes.map(esc).join(' · ') : 'None'}</p>
      </div>
    </div>`;
  }

  show(
    `Structural Audit · ${d.name}`,
    `<div class="mathbar">
      <span class="mono">Tree SHA-256: ${esc(fp.tree_sha256.slice(0, 20))}… · ${fp.files} files (${fp.bytes.toLocaleString()} B)</span>
      <span class="mono">PageRank d=${pm.damping} (${pm.iterations} iters, L₁=${pm.l1_residual.toExponential(1)}) · Btw: ${esc(s.betweenness_status)}</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi"><small>Notes (|V|)</small><strong>${s.notes}</strong></div>
      <div class="kpi"><small>Dir / Undir edges</small><strong>${s.directed_edges} / ${s.undirected_edges}</strong></div>
      <div class="kpi"><small>Reciprocity</small><strong>${(100 * s.reciprocity).toFixed(1)}%</strong></div>
      <div class="kpi"><small>Directed density</small><strong>${fmt(s.directed_density, 4)}</strong></div>
      <div class="kpi"><small>WCCs (largest)</small><strong>${s.wcc_count} (${s.largest_wcc})</strong></div>
      <div class="kpi"><small>SCCs (cyclic)</small><strong>${s.scc_count} (${s.cycle_scc_count})</strong></div>
      <div class="kpi"><small>Cuts / Bridges</small><strong>${s.articulation_count} / ${s.bridge_count}</strong></div>
      <div class="kpi"><small>Triangles / Trans.</small><strong>${s.triangles} / ${fmt(s.transitivity, 3)}</strong></div>
      <div class="kpi"><small>Mean clustering</small><strong>${fmt(s.mean_clustering, 3)}</strong></div>
      <div class="kpi"><small>Orphans / Sinks</small><strong>${s.orphan_count} / ${s.sink_count}</strong></div>
      <div class="kpi"><small>Dead [[links]]</small><strong>${s.dead_link_targets} (${s.dead_link_refs})</strong></div>
      <div class="kpi"><small>Frontmatter / Unkeyed</small><strong>${s.notes_with_frontmatter} / ${s.unkeyed_count}</strong></div>
    </div>
    <div class="pills">
      ${[
        ['centrality', 'Centrality & PageRank'],
        ['cuts', 'Cuts, Bridges & Directed Cycles'],
        ['hygiene', 'Hygiene, Unkeyed & Frontmatter'],
      ]
        .map(([k, l]) => btn(l, 'diagTab', '', diagTab === k ? 'active' : '', k, `aria-pressed="${diagTab === k}"`))
        .join('')}
    </div>
    <div style="margin-top:10px">${body}</div>
    <div class="rule">
      <h4>Interoperable graph &amp; manuscript exports</h4>
      <div class="row">
        ${btn('GraphML', 'exportVaultFmt', 'download', 'soft small', 'graphml')}
        ${btn('JSON-LD', 'exportVaultFmt', 'download', 'soft small', 'jsonld')}
        ${btn('Nodes CSV', 'exportVaultFmt', 'download', 'small', 'csv_nodes')}
        ${btn('Edges CSV', 'exportVaultFmt', 'download', 'small', 'csv_edges')}
        ${btn('BibTeX (.bib)', 'exportVaultFmt', 'download', 'small', 'bibtex')}
        ${btn('LaTeX (.tex)', 'exportVaultFmt', 'download', 'small', 'latex')}
        ${btn('Audit JSON', 'exportDiagJson', 'download', 'plain small')}
        ${btn('.trace.json', 'exportDiagTrace', 'download', 'plain small')}
        ${btn('Capsule (.repro.json)', 'exportDiagCapsule', 'lock', 'soft small')}
      </div>
    </div>`,
    true,
  );

  const sEl = $('#diagSearch');
  if (sEl) {
    sEl.oninput = (e) => {
      diagTerm = e.target.value;
      const host = $('#diagTableHost');
      if (host) host.innerHTML = renderDiagCentralityTable();
    };
  }
}

function fmtSigned(v, digits = 0) {
  const num = Number(v || 0);
  const str = digits ? num.toFixed(digits) : String(num);
  const cls = num > 0 ? 'delta-pos' : num < 0 ? 'delta-neg' : '';
  return `<span class="${cls}">${num > 0 ? '+' : ''}${str}</span>`;
}

function renderDiffModal() {
  const avail = (state?.brains || []).filter((b) => b.available);
  if (avail.length < 2) {
    show(
      'Two-Snapshot Structural & SHA-256 Diff',
      `<p>Load at least two vaults or snapshots in this workspace to compare structural churn, file SHA-256 edits, and PageRank shifts.</p>
      <div class="row pad">${btn('Load research benchmark', 'researchExample', 'play', 'primary')}${btn('Import BibTeX / RIS / GraphML', 'openResearchImport', 'upload', 'soft')}</div>`,
    );
    return;
  }
  if (!avail.some((b) => b.id === diffPicks[0])) diffPicks[0] = picks[0] && avail.some((b) => b.id === picks[0]) ? picks[0] : avail[0].id;
  if (!avail.some((b) => b.id === diffPicks[1]) || diffPicks[1] === diffPicks[0]) {
    diffPicks[1] =
      picks[1] && picks[1] !== diffPicks[0] && avail.some((b) => b.id === picks[1])
        ? picks[1]
        : avail.find((b) => b.id !== diffPicks[0]).id;
  }
  const opts = avail.map((b) => [b.id, `${b.name} (${b.count} notes)`]);

  let reportHtml = '';
  if (diffData) {
    const d = diffData,
      c = d.counts,
      dl = d.deltas;
    reportHtml = `<div class="mathbar">
        <span class="mono">Base SHA-256: ${esc(d.fingerprint_a.tree_sha256.slice(0, 16))}… → Upd SHA-256: ${esc(d.fingerprint_b.tree_sha256.slice(0, 16))}…</span>
        <span class="mono">${d.fingerprint_a.tree_sha256 === d.fingerprint_b.tree_sha256 ? 'Identical byte trees' : 'Distinct trees'}</span>
      </div>
      <div class="kpi-grid">
        <div class="kpi"><small>Notes (Δ)</small><strong>${d.updated.notes} (${fmtSigned(dl.notes)})</strong></div>
        <div class="kpi"><small>Directed edges (Δ)</small><strong>${d.updated.directed_edges} (${fmtSigned(dl.directed_edges)})</strong></div>
        <div class="kpi"><small>Added / Removed notes</small><strong>+${c.added_notes} / −${c.removed_notes}</strong></div>
        <div class="kpi"><small>SHA-256 modified</small><strong>${c.modified_notes} (${c.unchanged_notes} same)</strong></div>
        <div class="kpi"><small>Edge churn (+ / − / =)</small><strong>+${c.added_edges} / −${c.removed_edges} / ${c.persisted_edges}</strong></div>
        <div class="kpi"><small>WCCs / SCCs (Δ)</small><strong>${fmtSigned(dl.wcc_count)} / ${fmtSigned(dl.scc_count)}</strong></div>
        <div class="kpi"><small>Cuts / Bridges (Δ)</small><strong>${fmtSigned(dl.articulation_count)} / ${fmtSigned(dl.bridge_count)}</strong></div>
        <div class="kpi"><small>Triangles (Δ)</small><strong>${d.updated.triangles} (${fmtSigned(dl.triangles)})</strong></div>
      </div>
      <div class="three">
        <div class="miniStat">
          <strong>Added notes (${c.added_notes})</strong>
          <p class="mono smalltxt" style="margin-top:6px">${d.added_notes.length ? d.added_notes.slice(0, 30).map(esc).join(' · ') : 'None'}</p>
        </div>
        <div class="miniStat">
          <strong>Removed notes (${c.removed_notes})</strong>
          <p class="mono smalltxt" style="margin-top:6px">${d.removed_notes.length ? d.removed_notes.slice(0, 30).map(esc).join(' · ') : 'None'}</p>
        </div>
        <div class="miniStat">
          <strong>SHA-256 content-modified (${c.modified_notes})</strong>
          <p class="mono smalltxt" style="margin-top:6px">${d.modified_notes.length ? d.modified_notes.slice(0, 30).map(esc).join(' · ') : 'None'}</p>
        </div>
      </div>
      ${
        d.top_pagerank_movers.length
          ? `<h3>Largest PageRank &amp; degree shifts across shared titles</h3>
            <div class="tablewrap"><table>
              <thead><tr><th>Shared node</th><th class="num">PR (base)</th><th class="num">PR (upd)</th><th class="num">Δ PageRank</th><th class="num">Δ k_in</th><th class="num">Δ k_out</th></tr></thead>
              <tbody>${d.top_pagerank_movers
                .slice(0, 15)
                .map(
                  (m) =>
                    `<tr><th>${esc(m.title)}</th><td class="num">${fmt(m.pr_a, 5)}</td><td class="num">${fmt(m.pr_b, 5)}</td><td class="num">${fmtSigned(m.delta, 5)}</td><td class="num">${fmtSigned(m.in_delta)}</td><td class="num">${fmtSigned(m.out_delta)}</td></tr>`,
                )
                .join('')}</tbody>
            </table></div>`
          : ''
      }
      <div class="row pad">
        ${btn('Export Diff LaTeX (.tex)', 'exportDiffLatex', 'download', 'soft small')}
        ${btn('Export Diff JSON', 'exportDiffJson', 'download', 'small')}
        ${btn('Download .trace.json', 'exportDiffTrace', 'download', 'plain small')}
        ${btn('Capsule (.repro.json)', 'exportDiffCapsule', 'lock', 'soft small')}
      </div>`;
  }

  show(
    'Two-Snapshot Diff',
    `<p>Audit file-level SHA-256 edits, edge churn, and PageRank shifts between two vaults.</p>
    <div class="two">
      <label>Baseline snapshot (A)<select id="diffSelA">${options(opts, diffPicks[0])}</select></label>
      <label>Updated snapshot (B)<select id="diffSelB">${options(opts, diffPicks[1])}</select></label>
    </div>
    <div class="row">${btn('Compute exact diff', 'runDiffNow', 'diff', 'primary small')}${btn('Swap A ↔ B', 'swapDiffPicks', 'swap', 'plain small')}</div>
    ${reportHtml}`,
    true,
  );
  $('#diffSelA').onchange = (e) => (diffPicks[0] = e.target.value);
  $('#diffSelB').onchange = (e) => (diffPicks[1] = e.target.value);
}

const IMPORT_SAMPLES = {
  bibtex: `@article{tarjan1972depth,
  title = {Depth-First Search and Linear Graph Algorithms},
  author = {Tarjan, Robert Endre},
  journal = {SIAM Journal on Computing},
  year = {1972},
  keywords = {strongly connected components, biconnectivity, articulation points},
  abstract = {Linear-time depth-first search algorithms for strongly connected components and biconnected blocks.}
}

@article{brandes2001faster,
  title = {A Faster Algorithm for Betweenness Centrality},
  author = {Brandes, Ulrik},
  journal = {Journal of Mathematical Sociology},
  year = {2001},
  keywords = {betweenness centrality, shortest paths, articulation points},
  abstract = {Exact single-source dependency accumulation reducing unweighted betweenness to O(VE).}
}`,
  ris: `TY  - JOUR
TI  - Stochastic Blockmodels and Community Structure in Networks
AU  - Karrer, Brian
AU  - Newman, M. E. J.
JO  - Physical Review E
PY  - 2011
KW  - degree correction
KW  - stochastic block models
AB  - Degree-corrected Poisson block models separating hub degree heterogeneity from community affinity.
ER  - 

TY  - JOUR
TI  - Resolution Limit in Community Detection
AU  - Fortunato, Santo
AU  - Barthelemy, Marc
JO  - Proceedings of the National Academy of Sciences
PY  - 2007
KW  - modularity limits
KW  - stochastic block models
AB  - Demonstrates the scale threshold below which modularity optimization merges distinct modules.
ER  - `,
  graphml: `<?xml version="1.0" encoding="UTF-8"?>
<graphml xmlns="http://graphml.graphdrawing.org/xmlns">
  <key id="d0" for="node" attr.name="label" attr.type="string"/>
  <key id="d1" for="node" attr.name="description" attr.type="string"/>
  <graph id="G" edgedefault="directed">
    <node id="n0"><data key="d0">Filtration threshold</data><data key="d1">Descending similarity parameter governing simplex entry.</data></node>
    <node id="n1"><data key="d0">Spanning forest</data><data key="d1">Zero-dimensional component merge tree.</data></node>
    <node id="n2"><data key="d0">Cycle persistence</data><data key="d1">H1 intervals over F2 reduced against triangle boundaries.</data></node>
    <edge source="n0" target="n1"/>
    <edge source="n0" target="n2"/>
    <edge source="n1" target="n2"/>
  </graph>
</graphml>`,
  jsonld: `{
  "@context": {"name": "https://schema.org/name"},
  "@graph": [
    {"@id": "urn:node:1", "@type": "Concept", "name": "Variance decomposition", "description": "H-step forecast error shares.", "linksTo": [{"@id": "urn:node:2"}]},
    {"@id": "urn:node:2", "@type": "Concept", "name": "Directional net balance", "description": "Outgoing minus incoming spillover summing to zero."}
  ]
}`,
  csv: `source,target,body
Articulation cuts,Bridge bottlenecks,Cut vertices bounding cascade transit
Bridge bottlenecks,Seeding schedules,Discrete ignition allocation across modules
Seeding schedules,Graph burning,Minimum rounds b(G) covering the undirected skeleton`,
};

function renderResearchImportModal(draftText = '', draftName = '') {
  const isLit = importFmt === 'bibtex' || importFmt === 'ris';
  const acceptMap = {
    bibtex: '.bib,.bibtex,.txt',
    ris: '.ris,.txt',
    graphml: '.graphml,.xml',
    jsonld: '.jsonld,.json',
    csv: '.csv,.tsv,.txt',
  };
  show(
    'Import Literature or Structured Graph',
    `<div class="pills">${[
      ['bibtex', 'BibTeX (.bib)'],
      ['ris', 'RIS (.ris)'],
      ['graphml', 'GraphML (.graphml)'],
      ['jsonld', 'JSON-LD (.jsonld)'],
      ['csv', 'CSV / TSV Edge List'],
    ]
      .map(([k, l]) => btn(l, 'setImportFmt', '', importFmt === k ? 'active' : '', k, `aria-pressed="${importFmt === k}"`))
      .join('')}</div>
    <p class="smalltxt" style="margin-top:8px">${
      isLit
        ? 'Parses bibliographic records into individual publication notes with preserved metadata frontmatter and optional entity hub vertices for shared authors, venues, and keywords.'
        : importFmt === 'graphml'
          ? 'Parses standard GraphML nodes and directed/undirected edges. Rejects XML DOCTYPE and ENTITY declarations cleanly.'
          : importFmt === 'jsonld'
            ? 'Parses JSON-LD @graph arrays or node objects, converting @id references into directed [[wikilinks]].'
            : 'Parses CSV or TSV tables with (source, target[, body]) or (title[, links, body]) headers.'
    }</p>
    <div class="two">
      <label>Vault name<input id="impVaultName" maxlength="120" placeholder="e.g. Citation Corpus 2025" value="${esc(draftName)}"></label>
      <label>Load from local file<input type="file" id="impFile" accept="${acceptMap[importFmt]}"></label>
    </div>
    ${
      isLit
        ? `<div class="ablation-bar">
            <label class="togglechk"><input type="checkbox" id="impAuthors" checked><span>Link Author hubs</span></label>
            <label class="togglechk"><input type="checkbox" id="impVenues" checked><span>Link Venue hubs</span></label>
            <label class="togglechk"><input type="checkbox" id="impKeywords" checked><span>Link Keyword hubs</span></label>
          </div>`
        : ''
    }
    <label>Paste or edit ${importFmt.toUpperCase()} source (${btn('Insert minimal example', 'fillImportSample', '', 'plain small')})
      <textarea id="impText" rows="8" class="mono" spellcheck="false" placeholder="Paste ${importFmt.toUpperCase()} content or select a file above…">${esc(draftText)}</textarea>
    </label>
    <div id="impPreviewBox">${
      importPreview
        ? `<div class="tip"><strong>Parsed ${importPreview.note_count} graph vertices</strong> <span class="mono">${esc(JSON.stringify(importPreview.meta))}</span><p class="smalltxt">Sample titles: ${importPreview.sample_titles.map(esc).join(' · ')}</p></div>`
        : ''
    }</div>
    <div class="row between pad">
      ${btn('Preview parse', 'previewResearchImport', 'lab', 'soft')}
      <div class="row">${btn('Cancel', 'close', '', 'plain')}${btn('Build graph in workspace', 'commitResearchImport', 'tick', 'primary')}</div>
    </div>`,
    true,
  );

  $('#impFile').onchange = async (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    if (f.size > 8_000_000) {
      fail(Error('Choose a file under 8 MB.'));
      return;
    }
    $('#impText').value = await f.text();
    if (!$('#impVaultName').value) $('#impVaultName').value = f.name.replace(/\.[^.]+$/, '');
  };
}

function readImportPayload(preview) {
  const text = $('#impText')?.value || '';
  if (!text.trim()) throw Error(`Paste ${importFmt.toUpperCase()} text or choose a file first.`);
  return {
    format: importFmt,
    name: $('#impVaultName')?.value || '',
    text,
    preview,
    link_authors: $('#impAuthors') ? $('#impAuthors').checked : true,
    link_venues: $('#impVenues') ? $('#impVenues').checked : true,
    link_keywords: $('#impKeywords') ? $('#impKeywords').checked : true,
  };
}

Object.assign(actions, {
  openDiag: async (id) => {
    const targetId = id || picks[0] || state?.brains?.[0]?.id;
    if (!targetId) throw Error('Select a vault to audit.');
    diagData = await waiting('Computing exact Tarjan SCCs, cuts, PageRank & Brandes betweenness…', () =>
      api('diagnostics', { id: targetId }),
    );
    diagTab = 'centrality';
    diagTerm = '';
    renderDiagModal();
  },
  diagTab: (k) => {
    diagTab = k;
    renderDiagModal();
  },
  exportVaultFmt: async (format) => {
    if (!diagData) return;
    const out = await waiting(`Exporting ${format.toUpperCase()}…`, () =>
      api('export-graph', { id: diagData.id, format }),
    );
    if (out) download(out.filename, out.content, out.mime);
  },
  exportDiagJson: () => {
    if (!diagData) return;
    download(`${fname(diagData.name)}-diagnostics.json`, JSON.stringify(diagData, null, 2) + '\n', 'application/json');
  },
  exportDiagTrace: () => {
    if (!diagData?.trace) return;
    download(`${fname(diagData.name)}-diagnostics.trace.json`, JSON.stringify(diagData.trace, null, 2) + '\n', 'application/json');
  },
  exportDiagCapsule: () => {
    if (!diagData) return;
    return exportCapsuleDownload(`${fname(diagData.name)}-diagnostics.repro.json`, {
      kind: 'diagnostics',
      id: diagData.id,
    });
  },
  openDiff: async () => {
    diffData = null;
    if (picks[0] && picks[1] && picks[0] !== picks[1]) {
      diffPicks = [picks[0], picks[1]];
      diffData = await waiting('Computing SHA-256 tree diff & centrality shifts…', () =>
        api('diff-vaults', { a: diffPicks[0], b: diffPicks[1] }),
      );
    }
    renderDiffModal();
  },
  swapDiffPicks: () => {
    diffPicks.reverse();
    diffData = null;
    renderDiffModal();
  },
  runDiffNow: async () => {
    const a = $('#diffSelA')?.value,
      b = $('#diffSelB')?.value;
    if (!a || !b || a === b) throw Error('Choose two distinct vaults or snapshots.');
    diffPicks = [a, b];
    diffData = await waiting('Computing SHA-256 tree diff & centrality shifts…', () => api('diff-vaults', { a, b }));
    renderDiffModal();
  },
  exportDiffLatex: () => {
    if (!diffData?.latex) return;
    download(`${fname(diffData.a.name + '-vs-' + diffData.b.name)}-diff.tex`, diffData.latex, 'application/x-tex');
  },
  exportDiffJson: () => {
    if (!diffData) return;
    download(`${fname(diffData.a.name + '-vs-' + diffData.b.name)}-diff.json`, JSON.stringify(diffData, null, 2) + '\n', 'application/json');
  },
  exportDiffTrace: () => {
    if (!diffData?.trace) return;
    download(`${fname(diffData.a.name + '-vs-' + diffData.b.name)}-diff.trace.json`, JSON.stringify(diffData.trace, null, 2) + '\n', 'application/json');
  },
  exportDiffCapsule: () => {
    if (!diffData) return;
    return exportCapsuleDownload(`${fname(diffData.a.name + '-vs-' + diffData.b.name)}-diff.repro.json`, {
      kind: 'vault-diff',
      a: diffData.a.id,
      b: diffData.b.id,
    });
  },
  openResearchImport: () => {
    importPreview = null;
    renderResearchImportModal();
  },
  setImportFmt: (fmtKey) => {
    const curName = $('#impVaultName')?.value || '';
    importFmt = fmtKey;
    importPreview = null;
    renderResearchImportModal('', curName);
  },
  fillImportSample: () => {
    const t = $('#impText');
    if (t) t.value = IMPORT_SAMPLES[importFmt] || '';
    const n = $('#impVaultName');
    if (n && !n.value) n.value = `Sample ${importFmt.toUpperCase()} Graph`;
  },
  previewResearchImport: async () => {
    const payload = readImportPayload(true);
    importPreview = await waiting(`Parsing ${importFmt.toUpperCase()}…`, () => api('import-graph', payload));
    renderResearchImportModal(payload.text, payload.name);
  },
  commitResearchImport: async () => {
    const payload = readImportPayload(false);
    const created = await waiting(`Materializing ${importFmt.toUpperCase()} graph…`, () => api('import-graph', payload));
    if (!created?.brain) return;
    importPreview = null;
    closeBox();
    await sync();
    if (!picks[0]) picks[0] = created.brain.id;
    else if (!picks[1] && picks[0] !== created.brain.id) picks[1] = created.brain.id;
    result = null;
    if (current === 'vaults') vaultsLibrary();
    else startCompare();
    say(`Imported “${created.brain.name}” (${created.brain.count} vertices).`);
  },
});
