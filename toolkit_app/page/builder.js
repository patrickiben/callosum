'use strict';
// A local draft only. Reuse the same parsed object for the preview and the files.
let mode = 'outline',
  draftMap,
  readyNotes;
function splitCells(line, delim) {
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
  if (quoted) throw Error('Keep each spreadsheet row on one line and check its quotes.');
  return [...row, cell.trim()];
}
function buildTopics(type, raw, answers = []) {
  const notes = new Map(),
    links = [],
    unique = new Set();
  let reused = 0;
  function topic(name, body = '') {
    name = name.normalize('NFC').trim().replace(/\s+/g, ' ');
    if (
      !name ||
      name.startsWith('.') ||
      /[\\/\[\]#|:*?"<>]/.test(name) ||
      name.length > 120 ||
      new TextEncoder().encode(name).length > 220
    )
      throw Error('Give each topic a short file-friendly name. Check “' + name.slice(0, 55) + '”.');
    const key = name.toLowerCase();
    if (notes.has(key)) reused++;
    else notes.set(key, { title: name, body: '', out: [] });
    const note = notes.get(key);
    if (body) {
      if (body.includes('[['))
        throw Error(
          'Use arrows between topics in this builder. Import existing Markdown files to keep bracket links.',
        );
      if (note.body && note.body !== body) throw Error('Use one description for “' + name + '”.');
      note.body = body;
    }
    return note;
  }
  function link(a, b, kind = '') {
    if (a === b) throw Error('A topic points to itself. Check “' + a.title + '”.');
    if (kind.includes('[[')) throw Error('Use a short relationship label without brackets.');
    const k = JSON.stringify([a.title, b.title, kind]);
    if (unique.has(k)) return;
    unique.add(k);
    links.push([a.title, b.title, kind]);
    a.out.push((kind ? kind + ' ' : '') + '[[' + b.title + ']]');
  }
  if (type === 'guided') {
    if (!answers.some((x) => x.trim())) return null;
    if (!answers[0]?.trim()) throw Error('Start with a person, group or project in the first box.');
    const root = topic(answers[0]);
    for (let i = 1; i < answers.length; i++) {
      const phrase = ['', 'Interested in', 'Can offer', 'Wants to learn', 'Could try'][i];
      for (const s of answers[i].split(/[,\n]/).filter((x) => x.trim())) link(root, topic(s), phrase);
    }
  } else {
    const lines = raw
      .replace(/^\uFEFF/, '')
      .split(/\r?\n/)
      .filter((s) => s.trim());
    if (!lines.length) return null;
    const trail = [];
    for (const [i, line] of lines.entries()) {
      if (type === 'table') {
        const row = splitCells(line, lines[0].includes('\t') ? '\t' : ',');
        if (i === 0 && /^(source|from|topic 1)$/i.test(row[0]) && /^(target|to|topic 2)$/i.test(row.at(-1)))
          continue;
        if (![2, 3].includes(row.length))
          throw Error('Row ' + (i + 1) + ' needs two columns, or three with a relationship in the middle.');
        link(topic(row[0]), topic(row.at(-1)), row.length === 3 ? row[1] : '');
        continue;
      }
      const depth = line.match(/^\s*/)[0].replaceAll('\t', '  ').length;
      const sequence = line
        .trim()
        .replace(/^(?:[-*+•]|\d+[.)])\s+/, '')
        .split(/\s*(?:->|→|=>)\s*/);
      while (trail.length && trail.at(-1).depth >= depth) trail.pop();
      let last = trail.at(-1)?.note;
      for (const s of sequence) {
        const [title, ...desc] = s.split(/\s+[-–—]\s+/);
        const n = topic(title, desc.join(' — ').trim());
        if (last) link(last, n);
        last = n;
      }
      trail.push({ note: last, depth });
    }
  }
  if (!notes.size) return null;
  const rows = [...notes.values()].map(({ title, body, out }) => ({
    title,
    body: [body, ...out].filter(Boolean).join('\n'),
  }));
  return { notes: rows, links, reused };
}
const mapTabs = [
  ['outline', 'List or outline'],
  ['guided', 'Answer prompts'],
  ['table', 'Spreadsheet'],
];
function makeMap(i) {
  slot = i;
  mode = 'outline';
  draftMap = { outline: '', guided: ['', '', '', '', ''], table: '' };
  show(
    'Make a map',
    `<form><label>Map name<input id="mapName" required maxlength="120" placeholder="e.g. Sam’s interests" autofocus></label><div class="pills" id="mapTabs"></div>
 <div class="builder"><div id="composer"></div><div class="tip" id="previewMap"></div></div>
 <div class="row between"><small>Private until you choose to share a file.</small>${formEnd('Create map', 'createNow')}</div></form>`,
    true,
  );
  composer();
}
function composer() {
  $('#mapTabs').innerHTML = mapTabs
    .map(([k, name]) =>
      btn(name, 'mapMode', '', mode === k ? 'active' : '', k, `aria-pressed="${k === mode}"`),
    )
    .join('');
  const guided = mode === 'guided',
    sheet = mode === 'table';
  $('#composer').innerHTML = guided
    ? `<p>Start with one topic. List related ideas separated by commas. Skip any prompts you like.</p>${['Who or what is this about?', 'What interests you?', 'What could you offer?', 'What would you like to learn?', 'What could you try together?'].map((s, i) => `<label>${s}<input class="prompt" value="${esc(draftMap.guided[i])}" placeholder="${['Community garden', 'Plants, cooking', 'Drawing, planning', 'Composting', 'Sunday workshop'][i]}"></label>`).join('')}`
    : `<p>${sheet ? 'Paste two columns from a spreadsheet or choose a CSV or TSV file. A middle column can describe the link.' : 'One topic per line. Indent a line to connect it to the topic above, or use arrows. Add a note with a spaced dash.'}</p>
 <label>${sheet ? 'From → To' : 'Topics'}<textarea id="topics" rows="8" spellcheck="false" placeholder="${sheet ? 'Source&#9;Relationship&#9;Target&#10;Sam&#9;teaches&#9;Music' : 'Outdoors&#10;  Hiking&#10;  Photography - I like shooting on film.&#10;Hiking → Birdwatching → Photography'}">${esc(draftMap[mode])}</textarea></label>
 ${sheet ? '<label>Choose a spreadsheet export<input id="tableFile" type="file" accept=".csv,.tsv,.txt"></label>' : ''}`;
  if ($('#tableFile'))
    $('#tableFile').onchange = async (e) => {
      try {
        const f = e.target.files[0];
        if (!f) return;
        if (f.size > 2000000) throw Error('Choose a table under 2 MB.');
        const text = await f.text();
        if (!e.target.isConnected) return;
        $('#topics').value = text;
        if (!$('#mapName').value) $('#mapName').value = f.name.replace(/\.[^.]+$/, '');
        previewBuilder();
      } catch (e) {
        fail(e);
      }
    };
  $('#composer').oninput = (e) => {
    if (e.target.type !== 'file') previewBuilder();
  };
  previewBuilder();
}
function previewBuilder() {
  if (mode === 'guided') draftMap.guided = $$('.prompt').map((f) => f.value);
  else draftMap[mode] = $('#topics').value;
  const box = $('#previewMap');
  readyNotes = null;
  const save = $('[data-act=createNow]');
  save.disabled = true;
  let r;
  try {
    r = buildTopics(mode, draftMap[mode], draftMap.guided);
  } catch (e) {
    box.innerHTML = `<h3>Check your draft</h3><p role="status">${esc(e.message)}</p>`;
    return;
  }
  if (!r) {
    box.innerHTML = `<h3>Live preview</h3><p>See your topics and links here as you type. Each tab has a separate draft. Only this tab will be saved.</p><div class="sample">${ico('maps', 42)}<p>${mode === 'table' ? 'Sam → Music' : mode === 'guided' ? 'Garden → Composting' : 'Hiking → Birdwatching'}</p><small>Example connection</small></div>`;
    return;
  }
  readyNotes = r.notes;
  save.disabled = false;
  const small = r.notes.slice(0, 16),
    xy = new Map(
      small.map(({ title }, i) => {
        const a = (i * Math.PI * 2) / small.length - 0.7;
        return [title, small.length < 2 ? [136, 82] : [136 + 104 * Math.cos(a), 83 + 62 * Math.sin(a)]];
      }),
    );
  const summary =
    countText(r.notes.length, 'topic', 'topics') + ' · ' + countText(r.links.length, 'link', 'links');
  box.innerHTML = `<h3 role="status">${summary}</h3><svg viewBox="0 0 272 166" class="mini" aria-hidden="true">${r.links
    .filter(([a, b]) => xy.has(a) && xy.has(b))
    .map(
      ([a, b]) =>
        `<line x1="${xy.get(a)[0]}" y1="${xy.get(a)[1]}" x2="${xy.get(b)[0]}" y2="${xy.get(b)[1]}"/>`,
    )
    .join(
      '',
    )}${small.map(({ title }, i) => `<circle cx="${xy.get(title)[0]}" cy="${xy.get(title)[1]}" r="10"/><text x="${xy.get(title)[0]}" y="${xy.get(title)[1] + 4}">${i + 1}</text>`).join('')}</svg>
 ${r.notes.length > 16 ? '<small>First 16 shown above. Full list below.</small>' : ''}<div class="draftList" role="region" tabindex="0" aria-label="Topic and connection preview"><ol>${r.notes.map((n) => `<li>${esc(n.title)}</li>`).join('')}</ol>
 ${r.links.length ? '<h4>Connections</h4>' + r.links.map(([a, b, k]) => `<p>${esc(a)} ${k ? '· ' + esc(k) : ''} → ${esc(b)}</p>`).join('') : '<p>These topics stand alone. You can connect them now or add links later.</p>'}</div>
 ${r.reused ? '<p class="smalltxt">Repeated topic names become one topic. Give unrelated uses different names.</p>' : ''}`;
}
Object.assign(actions, {
  create: makeMap,
  mapMode: (id) => {
    mode = id;
    composer();
  },
  createNow: async () => {
    if (!readyNotes) throw Error('Add topics to the current tab.');
    await created(await api('create', { name: $('#mapName').value, notes: readyNotes }), true);
  },
});
