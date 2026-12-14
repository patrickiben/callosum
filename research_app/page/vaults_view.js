'use strict';
let openID = '',
  activeMap = null,
  editing = null,
  importNotes = null,
  slot = '',
  planID = '',
  builderMode = 'outline',
  builderDraft = { outline: '', table: '' },
  readyNotes = null,
  suggestions = null;

function resetVaultTemp() {
  importNotes = null;
  readyNotes = null;
}

const pin = (id) => state?.saved?.find((c) => c.id === id),
  forecast = (id) => state?.forecasts?.find((f) => f.id === id);
const pairName = (c) => (c.titles[0] === c.titles[1] ? c.titles[0] : c.titles.join(' ↔ '));

function vaultsLibrary() {
  const hasTwo = state.brains.filter((b) => b.available).length >= 2;
  view(
    'vaults',
    'Vaults & Audit',
    head(
      'Knowledge Graphs & Snapshots',
      'Vaults & Structural Audit',
      (hasTwo ? btn('Diff snapshots', 'openDiff', 'diff', 'plain') : '') +
        btn('Import BibTeX / RIS / GraphML', 'openResearchImport', 'upload', 'soft') +
        btn('Import Markdown', 'import', 'folder') +
        btn('New vault', 'create', 'plus', 'primary'),
    ) +
      (state.brains.length
        ? `<div class="grid">${state.brains
            .map(
              (b) => `<section class="panel card">
                <div class="between">${key(kind(b), b.kind === 'example' ? 'b' : 'a')}${ib('Rename ' + b.name, 'rename', 'edit', b.id)}</div>
                <h2>${esc(b.name)}</h2>
                <p>${b.available ? `${b.count} ${b.count === 1 ? 'note' : 'notes'}` : 'Folder unavailable'}</p>
                <div class="row">
                  ${btn('Diagnostics', 'openDiag', 'lab', 'primary small', b.id)}
                  ${btn('Inspect', 'map', 'vaults', 'soft small', b.id)}
                  ${btn('Compare', 'use', 'swap', 'small', b.id)}
                  ${btn('Archive', 'archive', '', 'small plain subtle', b.id)}
                </div>
              </section>`,
            )
            .join('')}</div>`
        : `<section class="empty">
            <h2>No vaults loaded</h2>
            <p>Import a local Markdown folder, BibTeX / RIS / GraphML file, or try the fictional benchmark.</p>
            <div class="row center">
              ${btn('Try fictional benchmark', 'researchExample', 'play', 'primary')}
              ${btn('BibTeX / RIS / GraphML', 'openResearchImport', 'upload', 'soft')}
              ${btn('Import folder', 'import', 'folder')}
            </div>
          </section>`) +
      (state.archived.length
        ? `<details><summary>Archived vaults (${state.archived.length})</summary><p>Archived vaults remain stored locally; restore any vault to audit or include in comparisons.</p>${state.archived
            .map((b) => btn('Restore ' + b.name, 'restore', 'rotate', 'linebtn', b.id))
            .join('')}</details>`
        : ''),
  );
}

async function createdVault(b, stay = false) {
  if (!b || b.cancelled) return;
  closeBox();
  await sync();
  result = null;
  if (slot !== '' && slot != null) {
    if (picks[1 - slot] === b.id) throw Error('That vault is already selected in the other slot.');
    picks[+slot] = b.id;
  }
  if (stay || slot === '' || slot == null) await openMap(b.id);
  else startCompare();
}

async function openMap(id, find = '') {
  const b = brain(id);
  if (!b) throw Error('Vault not found.');
  const r = await waiting('Loading vault graph…', () => api('map', { id }));
  if (!r) return;
  openID = id;
  activeMap = r;
  view(
    'vaults',
    b.name,
    `<div class="stage-canvas-wrap">
      ${graphBox(b.name, key(b.name, 'a'))}
      <button type="button" class="top-pill drawer-reopen" data-act="toggleDrawer">${ico('panel', 15)}<span>Notes</span></button>
      <div class="stage-dock-wrap">
        <div class="dock" role="toolbar" aria-label="Vault graph tools">
          ${btn('Diagnostics', 'openDiag', 'lab', '', id)}
          ${b.kind !== 'linked' && r.notes.length > 1 ? btn('Mentions', 'mentions', 'list') : ''}
          ${btn('Share subgraph', 'share', 'share')}
          ${btn('Compare', 'use', 'swap', '', id)}
          ${b.kind !== 'linked' ? btn('Add note', 'addTopic', 'plus', 'primary') : ''}
          <span class="dock-divider" aria-hidden="true"></span>
          ${btn(visualPrefs?.quietEdges ? 'Quiet: on' : 'Quiet edges', 'toggleQuietEdges', '', '', '', `aria-pressed="${!!visualPrefs?.quietEdges}"`)}
          ${btn('All vaults', 'allVaults', 'back')}
        </div>
        <p class="truth">${countText(r.notes.length, 'note', 'notes')} · ${countText(r.edges.length, 'directed link', 'directed links')} · ${esc(kind(b))}</p>
      </div>
      <aside class="inspector" aria-label="Vault notes">
        <div class="inspector-head">
          <div class="inspector-title">
            <h2 title="${esc(b.name)}">${esc(b.name)}</h2>
            ${ib('Hide notes panel', 'toggleDrawer', 'panel')}
          </div>
          <input id="mapSearch" type="search" placeholder="Filter notes…" aria-label="Filter notes" value="${esc(find)}">
        </div>
        <div class="inspector-body" id="items"></div>
      </aside>
    </div>`,
    `spatial${drawerCollapsed ? ' drawer-collapsed' : ''}`,
  );
  work = graph(
    r.notes.map((n, i) => ({ name: n.title, c: 'a', id: 'n' + i, index: i })),
    r.edges.map(([i, j]) => ['n' + i, 'n' + j, true, 'a']),
    (n) => editNote(n.index),
  );
  let take = 60;
  function renderRows() {
    const q = ($('#mapSearch')?.value || '').toLowerCase();
    const matched = r.notes.flatMap((n, i) =>
      n.title.toLowerCase().includes(q) || (n.text || '').toLowerCase().includes(q) ? [[i, n]] : [],
    );
    $('#items').innerHTML =
      matched
        .slice(0, take)
        .map(
          ([i, n]) =>
            `<button type="button" class="row-item" data-act="editTopic" data-id="${i}">
              <div class="row-top"><strong>${esc(n.title)}</strong></div>
              <div class="row-sub"><span>${esc((n.text || 'Empty note body').slice(0, 96))}</span></div>
            </button>`,
        )
        .join('') +
      (matched.length > take ? '<button type="button" id="moreNotes" class="plain small">Show more</button>' : '') +
      (matched.length ? '' : '<div class="empty"><p>No notes match this filter.</p></div>');
    const moreBtn = $('#moreNotes');
    if (moreBtn) {
      moreBtn.onclick = () => {
        take += 60;
        renderRows();
      };
    }
  }
  $('#mapSearch').oninput = () => {
    take = 60;
    renderRows();
  };
  renderRows();
}

async function editNote(i) {
  const b = brain(openID),
    locked = b.kind === 'linked',
    n = activeMap.notes[i];
  editing = n ? await api('note', { id: openID, file: n.file }) : { file: '', body: '', title: '' };
  const links = activeMap.edges.filter((e) => e[0] === i).map((e) => e[1]);
  if (n) work?.focus(['n' + i, ...links.map((j) => 'n' + j)]);
  show(
    n ? n.title : 'Add note to vault',
    `<form>${n ? `<p class="mono smalltxt">File: ${esc(n.file)}</p>` : `<label>Note title<input type="text" id="topicName" maxlength="120" autofocus required></label>`}
      <label>Markdown content (YAML frontmatter &amp; <code>[[wikilinks]]</code> preserved)<textarea id="noteText" rows="9" class="mono" ${locked ? 'readonly' : n ? 'autofocus' : ''} placeholder="---&#10;area: topology&#10;---&#10;Write note body and [[Target Note]] links…">${esc(editing.body)}</textarea></label>
      ${
        !locked && activeMap.notes.length > Number(!!n)
          ? `<div class="row"><select id="dest" aria-label="Append wikilink to another note" style="flex:1;margin:0">${options(
              [['', 'Append [[wikilink]] to existing note…'], ...activeMap.notes.flatMap((v, j) => (j === i ? [] : [[j, v.title]]))],
              '',
            )}</select>${btn('Insert [[link]]', 'addLink', 'plus', 'soft small')}</div>`
          : ''
      }
      ${links.length ? `<p class="smalltxt" style="margin-top:8px">Outgoing links (${links.length}): ${links.map((j) => esc(activeMap.notes[j].title)).join(' · ')}</p>` : ''}
      ${locked ? `<div class="row end pad">${btn('Close', 'close', '', 'primary')}</div>` : formEnd('Save note', 'saveTopic')}
    </form>`,
    true,
  );
}

function importMarkdownModal(i = '') {
  slot = i;
  importNotes = null;
  show(
    'Import Markdown Vault or Callosum Map',
    `<p>Select an Obsidian / Markdown folder (<code>.md</code>, <code>.txt</code>) or a <code>.callosum.json</code> subgraph. Files are copied into your isolated local research workspace; source folders on disk are never modified.</p>
    <div class="drop">
      <label>Select files (<code>.md</code>, <code>.txt</code>, <code>.json</code>)<input type="file" id="source" accept=".json,.md,.txt" multiple></label>
      <label>Or select an entire Markdown vault directory<input type="file" id="tree" webkitdirectory multiple></label>
    </div>
    <label>Vault name<input id="mapName" maxlength="120" placeholder="e.g. Lab Knowledge Graph 2026"></label>
    <div id="importInfo"></div>
    ${formEnd('Import vault', 'doImport')}`,
    true,
  );
  const drop = $('.drop');
  let loadID = 0;
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add('overfile');
  };
  drop.ondragleave = () => drop.classList.remove('overfile');
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove('overfile');
    readFiles([...e.dataTransfer.files]);
  };
  $('#source').onchange = (e) => readFiles([...e.target.files]);
  $('#tree').onchange = (e) => readFiles([...e.target.files], true);

  async function readFiles(files, folder = false) {
    const job = ++loadID;
    importNotes = null;
    $('.err', modal).textContent = '';
    $('#importInfo').textContent = '';
    try {
      const fs = files.filter(
        (f) =>
          !folder ||
          (/\.(txt|md)$/i.test(f.name) && !f.webkitRelativePath.split('/').some((s) => s.startsWith('.'))),
      );
      if (!fs.length) throw Error('No .md or .txt files found in selection.');
      if (folder && !$('#mapName').value) $('#mapName').value = fs[0].webkitRelativePath.split('/')[0];
      if (fs.length === 1 && fs[0].size > 12_500_000) throw Error('Choose files under 12 MB.');
      if (fs.length === 1 && /\.json$/i.test(fs[0].name)) {
        const r = JSON.parse(await fs[0].text());
        if (job !== loadID || !drop.isConnected) return;
        if (
          r.format !== 'callosum-map/1' ||
          !Array.isArray(r.topics) ||
          !Array.isArray(r.links) ||
          !r.topics.every((t) => typeof t === 'string' && t.length <= 120)
        ) {
          throw Error('Expecting a callosum-map/1 .json file (for JSON-LD graphs, use Import BibTeX / RIS / GraphML → JSON-LD).');
        }
        const notes = r.topics.map((title) => ({ title, body: '' }));
        for (const e of r.links) {
          if (!Array.isArray(e) || e.length !== 2 || !e.every((idx) => Number.isInteger(idx) && notes[idx]) || e[0] === e[1]) {
            throw Error('Invalid edge index in Callosum map file.');
          }
          notes[e[0]].body += '[[' + notes[e[1]].title + ']]\n';
        }
        $('#mapName').value = String(r.name || 'Imported subgraph');
        importNotes = notes;
        $('#importInfo').innerHTML = `<p class="smalltxt mono">${notes.length} vertices · ${r.links.length} directed edges ready.</p>`;
      } else {
        if (!fs.every((f) => /\.(md|txt)$/i.test(f.name))) throw Error('Select .md / .txt files, or a single .callosum.json file.');
        importNotes = fs;
        $('#importInfo').innerHTML = `<div class="between"><strong>${fs.length} Markdown notes detected</strong><div>${btn('Select all', 'shareSelect', '', 'plain small', 'all')}${btn('None', 'shareSelect', '', 'plain small', 'none')}</div></div>
          <div class="checks">${fs
            .map(
              (f, idx) =>
                `<label class="togglechk" style="display:flex;margin:4px 0"><input type="checkbox" value="${idx}" checked><span>${esc(f.webkitRelativePath || f.name)}</span></label>`,
            )
            .join('')}</div>`;
      }
    } catch (err) {
      fail(err);
    }
  }
}

function splitRowCells(line, delim) {
  const row = [];
  let cell = '',
    quoted = false;
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === '"') {
      if (quoted && line[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (c === delim && !quoted) {
      row.push(cell.trim());
      cell = '';
    } else cell += c;
  }
  if (quoted) throw Error('Unclosed quote in tabular row.');
  return [...row, cell.trim()];
}

function parseDraftTopics(type, raw) {
  const notes = new Map(),
    links = [],
    unique = new Set();
  function ensureTopic(name, body = '') {
    name = name.normalize('NFC').trim().replace(/\s+/g, ' ');
    if (
      !name ||
      name.startsWith('.') ||
      /[\\/\[\]#|:*?"<>]/.test(name) ||
      name.length > 120 ||
      new TextEncoder().encode(name).length > 220
    ) {
      throw Error(`Invalid note title “${name.slice(0, 50)}” (avoid path characters and brackets).`);
    }
    const k = name.toLowerCase();
    if (!notes.has(k)) notes.set(k, { title: name, body: '', out: [] });
    const n = notes.get(k);
    if (body) {
      if (body.includes('[[')) throw Error('Use -> arrows for links in this builder, or edit Markdown after creation.');
      if (n.body && n.body !== body) throw Error(`Conflicting body definitions for “${name}”.`);
      n.body = body;
    }
    return n;
  }
  function addEdge(a, b, rel = '') {
    if (a === b) throw Error(`Self-loop on “${a.title}” is not allowed in builder.`);
    const k = JSON.stringify([a.title, b.title, rel]);
    if (unique.has(k)) return;
    unique.add(k);
    links.push([a.title, b.title, rel]);
    a.out.push((rel ? rel + ' ' : '') + '[[' + b.title + ']]');
  }
  const lines = raw
    .replace(/^\uFEFF/, '')
    .split(/\r?\n/)
    .filter((s) => s.trim());
  if (!lines.length) return null;
  const trail = [];
  for (const [idx, line] of lines.entries()) {
    if (type === 'table') {
      const row = splitRowCells(line, lines[0].includes('\t') ? '\t' : ',');
      if (idx === 0 && /^(source|from|u)$/i.test(row[0]) && /^(target|to|v)$/i.test(row.at(-1))) continue;
      if (![2, 3].includes(row.length)) throw Error(`Row ${idx + 1} requires 2 columns (source, target) or 3 (source, relation, target).`);
      addEdge(ensureTopic(row[0]), ensureTopic(row.at(-1)), row.length === 3 ? row[1] : '');
      continue;
    }
    const depth = line.match(/^\s*/)[0].replaceAll('\t', '  ').length;
    const seq = line
      .trim()
      .replace(/^(?:[-*+•]|\d+[.)])\s+/, '')
      .split(/\s*(?:->|→|=>)\s*/);
    while (trail.length && trail.at(-1).depth >= depth) trail.pop();
    let last = trail.at(-1)?.note;
    for (const part of seq) {
      const [title, ...desc] = part.split(/\s+[-–—]\s+/);
      const n = ensureTopic(title, desc.join(' — ').trim());
      if (last) addEdge(last, n);
      last = n;
    }
    trail.push({ note: last, depth });
  }
  if (!notes.size) return null;
  return {
    notes: [...notes.values()].map(({ title, body, out }) => ({
      title,
      body: [body, ...out].filter(Boolean).join('\n'),
    })),
    links,
  };
}

function openVaultBuilder(i = '') {
  slot = i;
  builderMode = 'outline';
  builderDraft = { outline: '', table: '' };
  show(
    'Construct New Research Vault',
    `<form>
      <label>Vault name<input id="mapName" required maxlength="120" placeholder="e.g. Causal Graph Hypotheses" autofocus></label>
      <div class="pills" id="builderTabs"></div>
      <div class="two" style="align-items:start">
        <div id="builderComposer"></div>
        <div class="miniStat" id="builderPreview"></div>
      </div>
      ${formEnd('Create vault', 'createNow')}
    </form>`,
    true,
  );
  renderBuilderComposer();
}

function renderBuilderComposer() {
  $('#builderTabs').innerHTML = [
    ['outline', 'Directed Outline / Arrow Chains'],
    ['table', 'Two- or Three-Column Edge Table'],
  ]
    .map(([k, lbl]) => btn(lbl, 'setBuilderMode', '', builderMode === k ? 'active' : '', k))
    .join('');
  const isTable = builderMode === 'table';
  $('#builderComposer').innerHTML = `<p class="smalltxt">${
    isTable
      ? 'Enter CSV or TSV rows: Source,Target or Source,Relation,Target.'
      : 'One vertex per line. Indent to link from parent, use -> arrows for directed chains, and add a spaced dash ( — ) for note text.'
  }</p>
  <label>${isTable ? 'Edge rows' : 'Vertices & directed arcs'}
    <textarea id="builderInput" rows="9" class="mono" spellcheck="false" placeholder="${
      isTable
        ? 'source,relation,target&#10;Simplicial filtrations,induces,Cycle persistence&#10;Cycle persistence,bounded_by,Bottleneck stability'
        : 'Simplicial filtrations - Flag complexes ordered by descending similarity&#10;  Spanning forests&#10;  Cycle persistence -> Bottleneck stability'
    }">${esc(builderDraft[builderMode])}</textarea>
  </label>`;
  $('#builderInput').oninput = updateBuilderPreview;
  updateBuilderPreview();
}

function updateBuilderPreview() {
  builderDraft[builderMode] = $('#builderInput')?.value || '';
  readyNotes = null;
  const submitBtn = $('[data-act="createNow"]');
  if (submitBtn) submitBtn.disabled = true;
  const box = $('#builderPreview');
  let parsed;
  try {
    parsed = parseDraftTopics(builderMode, builderDraft[builderMode]);
  } catch (err) {
    box.innerHTML = `<strong>Syntax check</strong><p class="smalltxt" style="color:var(--red);margin-top:4px">${esc(err.message)}</p>`;
    return;
  }
  if (!parsed) {
    box.innerHTML = `<strong>Live graph preview</strong><p class="smalltxt" style="margin-top:4px">Vertices and directed [[wikilink]] edges appear here as you type.</p>`;
    return;
  }
  readyNotes = parsed.notes;
  if (submitBtn) submitBtn.disabled = false;
  box.innerHTML = `<strong>${countText(parsed.notes.length, 'vertex', 'vertices')} · ${countText(parsed.links.length, 'directed edge', 'directed edges')}</strong>
    <div class="checks" style="max-height:190px;margin-top:8px">
      ${parsed.notes.map((n) => `<div class="mono" style="font-size:0.79rem;padding:2px 0">• ${esc(n.title)}</div>`).join('')}
    </div>`;
}

function shareModal() {
  const r = activeMap;
  show(
    'Export Selected Subgraph (.callosum.json)',
    `<p>Exports only the selected vertex titles and induced directed edges (omitting note bodies and file paths).</p>
    <label>Subgraph title<input id="shareName" maxlength="120" value="${esc(bname(openID))}"></label>
    <div class="between"><strong>Vertices</strong><div>${btn('All', 'shareSelect', '', 'plain small', 'all')}${btn('None', 'shareSelect', '', 'plain small', 'none')}</div></div>
    <div class="checks">${r.notes.map((n, idx) => `<label class="togglechk" style="display:flex;margin:4px 0"><input type="checkbox" value="${idx}" checked><span>${esc(n.title)}</span></label>`).join('')}</div>
    <p class="smalltxt mono" id="shareInfo"></p>
    <details><summary>Inspect JSON payload</summary><pre id="preview"></pre></details>
    <div class="row end pad">${btn('Cancel', 'close', '', 'plain')}${btn('Download .callosum.json', 'shareNow', 'download', 'primary')}</div>`,
    true,
  );
  modal.oninput = updateSharePreview;
  updateSharePreview();
}

function updateSharePreview() {
  if (!$('#shareName')) return;
  const ids = $$('.checks input:checked').map((b) => +b.value),
    ix = new Map(ids.map((id, idx) => [id, idx]));
  const obj = {
    format: 'callosum-map/1',
    name: $('#shareName').value.trim(),
    topics: ids.map((idx) => activeMap.notes[idx].title),
    links: activeMap.edges.filter(([a, b]) => ix.has(a) && ix.has(b)).map(([a, b]) => [ix.get(a), ix.get(b)]),
  };
  if ($('#shareInfo')) $('#shareInfo').textContent = `${obj.topics.length} vertices · ${obj.links.length} edges`;
  if ($('#preview')) $('#preview').textContent = JSON.stringify(obj, null, 2);
  return obj;
}

function savedView() {
  view(
    'saved',
    'Saved Pairs',
    head(
      'Saved Candidates',
      'Saved Pairs',
      state.saved.length
        ? btn('Calibration log', 'forecasts', 'graph', 'soft') + btn('Compare', 'goCompare', 'compare', 'primary')
        : btn('Calibration log', 'forecasts', 'graph', 'plain'),
    ) +
      (!state.saved.length
        ? `<div class="empty">
            <h2>No saved pairs yet</h2>
            <p>Save any candidate in Compare to annotate it, log a forecast, or promote it to Stage 1.</p>
            <div class="row center">${btn('Go to Compare', 'goCompare', 'compare', 'primary')}</div>
          </div>`
        : `<div class="grid">${state.saved
            .map(
              (c) => `<section class="panel card">
                <div class="between">
                  ${key(c.date.slice(0, 10), 'b')}
                  ${forecast(c.id) ? `<small class="mono">${esc(forecast(c.id).outcome || 'Due ' + forecast(c.id).due)}</small>` : ''}
                </div>
                <h2>${esc(pairName(c))}</h2>
                <p>${esc(c.note || c.why)}</p>
                <div class="row">
                  ${btn('Annotate & forecast', 'openSavedPair', 'edit', 'soft small', c.id)}
                  ${btn('Stage 1 study', 'fromPair', 'studies', 'small', c.id)}
                </div>
              </section>`,
            )
            .join('')}</div>`),
  );
}

function openSavedPairModal(id) {
  planID = id;
  const c = pin(id),
    f = forecast(id);
  if (!c) throw Error('Saved pair not found.');
  show(
    pairName(c),
    `<p class="mono smalltxt">${esc(c.brains.map(bname).join(' ↔ '))}</p>
    <p class="reason">${esc(c.why)}</p>
    <label>Research annotation &amp; falsifiable check<textarea id="planText" rows="5" placeholder="Record the hypothesized mechanism, literature check, or validation test…">${esc(c.note)}</textarea></label>
    <div class="row">
      ${btn('Save annotation', 'savePlan', 'tick', 'primary small')}
      ${btn('Export Markdown', 'planFile', 'download', 'small')}
      ${btn('Promote to Stage 1 study', 'fromPair', 'studies', 'soft small', id)}
    </div>
    <details ${f ? 'open' : ''}>
      <summary>${f ? 'Pre-registered 14-day follow-up prediction' : 'Optional · lock a Brier-scored 14-day prediction'}</summary>
      <p>Will the specified validation check hold by ${f ? esc(f.due) : '14 days from today'}?</p>
      ${
        f
          ? `<p class="mono">Locked probability: ${f.percent}% · recorded ${esc(f.date)}</p>
             <div class="miniStat"><p class="smalltxt">${esc(f.plan)}</p></div>
             ${
               f.outcome
                 ? `<p class="mono">Recorded outcome: <strong>${esc(f.outcome)}</strong></p>`
                 : `<div class="row">${btn('Held (yes)', 'outcome', 'tick', 'soft small', 'yes')}${state.today > f.due ? btn('Did not hold (no)', 'outcome', '', 'small', 'no') : ''}${btn('Indeterminate', 'outcome', '', 'plain small', 'unknown')}</div>`
             }`
          : `<label>Subjective probability (%)<input type="number" id="percent" min="0" max="100" placeholder="0 to 100"></label>${btn('Save annotation & lock probability', 'forecast', 'lock', 'soft small')}`
      }
    </details>
    <div class="between pad">${btn('Remove saved pair', 'removeSaved', '', 'plain small danger', id)}${btn('Close', 'close', '', 'plain small')}</div>`,
    true,
  );
}

async function persistSavedNote() {
  if ($('#planText')) {
    state.saved = await api('annotate', { id: planID, note: $('#planText').value });
    if (current === 'saved') savedView();
  }
}

Object.assign(actions, {
  import: importMarkdownModal,
  doImport: async () => {
    if (!importNotes) throw Error('Select files or a vault directory first.');
    let notes = importNotes;
    const name = $('#mapName').value;
    if ($('#importInfo .checks')) {
      const fs = $$('#importInfo input:checked').map((el) => importNotes[+el.value]);
      if (!fs.length) throw Error('Select at least one Markdown file.');
      if (fs.reduce((s, f) => s + f.size, 0) > 12_000_000) throw Error('Selected files exceed 12 MB.');
      notes = await Promise.all(
        fs.map(async (f) => ({ title: f.name.replace(/\.[^.]+$/, ''), body: await f.text() })),
      );
    }
    const built = await waiting('Importing Markdown vault…', () => api('create', { notes, name }));
    await createdVault(built);
  },
  create: openVaultBuilder,
  setBuilderMode: (m) => {
    builderMode = m;
    renderBuilderComposer();
  },
  createNow: async () => {
    if (!readyNotes) throw Error('Enter at least one vertex.');
    const built = await waiting('Creating vault…', () =>
      api('create', { name: $('#mapName').value, notes: readyNotes }),
    );
    await createdVault(built, true);
  },
  map: (id) => openMap(id),
  allVaults: () => go('vaults'),
  archive: async (id) => {
    state = await api('archive', { id, hide: true });
    if (picks.includes(id)) {
      result = null;
      picks = picks.map((k) => (k === id ? '' : k));
    }
    vaultsLibrary();
    say('Vault archived.');
  },
  restore: async (id) => {
    state = await api('archive', { id, hide: false });
    vaultsLibrary();
    say('Vault restored.');
  },
  rename: (id) =>
    show(
      'Rename vault',
      `<form><label>Vault name<input value="${esc(bname(id))}" id="newName" maxlength="120" autofocus></label>${formEnd('Save', 'renamed', id)}</form>`,
    ),
  renamed: async (id) => {
    state = await api('rename', { id, name: $('#newName').value });
    closeBox();
    vaultsLibrary();
  },
  use: (id) => {
    if (!brain(id)?.available) throw Error('Vault is unavailable.');
    if (!picks.includes(id)) {
      picks = picks[0] && !picks[1] ? [picks[0], id] : [id, picks[0] || ''];
    }
    result = null;
    go('compare');
  },
  addTopic: () => editNote(-1),
  editTopic: (idx) => editNote(+idx),
  addLink: () => {
    const d = $('#dest').value;
    if (!d) throw Error('Select a target note.');
    const link = '[[' + activeMap.notes[+d].file.replace(/\.md$/i, '') + ']]',
      box = $('#noteText');
    if (!box.value.includes(link)) box.value += (box.value ? '\n' : '') + link;
    $('#dest').value = '';
    box.focus();
  },
  saveTopic: async () => {
    await waiting('Saving note…', () =>
      api('edit-note', {
        ...editing,
        id: openID,
        title: $('#topicName')?.value || editing.title,
        body: $('#noteText').value,
      }),
    );
    closeBox();
    result = null;
    await sync();
    await openMap(openID);
    say('Note saved.');
  },
  share: shareModal,
  shareSelect: (modeKey) => {
    $$('.checks input').forEach((b) => (b.checked = modeKey === 'all'));
    updateSharePreview();
  },
  shareNow: () => {
    const m = updateSharePreview();
    if (!m.topics.length || !m.name) throw Error('Provide a subgraph title and at least one vertex.');
    if (new Set(m.topics.map((t) => t.trim().toLowerCase())).size !== m.topics.length) {
      throw Error('Selected vertices contain duplicate case-insensitive titles.');
    }
    download(fname(m.name) + '.callosum.json', $('#preview').textContent, 'application/json');
    closeBox();
    say('Subgraph exported.');
  },
  mentions: async () => {
    suggestions = await waiting('Scanning note bodies for unlinked vertex mentions…', () =>
      api('mentions', { id: openID }),
    );
    show(
      'Unlinked Vertex Mentions',
      `<p>Case-insensitive matches of existing note titles (≥ 3 characters) outside existing <code>[[wikilinks]]</code> and fenced code blocks.</p>
      ${
        suggestions.rows.length
          ? `<div class="checks mentions">${suggestions.rows
              .map(
                (r, idx) =>
                  `<label class="togglechk" style="display:flex;align-items:flex-start;margin:6px 0"><input type="checkbox" value="${idx}"><span><strong>${esc(r.source)} → [[${esc(r.target)}]]</strong><br><small>${esc(r.left)}<mark>${esc(r.word)}</mark>${esc(r.right)}</small></span></label>`,
              )
              .join('')}</div>${formEnd('Append selected [[wikilinks]]', 'addMentions')}`
          : '<div class="tip">No unlinked title mentions detected in this vault.</div>'
      }`,
      true,
    );
  },
  addMentions: async () => {
    const indices = $$('.mentions input:checked').map((b) => +b.value);
    const { added } = await waiting('Appending links…', () =>
      api('add-mentions', { id: openID, indices, revision: suggestions.revision }),
    );
    closeBox();
    result = null;
    await openMap(openID);
    say(`${countText(added, 'link', 'links')} appended.`);
  },
  goCompare: () => go('compare'),
  openSavedPair: openSavedPairModal,
  savePlan: async () => {
    await persistSavedNote();
    closeBox();
    say('Annotation saved.');
  },
  planFile: () => {
    const c = pin(planID);
    download(fname(pairName(c)) + '.md', `# ${pairName(c)}\n\n- Provenance: ${c.why}\n\n${$('#planText').value}\n`, 'text/markdown');
  },
  removeSaved: (id) =>
    show(
      'Remove saved candidate pair?',
      `<p>${esc(pairName(pin(id)))} will be removed from Saved. Historical forecast and study records remain intact.</p>${formEnd('Remove', 'unkeep', id)}`,
    ),
  unkeep: async (id) => {
    state.saved = await api('unkeep', { id });
    closeBox();
    nav();
    if (current === 'saved') savedView();
    else if (typeof detail === 'function' && sel) detail();
  },
  forecast: async () => {
    const p = $('#percent');
    if (!p?.value || !p.checkValidity()) throw Error('Enter an integer probability between 0 and 100.');
    await persistSavedNote();
    state = await api('forecast', { id: planID, percent: +p.value });
    if (current === 'saved') savedView();
    openSavedPairModal(planID);
  },
  outcome: async (outcome) => {
    await persistSavedNote();
    state = await api('outcome', { id: planID, outcome });
    if (current === 'saved') savedView();
    openSavedPairModal(planID);
  },
  forecasts: () => {
    const data = state.forecasts.filter((f) => !f.example),
      rated = data.filter((f) => ['yes', 'no'].includes(f.outcome)),
      p = (f) => f.percent / 100,
      y = (f) => +(f.outcome === 'yes'),
      avg = (xs, fn) => xs.reduce((a, x) => a + fn(x), 0) / xs.length;
    const bins = Array.from({ length: 5 }, (_, i) => rated.filter((f) => Math.min(4, Math.floor(p(f) * 5)) === i));
    show(
      'Brier Calibration Log',
      `<p>Evaluates your pre-registered subjective probabilities separately from graph scores (benchmark examples excluded). ${rated.length} resolved · ${data.filter((f) => !f.outcome).length} open · ${data.filter((f) => f.outcome === 'unknown').length} indeterminate.</p>
      ${
        rated.length
          ? `<div class="miniStat"><strong>Mean Brier score: ${fmt(avg(rated, (f) => (p(f) - y(f)) ** 2), 4)}</strong> <span class="smalltxt">(uniform 50% baseline = 0.2500; lower is better calibrated)</span></div>
             <div class="tablewrap"><table><thead><tr><th>Bin</th><th class="num">n</th><th class="num">Mean forecast</th><th class="num">Empirical rate</th></tr></thead><tbody>${bins
               .map(
                 (xs, i) =>
                   `<tr><td>${i * 20}–${i === 4 ? 100 : i * 20 + 19}%</td><td class="num">${xs.length}</td><td class="num">${xs.length ? (avg(xs, p) * 100).toFixed(1) + '%' : '—'}</td><td class="num">${xs.length ? (avg(xs, y) * 100).toFixed(1) + '%' : '—'}</td></tr>`,
               )
               .join('')}</tbody></table></div>`
          : '<div class="tip">Lock a probability on any saved candidate pair and record its outcome to populate calibration bins.</div>'
      }`,
      true,
    );
  },
});
