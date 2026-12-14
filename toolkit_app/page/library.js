'use strict';
let openID,
  activeMap,
  editing,
  importNotes,
  slot = '',
  planID;
const head = (tag, title, buttons = '') =>
  `<div class="between title"><div><div class="over">${esc(tag)}</div><h1>${esc(title)}</h1></div><div class="row">${buttons}</div></div>`;
const formEnd = (label, action, id = '') =>
  `<div class="row end pad">${btn('Cancel', 'close', '', 'plain')}${btn(label, action, 'tick', 'primary', id, 'data-submit')}</div>`;
function library() {
  view(
    'maps',
    'My maps',
    head(
      'Workspace',
      'My maps',
      btn('Import', 'import', 'upload') +
        btn('Make a map', 'create', 'plus', 'primary'),
    ) +
      (state.brains.length
        ? `<div class="grid">${state.brains
            .map(
              (
                b,
              ) => `<section class="panel card"><div class="between">${key(kind(b), b.kind === 'example' ? 'b' : 'a')}${ib('Rename ' + b.name, 'rename', 'edit', b.id)}</div>
 <h2>${esc(b.name)}</h2><p>${b.available ? b.count + ' topic' + (b.count === 1 ? '' : 's') : 'Folder unavailable'}</p>
 <div class="row">${btn('Open map', 'map', 'maps', 'soft', b.id)}${btn('Compare', 'use', 'swap', 'plain', b.id)}${btn('Archive', 'archive', '', 'small plain subtle', b.id)}</div></section>`,
            )
            .join('')}</div>`
        : `<section class="empty panel"><h2>Start with what interests you</h2><p>Write a few topics, then link any two. A map could be a garden plan, a skill swap or a collection of research notes.</p>${btn('Make your first map', 'create', 'plus', 'primary')} ${btn('Try the example', 'example', 'play', 'plain')}</section>`) +
      (state.archived.length
        ? `<details><summary>Archived maps (${state.archived.length})</summary><p>Archived maps stay in this workspace. Restore them to explore or compare again.</p>${state.archived.map((b) => btn('Restore ' + b.name, 'restore', 'rotate', 'linebtn', b.id)).join('')}</details>`
        : ''),
  );
}
async function created(b, stay = false) {
  if (!b || b.cancelled) return;
  closeBox();
  await sync();
  result = null;
  if (slot !== '') {
    if (picks[1 - slot] === b.id) throw Error('That map is already selected.');
    picks[+slot] = b.id;
  }
  if (stay || slot === '') await openMap(b.id);
  else start();
}
async function openMap(id, find = '') {
  const b = brain(id),
    r = await api('map', { id });
  openID = id;
  activeMap = r;
  view(
    'maps',
    b.name,
    head(
      kind(b),
      b.name,
      (b.kind !== 'linked' && r.notes.length > 1 ? btn('Find links', 'mentions', 'maps') : '') +
        btn('Share selection', 'share', 'share') +
        btn('Compare', 'use', 'swap', 'soft', id) +
        (b.kind !== 'linked' ? btn('Add topic', 'addTopic', 'plus', 'primary') : ''),
    ) +
      `<div class="split"><section class="panel plotpanel" aria-label="Topic map">${graphBox(b.name, key(b.name, 'a'))}<div class="plotfoot"><span>${countText(r.notes.length, 'topic', 'topics')} · ${countText(r.edges.length, 'link', 'links')}</span>${btn('All maps', 'allMaps', 'back', 'plain small')}</div></section>
 <section class="panel results"><div id="controls"><h2>Topics</h2><p class="smalltxt">${b.kind === 'linked' ? 'View notes from this read-only folder.' : 'Open a topic to write a note or link it to another topic.'}</p><input id="mapSearch" type="search" placeholder="Find a topic…" aria-label="Find a topic" value="${esc(find)}"></div><div id="items"></div></section></div>`,
  );
  work = graph(
    r.notes.map((n, i) => ({ name: n.title, c: 'a', id: 'n' + i, index: i })),
    r.edges.map(([i, j]) => ['n' + i, 'n' + j]),
    (n) => editNote(n.index),
  );
  let take = 60;
  function render() {
    const rows = r.notes.flatMap((n, i) =>
      n.title.toLowerCase().includes($('#mapSearch').value.toLowerCase()) ? [[i, n]] : [],
    );
    $('#items').innerHTML =
      rows
        .slice(0, take)
        .map(
          ([i, n]) =>
            `<button class="result" data-act="editTopic" data-id="${i}"><span><strong>${esc(n.title)}</strong><small>${esc(n.text || 'No note yet')}</small></span>${ico(b.kind === 'linked' ? 'arrow' : 'edit', 16)}</button>`,
        )
        .join('') +
      (rows.length > take ? '<button id="moreNotes">Show more</button>' : '') +
      (rows.length ? '' : '<p>No matching topics.</p>');
    if ($('#moreNotes'))
      $('#moreNotes').onclick = () => {
        take += 60;
        render();
      };
  }
  $('#mapSearch').oninput = () => {
    take = 60;
    render();
  };
  render();
}
async function editNote(i) {
  const b = brain(openID),
    locked = b.kind === 'linked',
    n = activeMap.notes[i];
  editing = n ? await api('note', { id: openID, file: n.file }) : { file: '', body: '', title: '' };
  const links = activeMap.edges.filter((e) => e[0] === i).map((e) => e[1]);
  if (n) work.focus(['n' + i, ...links.map((j) => 'n' + j)]);
  show(
    n ? n.title : 'Add a topic',
    `<form>${n ? '' : `<label>Topic name<input type="text" id="topicName" maxlength="120" autofocus required></label>`}
 <label>Note<textarea id="noteText" rows="7" ${locked ? 'readonly' : n ? 'autofocus' : ''} placeholder="What do you want to remember or share?">${esc(editing.body)}</textarea></label>
 <p class="smalltxt">${locked ? 'Read-only · change this note in its original folder.' : 'Select a topic to add a link. To remove a link, delete its [[brackets and text]] in the note.'}</p>
 ${!locked && activeMap.notes.length > Number(!!n) ? `<div class="row stretch"><select id="dest" aria-label="Link to a topic">${options([['', 'Choose another topic'], ...activeMap.notes.flatMap((v, j) => (j === i ? [] : [[j, v.title]]))], '')}</select>${btn('Add link', 'addLink', 'plus', 'soft')}</div>` : ''}
 ${links.length ? `<p class="smalltxt">Saved links · ${links.map((j) => esc(activeMap.notes[j].title)).join(' · ')}</p>` : ''}
 ${locked ? btn('Done', 'close', '', 'primary') : formEnd('Save topic', 'saveTopic')}</form>`,
  );
}
function sharing() {
  const r = activeMap;
  show(
    'Share selected topics',
    `<p>Choose what leaves this device. The file includes the map name, selected topic titles and links between them. Check for personal details before sending it.</p><label>Shared map name<input id="shareName" maxlength="120" value="${esc(bname(openID))}"></label>
 <div class="between"><strong>Topics</strong><div>${btn('All', 'shareSelect', '', 'plain small', 'all')}${btn('None', 'shareSelect', '', 'plain small', 'none')}</div></div><div class="checks">${r.notes.map((n, i) => `<label><input type="checkbox" value="${i}">${esc(n.title)}</label>`).join('')}</div><p class="smalltxt" id="shareInfo" role="status"></p>
 <details><summary>Preview exactly what’s included</summary><pre id="preview"></pre></details>${btn('Download selected map', 'shareNow', 'download', 'primary')}`,
  );
  modal.oninput = sharePreview;
  sharePreview();
}
function sharePreview() {
  if (!$('#shareName')) return;
  const ids = $$('.checks input:checked').map((b) => +b.value),
    ix = new Map(ids.map((id, i) => [id, i]));
  const obj = {
    format: 'callosum-map/1',
    name: $('#shareName').value.trim(),
    topics: ids.map((i) => activeMap.notes[i].title),
    links: activeMap.edges.filter(([a, b]) => ix.has(a) && ix.has(b)).map(([a, b]) => [ix.get(a), ix.get(b)]),
  };
  $('#shareInfo').textContent =
    `${obj.topics.length} topics · ${obj.links.length} links · no notes or folder paths`;
  $('#preview').textContent = JSON.stringify(obj, null, 2);
  return obj;
}
function importMap(i) {
  slot = i;
  importNotes = null;
  show(
    'Import a map or notes',
    `<p>Drop one Callosum map or several text and Markdown notes below. Pick the files to copy. For a spreadsheet, choose Make a map → Spreadsheet.</p><div class="drop"><label>Choose files or drag them here<input type="file" id="source" accept=".json,.md,.txt" multiple></label><label>Or select a folder of notes<input type="file" id="tree" webkitdirectory multiple></label><small>Callosum copies only selected .md and .txt files from a folder. It leaves the originals alone.</small></div><label>New map name<input id="mapName" maxlength="120" placeholder="Name this copy"></label><div id="importInfo"></div>${formEnd('Import map', 'doImport')}`,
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
      if (!fs.length) throw Error('No text notes found. Try .md or .txt files.');
      if (folder) $('#mapName').value = fs[0].webkitRelativePath.split('/')[0];
      if (fs.length === 1 && fs[0].size > 12500000) throw Error('Choose files under 12 MB in total.');
      if (fs.length === 1 && /\.json$/i.test(fs[0].name)) {
        const r = JSON.parse(await fs[0].text());
        if (job !== loadID || !drop.isConnected) return;
        if (
          r.format !== 'callosum-map/1' ||
          !Array.isArray(r.topics) ||
          !Array.isArray(r.links) ||
          !r.topics.every((t) => typeof t === 'string' && t.length <= 120)
        )
          throw Error('Choose a Callosum map file.');
        const notes = r.topics.map((title) => ({ title, body: '' }));
        for (const e of r.links) {
          if (
            !Array.isArray(e) ||
            e.length !== 2 ||
            !e.every((i) => Number.isInteger(i) && notes[i]) ||
            e[0] === e[1]
          )
            throw Error('A link points to an unknown topic.');
          notes[e[0]].body += '[[' + notes[e[1]].title + ']]\n';
        }
        $('#mapName').value = String(r.name || 'Imported map');
        importNotes = notes;
      } else {
        if (!fs.every((f) => /\.(md|txt)$/i.test(f.name)))
          throw Error('Import a single map, or choose .txt and .md files.');
        importNotes = fs;
        $('#importInfo').innerHTML =
          `<div class="between"><strong>${fs.length} notes available</strong><div>${btn('All', 'shareSelect', '', 'plain small', 'all')}${btn('None', 'shareSelect', '', 'plain small', 'none')}</div></div><div class="checks">${fs.map((f, i) => `<label><input type="checkbox" value="${i}" ${folder ? '' : 'checked'}>${esc(f.webkitRelativePath || f.name)}</label>`).join('')}</div><p class="smalltxt">Each selected filename becomes one topic. Choose distinct names. Links in note text stay in the copy.</p>`;
        return;
      }
      $('#importInfo').innerHTML =
        `<p>${importNotes.length} topics · ${importNotes.reduce((t, n) => t + n.body.split('\n').length - 1, 0)} links</p><details><summary>Review topics and links</summary><pre>${esc(importNotes.map((n) => n.title + ' ' + n.body).join('\n'))}</pre></details>`;
    } catch (err) {
      fail(err);
    }
  }
}
Object.assign(actions, {
  import: importMap,
  doImport: async () => {
    if (!importNotes) throw Error('Choose a file to import.');
    let notes = importNotes;
    const name = $('#mapName').value;
    if ($('#importInfo .checks')) {
      const fs = $$('#importInfo input:checked').map((el) => importNotes[+el.value]);
      if (!fs.length) throw Error('Choose at least one note.');
      if (fs.reduce((s, f) => s + f.size, 0) > 12000000) throw Error('Choose notes under 12 MB in total.');
      notes = await Promise.all(
        fs.map(async (f) => ({ title: f.name.replace(/\.[^.]+$/, ''), body: await f.text() })),
      );
    }
    await created(await api('create', { notes, name }));
  },
  map: (openID) => openMap(openID),
  allMaps: () => go('maps'),
  archive: async (id) => {
    state = await api('archive', { id, hide: true });
    if (picks.includes(id)) {
      result = null;
      picks = picks.map((k) => (k === id ? '' : k));
    }
    library();
    say('Map archived. You can restore it below.');
  },
  restore: async (id) => {
    state = await api('archive', { id, hide: false });
    library();
    say('Map restored');
  },
  rename: (id) =>
    show(
      'Rename map',
      `<form><label>Map name<input value="${esc(bname(id))}" id="newName" maxlength="120" autofocus></label>${formEnd('Save', 'renamed', id)}</form>`,
    ),
  renamed: async (id) => {
    state = await api('rename', { id, name: $('#newName').value });
    closeBox();
    library();
  },
  use: (id) => {
    if (!brain(id).available) throw Error('Reconnect this folder first.');
    if (!picks.includes(id)) {
      picks = picks[0] && !picks[1] ? [picks[0], id] : [id, ''];
    }
    start();
  },
  addTopic: () => editNote(-1),
  editTopic: (id) => editNote(+id),
  addLink: () => {
    const d = $('#dest').value;
    if (!d) throw Error('Choose a topic to connect.');
    const link = '[[' + activeMap.notes[+d].file.replace(/\.md$/i, '') + ']]',
      box = $('#noteText');
    if (!box.value.includes(link)) box.value += (box.value ? '\n' : '') + link;
    $('#dest').value = '';
    box.focus();
  },
  saveTopic: async () => {
    await api('edit-note', {
      ...editing,
      id: openID,
      title: $('#topicName')?.value || editing.title,
      body: $('#noteText').value,
    });
    closeBox();
    result = null;
    await sync();
    await openMap(openID);
    say('Topic saved');
  },
  share: sharing,
  shareSelect: (id) => {
    $$('.checks input').forEach((b) => (b.checked = id === 'all'));
    sharePreview();
  },
  shareNow: () => {
    const m = sharePreview();
    if (!m.topics.length || !m.name) throw Error('Choose a name and at least one topic.');
    if (new Set(m.topics.map((t) => t.trim().toLowerCase())).size !== m.topics.length)
      throw Error('Choose only one topic for each title.');
    download(fname(m.name) + '.callosum.json', $('#preview').textContent, 'application/json');
    closeBox();
    say('Map ready to share');
  },
});

const pin = (id) => state.saved.find((c) => c.id === id),
  forecast = (id) => state.forecasts.find((f) => f.id === id);
const pairName = (c) => (c.titles[0] === c.titles[1] ? c.titles[0] : c.titles.join(' ↔ '));
function savedView() {
  view(
    'saved',
    'Saved',
    head(
      'Together',
      'Saved ideas',
      btn('Review forecasts', 'forecasts', 'graph') + btn('Explore maps', 'explore', 'explore', 'primary'),
    ) +
      (!state.saved.length
        ? `<div class="panel empty"><h2>Keep a promising connection here</h2><p>Pick a pair in Explore and save it. You can add a plan, share it or track a 14-day first step.</p>${btn('Explore maps', 'explore', 'arrow', 'soft')}</div>`
        : `<div class="grid">${state.saved.map((c) => `<section class="panel card"><div class="between">${key(c.date.slice(0, 10), 'b')}${forecast(c.id) ? '<small>' + esc(forecast(c.id).outcome || 'Follow up by ' + forecast(c.id).due) + '</small>' : ''}</div><h2>${esc(pairName(c))}</h2><p>${esc(c.note || c.why)}</p><div class="row">${btn('Open idea', 'plan', 'edit', 'soft', c.id)}${researchEnabled() ? btn('Research', 'fromPair', 'research', 'plain', c.id) : ''}</div></section>`).join('')}</div>`),
  );
}
function plan(id) {
  planID = id;
  const c = pin(id),
    f = forecast(id);
  show(
    pairName(c),
    `<p>${esc(c.brains.map(bname).join(' · '))}</p><p class="reason">${esc(c.why)}</p><label>What could we try together?<textarea id="planText" rows="5" placeholder="Write one concrete step, who will do it and when.">${esc(c.note)}</textarea></label>
 <div class="row">${btn('Save plan', 'savePlan', 'tick', 'primary')}${btn('Download plan', 'planFile', 'download')}${researchEnabled() ? btn('Start research', 'fromPair', 'research', 'plain', id) : btn('Enable Research mode', 'enableResearch', 'research', 'plain small', id)}</div>
 <details ${f ? 'open' : ''}><summary>${f ? 'Follow up on our prediction' : 'Optional · make a prediction'}</summary><p>Will we complete the first step together by the end of ${f ? esc(f.due) : 'the next 14 days'}?</p>
 ${
   f
     ? `<p>Forecast ${f.percent}% · recorded ${esc(f.date)}</p><blockquote>${esc(f.plan)}</blockquote>${f.outcome ? '<p>Recorded outcome · ' + esc(f.outcome) + '</p>' : `<p>Only count steps completed by the date above. The outcome is final.</p><div class="row">${btn('Yes', 'outcome', 'tick', 'soft', 'yes')}${state.today > f.due ? btn('No', 'outcome', '', '', 'no') : ''}${btn('Unknown', 'outcome', '', 'plain', 'unknown')}</div>`}`
     : `<p class="smalltxt">Your own estimate. Record this before you start. The original plan and forecast stay fixed for follow-up.</p><label>Chance of finishing (%)<input type="number" id="percent" min="0" max="100" placeholder="0 to 100"></label>${btn('Save plan & lock forecast', 'forecast', 'graph', 'soft')}`
 }</details>
 <div class="between">${btn('Remove from saved', 'remove', '', 'plain small danger', id)}${btn('Close', 'close', '', 'plain')}</div>`,
  );
}
function forecastStats() {
  const data = state.forecasts.filter((f) => !f.example),
    rated = data.filter((f) => ['yes', 'no'].includes(f.outcome)),
    p = (f) => f.percent / 100,
    y = (f) => +(f.outcome === 'yes'),
    avg = (xs, fn) => xs.reduce((a, x) => a + fn(x), 0) / xs.length;
  const bins = Array.from({ length: 5 }, (_, i) =>
    rated.filter((f) => Math.min(4, Math.floor(p(f) * 5)) === i),
  );
  show(
    'How did our forecasts do?',
    `<p>Did we finish our first step together by the deadline? Your estimates are kept separate from graph scores. Example maps are excluded.</p>
 <p>${rated.length} scored · ${data.filter((f) => !f.outcome).length} open · ${data.filter((f) => f.outcome === 'unknown').length} unknown · ${state.forecasts.length - data.length} examples</p>
 ${
   rated.length
     ? `<h3>Brier score · ${fmt(avg(rated, (f) => (p(f) - y(f)) ** 2))}</h3><p>Mean squared error of your probabilities. Lower is better. A fixed 50% guess scores 0.25.</p>
 <table><thead><tr><th>Range</th><th>Count</th><th>Mean guess</th><th>Finished</th></tr></thead><tbody>${bins.map((xs, i) => `<tr><td>${i * 20}–${i === 4 ? 100 : i * 20 + 19}%</td><td>${xs.length}</td><td>${xs.length ? Math.round(avg(xs, p) * 100) + '%' : '—'}</td><td>${xs.length ? Math.round(avg(xs, y) * 100) + '%' : '—'}</td></tr>`).join('')}</tbody></table><p>Few plans, unresolved outcomes and selective follow-up can make these rates misleading.</p>`
     : '<p>Open a saved idea, write a first step and record your own probability. Return to the idea later to log the outcome.</p>'
 }`,
  );
}
async function savePlan() {
  state.saved = await api('annotate', { id: planID, note: $('#planText').value });
  if (current === 'saved') savedView();
}
Object.assign(actions, {
  explore: () => go('explore'),
  plan,
  savePlan: async () => {
    await savePlan();
    closeBox();
    say('Plan saved');
  },
  planFile: () => {
    const c = pin(planID);
    download(fname(pairName(c)) + '.md', '# ' + pairName(c) + '\n\n' + $('#planText').value + '\n');
  },
  remove: (id) =>
    show(
      'Remove this idea?',
      `<p>${esc(pairName(pin(id)))} will leave Saved. Local history, past outcomes and research records remain.</p>${formEnd('Remove idea', 'unkeep', id)}`,
    ),
  unkeep: async (id) => {
    state.saved = await api('unkeep', { id });
    closeBox();
    nav();
    if (current === 'saved') savedView();
    else detail();
  },
  forecasts: forecastStats,
  forecast: async () => {
    const p = $('#percent');
    if (!p.value || !p.checkValidity()) throw Error('Give a whole percentage from 0 to 100.');
    await savePlan();
    state = await api('forecast', { id: planID, percent: +p.value });
    if (current === 'saved') savedView();
    plan(planID);
  },
  outcome: async (outcome) => {
    await savePlan();
    state = await api('outcome', { id: planID, outcome });
    if (current === 'saved') savedView();
    plan(planID);
  },
});

let suggestions;
actions.mentions = async () => {
  suggestions = await waiting('Looking for topic names in these notes…', () =>
    api('mentions', { id: openID }),
  );
  show(
    'Find links in your notes',
    `<p>Review mentions of other topic names, ignoring case. Existing links and fenced code are skipped. Only titles with at least three characters are considered. A mention can be a coincidence.</p>
 ${
   suggestions.rows.length
     ? `<p>Choose the links to append to the original notes in this map. Original sentences stay intact. ${suggestions.more ? 'Showing the first 80 suggestions. Run again after adding links.' : ''}</p><div class="checks mentions">${suggestions.rows.map((r, i) => `<label><input type="checkbox" value="${i}"><span><strong>${esc(r.source)} → ${esc(r.target)}</strong><small>${esc(r.left)}<mark>${esc(r.word)}</mark>${esc(r.right)}</small></span></label>`).join('')}</div>${formEnd('Add selected links', 'addMentions')}`
     : '<div class="tip">No new mentions found. Open a topic to add a link yourself.</div>'
 }`,
    true,
  );
};
actions.addMentions = async () => {
  const indices = $$('.mentions input:checked').map((b) => +b.value);
  const { added } = await api('add-mentions', { id: openID, indices, revision: suggestions.revision });
  closeBox();
  result = null;
  await openMap(openID);
  say(countText(added, 'link', 'links') + ' added');
};
