'use strict';
const label = (n) => n.t || n.l || n.title;
const pairData = () => ({ a: picks[0], b: picks[1], file: result?.file });
const graphBox = (name, legend) =>
  `<div class="plot dotted"><div class="plothead">${legend}</div><div id="canvas" role="img" aria-label="${esc(name)}. Use the lists to explore individual topics."></div><div class="plottools">${ib('Zoom out', 'zoom', 'minus', '0.78')}${ib('Fit graph', 'zoom', 'focus', '0')}${ib('Zoom in', 'zoom', 'plus', '1.28')}</div><div class="hint" id="hover"></div></div>`;
const key = (name, c) => `<span class="key ${c}"><i></i>${esc(name)}</span>`;
function graph(nodes, edges, click) {
  const box = $('#canvas'),
    canvas = document.createElement('canvas');
  box.append(canvas);
  const ctx = canvas.getContext('2d'),
    split = nodes.some((v) => v.c === 'b' || v.c === 'ab'),
    coords = new Map(),
    byid = new Map();
  let k = 1,
    dx = 0,
    dy = 0,
    w = 0,
    h = 0,
    hover = null,
    focus = [],
    drag,
    visible = [],
    shown = [],
    pinned;
  const sectors = { a: [], b: [], ab: [] };
  nodes.forEach((n) => {
    n.degree = 0;
    byid.set(n.id, n);
    n.near = new Set();
  });
  for (const [u, v] of edges) {
    const a = byid.get(u),
      b = byid.get(v);
    if (a && b) {
      a.degree++;
      b.degree++;
      a.near.add(v);
      b.near.add(u);
    }
  }
  function layout() {
    // The list always contains every topic. Rendering an overview is bounded for big folders.
    for (const arr of Object.values(sectors)) arr.length = 0;
    const keep = new Set(focus.flatMap((id) => [id, ...(byid.get(id)?.near || [])]));
    const weight = (n) =>
      focus.includes(n.id) ? 1e7 : keep.has(n.id) ? 1e6 : n.degree + (n.c === 'ab' ? 12 : 0);
    visible = [...nodes].sort((a, b) => weight(b) - weight(a)).slice(0, 180);
    const ids = new Set(visible.map((n) => n.id));
    shown = edges.filter(([u, v]) => ids.has(u) && ids.has(v) && u !== v);
    for (const n of visible) sectors[n.c].push(n);
    for (const [c, arr] of Object.entries(sectors)) {
      const cx = split ? { a: 0.239, b: 0.761, ab: 0.5 }[c] : 0.5;
      arr.forEach((v, i) => {
        const t = i * 2.39996 + (c === 'b' ? 2 : 0.35),
          r = Math.sqrt((i + 0.3) / arr.length);
        v.ax = cx;
        v.x = (cx + Math.cos(t) * r * (split ? 0.195 : 0.38)) * w;
        v.y = (0.5 + 0.376 * Math.sin(t) * r) * h;
        if (c === 'ab') {
          v.x = w * 0.5;
          v.y = h * (0.17 + (0.66 * (i + 0.5)) / arr.length);
        }
      });
    }
    const ideal = Math.max(41, Math.min(123, Math.sqrt((w * h) / Math.max(1, visible.length)) * 0.78));
    const top = 58 + $('.plothead').offsetHeight * 0.65;
    for (let turn = 0; turn < 86; turn++) {
      const heat = 1 - turn / 86;
      for (const a of visible) {
        a.fx = (a.ax * w - a.x) * (a.c === 'ab' ? 0.18 : 0.025);
        a.fy = (h / 2 - a.y) * 0.016;
      }
      for (let i = 0; i < visible.length; i++)
        for (let j = 0; j < i; j++) {
          const a = visible[i],
            b = visible[j],
            x = (a.x - b.x) * 0.65,
            y = a.y - b.y,
            d = Math.sqrt(x * x + y * y) || 1;
          const f = Math.min(0.7, (ideal * ideal * 3.3) / (d * d * d)) + (d < ideal * 0.57 ? 0.08 : 0);
          a.fx += x * f;
          b.fx -= x * f;
          a.fy += y * f;
          b.fy -= y * f;
        }
      for (const [u, v] of shown) {
        const a = byid.get(u),
          b = byid.get(v),
          x = a.x - b.x,
          y = a.y - b.y,
          d = Math.hypot(x, y) || 1;
        const f = ((d - ideal) * 0.045) / d;
        a.fx -= x * f;
        b.fx += x * f;
        a.fy -= y * f;
        b.fy += y * f;
      }
      visible.forEach((v) => {
        const l = split && v.c === 'b' ? 0.537 : 0.07,
          r = split && v.c === 'a' ? 0.463 : 0.93;
        v.x = Math.min(w * r, Math.max(w * l, v.x + Math.max(-14, Math.min(14, v.fx)) * heat));
        v.y = Math.min(h - 62, Math.max(top, v.y + Math.max(-14, Math.min(14, v.fy)) * heat));
      });
    }
    draw();
  }
  function draw() {
    const dark = document.body.classList.contains('dark');
    const colors = dark
      ? { a: '#aba4ff', b: '#4bd3bf', ab: '#ffc76e' }
      : { a: '#6955d9', b: '#118778', ab: '#df8a21' };
    const ink = dark ? '#f4f5ff' : '#263247',
      paper = dark ? '#172331' : '#ffffff';
    ctx.clearRect(0, 0, w, h);
    const hi = new Set(hover ? [hover, ...byid.get(hover).near] : focus);
    for (const n of visible) {
      n.px = w / 2 + (n.x - w / 2) * k + dx;
      n.py = h / 2 + (n.y - h / 2) * k + dy;
      n.radius = Math.min(11, 5 + 1.55 * Math.sqrt(n.degree)) * (nodes.length > 70 ? 0.68 : 1);
    }
    for (const [u, v] of shown) {
      const a = byid.get(u),
        b = byid.get(v),
        on = hi.has(u) && hi.has(v);
      ctx.strokeStyle = on ? colors[a.c] : dark ? '#8295bb' : '#8292b5';
      ctx.globalAlpha = on ? 0.94 : hi.size ? 0.24 : 0.56;
      ctx.lineWidth = on ? 2.6 : 1.3;
      ctx.beginPath();
      ctx.moveTo(a.px, a.py);
      ctx.lineTo(b.px, b.py);
      ctx.stroke();
      if (!split && nodes.length < 60) {
        const t = Math.atan2(b.py - a.py, b.px - a.px),
          x = b.px - (b.radius + 4) * Math.cos(t),
          y = b.py - (b.radius + 4) * Math.sin(t);
        ctx.beginPath();
        for (const s of [-1, 1]) {
          ctx.moveTo(x, y);
          ctx.lineTo(x - 7 * Math.cos(t + s * 0.52), y - 7 * Math.sin(t + s * 0.52));
        }
        ctx.stroke();
      }
    }
    ctx.globalAlpha = 1;
    const boxes = [];
    for (const v of visible) {
      const on = hi.has(v.id),
        r = v.radius;
      ctx.globalAlpha = hi.size && !on ? 0.67 : 1;
      ctx.fillStyle = colors[v.c];
      if (on || v.c === 'ab') {
        ctx.save();
        ctx.globalAlpha = 0.14;
        ctx.beginPath();
        ctx.arc(v.px, v.py, r + 7, 0, 7);
        ctx.fill();
        ctx.restore();
      }
      ctx.beginPath();
      ctx.arc(v.px, v.py, r, 0, 7);
      ctx.fill();
      ctx.strokeStyle = paper;
      ctx.lineWidth = 2;
      ctx.stroke();
      if (v.c === 'ab' || on) {
        ctx.fillStyle = paper;
        ctx.beginPath();
        ctx.arc(v.px, v.py, 2.5, 0, 7);
        ctx.fill();
      }
      boxes.push([v.px - r, v.py - r, v.px + r, v.py + r]);
    }
    ctx.textAlign = 'center';
    for (const v of [...visible].sort((a, b) => Number(hi.has(b.id)) - Number(hi.has(a.id)))) {
      const on = hi.has(v.id),
        t = v.name.length > 22 ? v.name.slice(0, 21) + '…' : v.name;
      ctx.font = `${on || v.c === 'ab' ? 650 : 500} 12px -apple-system,BlinkMacSystemFont,system-ui,sans-serif`;
      const m = ctx.measureText(t).width / 2 + 5,
        x = Math.max(m + 3, Math.min(w - m - 3, v.px)),
        y = v.py + v.radius + 5;
      if (v.px < 0 || v.px > w || y > h || y < 0) continue;
      if (!on && boxes.some(([l, t, r, b]) => x + m > l && x - m < r && y + 18 > t && y < b)) continue;
      boxes.push([x - m, y, x + m, y + 18]);
      ctx.globalAlpha = 1;
      ctx.lineWidth = 4;
      ctx.lineJoin = 'round';
      ctx.strokeStyle = paper;
      ctx.strokeText(t, x, y + 12);
      ctx.fillStyle = ink;
      ctx.globalAlpha = hi.size && !on ? 0.75 : 1;
      ctx.fillText(t, x, y + 12);
    }
    ctx.globalAlpha = 1;
  }
  function size() {
    w = Math.max(200, box.clientWidth);
    h = Math.max(180, box.clientHeight);
    const z = Math.min(2, devicePixelRatio || 1);
    canvas.width = w * z;
    canvas.height = h * z;
    ctx.setTransform(z, 0, 0, z, 0, 0);
    layout();
  }
  const hit = (e) => visible.find((v) => Math.hypot(e.offsetX - v.px, e.offsetY - v.py) < v.radius + 9);
  canvas.onpointerdown = (e) => {
    drag = { x: e.offsetX - dx, y: e.offsetY - dy, u: e.offsetX, v: e.offsetY };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (drag) {
      dx = e.offsetX - drag.x;
      dy = e.offsetY - drag.y;
      draw();
      return;
    }
    const n = hit(e);
    if (hover === n?.id) return;
    hover = n?.id;
    canvas.classList.toggle('point', !!n);
    $('#hover').textContent = n?.name || '';
    draw();
  };
  canvas.onpointerleave = () => {
    hover = null;
    $('#hover').textContent = '';
    draw();
  };
  canvas.onpointercancel = () => {
    drag = null;
  };
  canvas.onpointerup = (e) => {
    const n = hit(e),
      m = drag;
    drag = null;
    hover = null;
    if (m && n && Math.hypot(e.offsetX - m.u, e.offsetY - m.v) < 7) Promise.resolve(click(n)).catch(fail);
    draw();
  };
  const ro = new ResizeObserver(size);
  ro.observe(box);
  size();
  if (nodes.length > 180)
    box.parentElement.insertAdjacentHTML(
      'beforeend',
      '<span class="limit">Overview · 180 of ' + nodes.length + ' nodes</span>',
    );
  return {
    draw,
    destroy: () => ro.disconnect(),
    zoom: (z) => {
      if (!z) {
        dx = dy = 0;
        k = 1;
      } else k = Math.max(0.55, Math.min(k * z, 4));
      draw();
    },
    focus: (ids) => {
      focus = ids;
      hover = null;
      if (ids.some((id) => !visible.find((n) => id === n.id))) layout();
      else draw();
    },
  };
}
let filter = 'matches',
  sel = null,
  term = '',
  indexMap,
  limit = 30;
const modes = {
  matches: 'Shared',
  pairs: 'Bridges',
  similar: 'Wording',
  across: 'Model',
  manual: 'Pick two',
  decisions: 'Reviewed',
};
async function analyze(mode = 'compare', restore = false) {
  if (!picks[0] || !picks[1] || picks[0] === picks[1]) throw Error('Choose two different maps.');
  await waiting(
    mode === 'connect' ? 'Fitting a local link model…' : 'Comparing maps on this device…',
    async () => {
      const r = await api('analyze', { ...pairData(), mode });
      result = r;
      if (!restore) {
        sel = null;
        term = '';
        limit = 30;
        filter =
          mode === 'connect'
            ? 'across'
            : mode === 'similar'
              ? 'similar'
              : entries('matches').length
                ? 'matches'
                : entries('pairs').length
                  ? 'pairs'
                  : entries('similar').length
                    ? 'similar'
                    : 'manual';
      }
      compareView();
    },
  );
}
function entries(k) {
  const r = result,
    a =
      {
        matches: [...r.glue, ...(r.ambiguous || []).map((x) => ({ ...x, uncertain: true }))],
        pairs: r.scored,
        similar: r.similar?.candidates,
        across: r.connect?.items,
        decisions: r.decisions,
        manual: [],
      }[k] || [];
  return a.filter((x) => r.a.nodes[x.a]?.k === 'note' && r.b.nodes[x.b]?.k === 'note');
}
function compareView() {
  let nodes = [],
    edges = [];
  indexMap = { a: [], b: [] };
  const overlaps = new Map(result.glue.map((x) => [x.b, x.a]));
  for (const s of ['a', 'b']) {
    result[s].nodes.forEach((n, i) => {
      if (s === 'b' && overlaps.has(i)) {
        const j = overlaps.get(i);
        indexMap.b[i] = 'a' + j;
        nodes[j].c = 'ab';
        nodes[j].b = i;
        return;
      }
      indexMap[s][i] = s + i;
      nodes.push({ id: s + i, [s]: i, name: label(n), c: s });
    });
    result[s].edges.forEach(([x, y]) => edges.push([indexMap[s][x], indexMap[s][y]]));
  }
  for (const [x, y] of result.links || []) edges.push([indexMap.a[x], indexMap.b[y]]);
  view(
    'explore',
    'Comparison',
    `<div class="between title"><div><div class="over">Explore ${picks.some((id) => brain(id).kind === 'example') ? ' · Includes example data' : ''}</div><h1>Connections</h1></div><div class="row">${btn('Change maps', 'reset', 'swap')}${ib('Refresh comparison', 'refresh', 'rotate')}${btn('Explore the math', 'math', 'graph', 'soft')}</div></div>
 ${result.stale ? '<p class="warn">The inputs changed. Refresh before using these results.</p>' : ''}${result.messages.map((m) => `<p class="warn">${esc(m)}</p>`).join('')}
 <div class="split"><section aria-label="Map of connections" class="panel plotpanel">${graphBox('Comparison between ' + picks.map(bname).join(' and '), key(bname(picks[0]), 'a') + key('Shared', 'ab') + key(bname(picks[1]), 'b'))}
 <div class="plotfoot"><span>${result.a.notes + result.b.notes} topics across two maps · ${result.glue.length} matched nodes</span>${btn('Browse topics', 'mode', 'list', 'plain small', 'manual')}</div></section>
 <section class="panel results" aria-label="Connections"><div id="controls"></div><div id="items"></div></section></div>`,
  );
  work = graph(nodes, edges, (n) => {
    if (n.a != null && n.b != null && result.a.nodes[n.a].k === 'note' && result.b.nodes[n.b].k === 'note') {
      filter = 'matches';
      sel = entries(filter).find((x) => x.a === n.a && x.b === n.b);
      renderList();
    } else {
      const s = n.a != null ? 'a' : 'b';
      if (result[s].nodes[n[s]].k !== 'note') {
        say(n.name + ' · supporting node');
        return;
      }
      if (filter !== 'manual') setMode('manual');
      $('#pick' + s).value = n[s];
      manualPair();
    }
  });
  renderList();
}
function setMode(k) {
  filter = k;
  sel = null;
  term = '';
  limit = 30;
  renderList();
}
const titles = (x) => [label(result.a.nodes[x.a]), label(result.b.nodes[x.b])];
function why(x) {
  if (x.uncertain) return 'Ambiguous name · review before matching';
  if (filter === 'decisions')
    return { same: 'Same topic', related: 'Related topics', no: 'Separate topics' }[x.mark];
  if (filter === 'matches')
    return x.confirmed
      ? 'Confirmed by you'
      : x.kind?.includes('file name')
        ? 'Same topic name'
        : x.kind || 'Shared name';
  if (filter === 'pairs') return 'Via ' + x.through.map((n) => n.l).join(' and ');
  if (filter === 'similar')
    return x.words.length ? 'Shared words · ' + x.words.join(', ') : 'Similar wording';
  if (filter === 'across') return 'Link model · score ' + x.chance;
  return 'Picked together';
}
function renderList() {
  const r = result;
  $('#controls').innerHTML = `<div class="pills">${Object.keys(modes)
    .filter((k) => k !== 'decisions' || r.decisions.length)
    .map((k) =>
      btn(
        modes[k] + (k === 'manual' || (k === 'across' && !r.connect) ? '' : ' ' + entries(k).length),
        'mode',
        '',
        k === filter ? 'active' : '',
        k,
        `aria-pressed="${k === filter}"`,
      ),
    )
    .join('')}</div>`;
  if (sel && filter !== 'manual') {
    detail();
    return;
  }
  const descriptions = {
    matches: 'Names that line up. Check that they mean the same thing.',
    pairs: 'Two topics connected through a common neighbor.',
    similar: 'Different titles with words in common.',
    across: 'Find possible links using the pattern of links inside these maps.',
    manual: 'Choose one topic from each map, here or on the graph.',
    decisions: 'Your choices about which topics belong together.',
  };
  const list = $('#items');
  list.innerHTML = `<p class="smalltxt">${descriptions[filter]}</p>`;
  if (filter === 'manual') {
    list.innerHTML +=
      ['a', 'b']
        .map(
          (s, idx) =>
            `<label>${key(bname(picks[idx]), s)}<select id="pick${s}">${options([['', 'Choose a topic'], ...r[s].nodes.flatMap((n, i) => (n.k === 'note' ? [[i, label(n) + (n.file?.includes('/') ? ' · ' + n.file : '')]] : []))], sel?.[s])}</select></label>`,
        )
        .join('') + '<div id="chosen"></div>';
    for (const s of ['a', 'b']) $('#pick' + s).onchange = manualPair;
    manualPair();
    return;
  }
  work.focus([]);
  if (filter === 'across' && !r.connect) {
    list.innerHTML +=
      '<p>This optional step fits a small model to these two maps. It temporarily treats some similar pairs as shared. It leaves your original maps and decisions alone.</p>' +
      btn('Run link model', 'model', 'graph', 'primary');
    return;
  }
  if (filter === 'similar' && !r.similar) {
    list.innerHTML += btn('Compare wording', 'wording', 'graph', 'soft');
    return;
  }
  if (filter === 'across')
    list.innerHTML += `<details><summary>What did it assume?</summary><p>${r.connect.proposed.length} additional possible matches. Scores are about link patterns, not how well people will work together. ${esc(r.connect.folds_higher ?? 'Unknown')} test folds favored the link model over wording alone.</p><p>Five-fold AUC compares ranking of links within maps. The fitted logistic model uses standardized text cosine with link names removed, resource allocation, and log((degree A + 1) × (degree B + 1)). The wording filter separately uses the original wording baseline.</p><p>Combination · ${esc(r.connect.heldout.combination.join(', '))}<br>Wording · ${esc(r.connect.heldout.wording_alone.join(', '))}</p><details><summary>Fitted coefficients and calibration counts</summary><pre>${esc(JSON.stringify({ training: r.connect.inside, coefficients: r.connect.coefficients, heldOut: r.connect.calibration }, null, 2))}</pre></details>${r.connect.proposed.map((x) => btn(titles(x).join(' ↔ '), 'modelPair', '', 'linebtn', x.n)).join('')}</details>`;
  list.innerHTML += `<input type="search" id="find" placeholder="Filter topics…" aria-label="Filter topics" value="${esc(term)}"><div id="rows"></div>`;
  $('#find').oninput = (e) => {
    term = e.target.value;
    limit = 30;
    rows();
  };
  rows();
}
function rows() {
  const a = entries(filter)
    .map((x, i) => ({ x, i }))
    .filter(({ x }) => [...titles(x), why(x)].join(' ').toLowerCase().includes(term.toLowerCase()));
  $('#rows').innerHTML =
    a
      .slice(0, limit)
      .map(({ x, i }) => {
        const [u, v] = titles(x);
        return `<button class="result" data-act="detail" data-id="${i}"><div class="paths ${filter === 'matches' ? 'gold' : ''}">${ico(u === v ? 'layers' : 'maps', 21)}</div><span><strong>${esc(u)}${u === v ? '' : ' <span class="muted">↔</span> ' + esc(v)}</strong><small>${esc(why(x))}</small></span>${ico('arrow', 16)}</button>`;
      })
      .join('') +
    (a.length > limit ? btn('Show more', 'more', 'down', 'plain') : '') +
    (!a.length
      ? `<div class="empty">${term ? 'No topics match this filter.' : 'No pairs here yet. Try wording or choose two ideas yourself.'}<br>${btn('Pick two topics', 'mode', 'plus', 'plain', 'manual')}</div>`
      : '');
}
function manualPair() {
  const a = $('#picka').value,
    b = $('#pickb').value;
  sel = null;
  $('#chosen').innerHTML = '';
  work.focus([indexMap.a[a], indexMap.b[b]].filter(Boolean));
  if (a !== '' && b !== '') {
    sel = { a: +a, b: +b };
    detail();
  }
}
function selectedCard(x) {
  return state.saved.find((c) =>
    ['a', 'b'].every((s, i) =>
      c.identity.some(([id, k]) => id === picks[i] && k === 'note:' + result[s].nodes[x[s]].file),
    ),
  );
}
function detail() {
  const r = result,
    x = sel,
    card = selectedCard(x),
    decision = r.decisions.find((d) => d.a === x.a && d.b === x.b);
  const t = titles(x),
    ids = [
      indexMap.a[x.a],
      indexMap.b[x.b],
      ...(x.through || []).map((n) => indexMap.a[n.a] || indexMap.b[n.b]),
    ].filter(Boolean);
  work.focus(ids);
  const pane = $(filter === 'manual' ? '#chosen' : '#items');
  const extra =
    filter === 'pairs'
      ? `<p>Each common neighbor contributes 1 divided by its degree. A rare connection counts more.</p>${x.through.map((n) => `<p>${esc(n.l)} · 1 / ${n.links}</p>`).join('')}<p>Resource allocation ${fmt(x.ra)} · Adamic–Adar ${fmt(x.aa)} · Jaccard ${fmt(x.ja)} · common neighbors ${x.shared} · text cosine ${fmt(x.sim)}.</p><p>Adamic–Adar adds 1 / ln(degree + 10⁻⁹) for degrees over one. Jaccard divides the common neighbors by all distinct neighbors.</p>`
      : filter === 'similar'
        ? `<p>Cosine ${x.score} · cutoff ${r.similar.threshold}. Each term count is multiplied by 1 + ln((1 + documents) / (1 + documents containing the term)). Both vectors are normalized before taking their dot product.</p>`
        : filter === 'across'
          ? `<p>Model score ${x.chance}, wording ${x.sim}, shared neighbors ${x.shared}. The model uses held-out links within maps. It has no outcomes about collaborations.</p>`
          : '<p>A match combines nodes for this comparison. Related topics stay separate with a link. Keeping topics separate rules out the match. You can undo these decisions under Reviewed.</p>';
  pane.innerHTML = `${filter !== 'manual' ? btn('All ' + modes[filter].toLowerCase(), 'backList', 'back', 'plain small') : ''}
 <div class="pairinfo">${['a', 'b']
   .map((s, i) => {
     const n = r[s].nodes[x[s]];
     return `<div>${key(bname(picks[i]), s)}<h3>${esc(t[i])}</h3><p>${esc(n.x || 'No description yet.')}</p></div>`;
   })
   .join('')}</div>
 <p class="reason">${esc(why(x))}</p><details><summary>Why this pair?</summary>${plainReason(filter, x, extra)}</details>
 <div class="row pad">${card ? btn('Open saved idea', 'plan', 'saved', 'soft', card.id) : btn('Save idea', 'keep', 'saved', 'primary')}${btn('Pick another pair', 'mode', 'plus', 'plain small', 'manual')}</div>
 <div class="rule"><h4>How do these topics fit?</h4><div class="row">${[['same', 'Same topic'], ['related', 'Related'], ['no', 'Separate'], ...(decision ? [['unmarked', 'Undo']] : [])].map(([k, v]) => btn(v, 'mark', '', decision?.mark === k ? 'active small' : 'small', k)).join('')}</div><p class="smalltxt">Your choice updates this comparison only.</p></div>`;
  if (filter !== 'manual') pane.scrollTop = 0;
}
const fmt = (x) => (x == null ? '—' : Number(x).toFixed(4));
Object.assign(actions, {
  zoom: (id) => work.zoom(+id),
  mode: setMode,
  more: () => {
    limit += 30;
    rows();
  },
  detail: (id) => {
    sel = entries(filter)[+id];
    detail();
  },
  backList: () => {
    sel = null;
    renderList();
  },
  modelPair: (id) => {
    const v = result.connect.proposed.find((x) => x.n === +id);
    sel = { a: v.a, b: v.b };
    filter = 'manual';
    renderList();
  },
  refresh: () => analyze(),
  model: () => analyze('connect'),
  wording: () => analyze('similar'),
  keep: async () => {
    if (result.stale) throw Error('Refresh the comparison first.');
    state.saved = await api('keep', {
      ...pairData(),
      i: sel.a,
      j: sel.b,
      list: filter === 'decisions' ? 'manual' : filter,
      why: why(sel),
      score: sel.score ?? sel.chance ?? '',
    });
    nav();
    detail();
    say('Idea saved. Open it to make a plan.');
  },
  mark: async (mark) => {
    if (result.stale) throw Error('Refresh the comparison first.');
    await api('mark', { ...pairData(), i: sel.a, j: sel.b, mark });
    result.stale = true;
    await analyze();
    if (mark !== 'unmarked') setMode('decisions');
    say(mark === 'unmarked' ? 'Decision cleared' : 'Comparison updated');
  },
});

let study = null,
  mathTab = 'lenses',
  threshold = 0.25,
  alpha = '0.6',
  direction = '0';
const cohort = (k) => ({ a: 'First only', b: 'Second only', shared: 'Shared' })[k];
const countText = (n, a, b) => n + ' ' + (n === 1 ? a : b);
function technicalView() {
  const d = study,
    labels = ['Neighborhoods', 'Wording'],
    n = d.names.length;
  const note = `<p>${n} joined topics · ${d.pairs.length} distinct pairs · ${d.arrows.length} directed links. Counts here cover topics only. A shared topic appears once. Tags and unresolved targets stay out.</p>`;
  const bars = (s, t) => s.bars.filter(([b, e]) => b <= -t && -t < e).length;
  let body = '';
  if (mathTab === 'lenses') {
    const rho = d.rho,
      explain =
        rho == null
          ? 'There are too few pairs or too many identical values for a rank comparison.'
          : Math.abs(rho) < 0.2
            ? 'On this map, similar neighbors and similar wording give quite different rankings.'
            : rho > 0
              ? 'Pairs with more neighbors in common tend to have more similar wording.'
              : 'The two rankings tend to run in opposite directions.';
    body = `<div class="reading"><h3>Do words and links tell the same story?</h3><p>${explain}</p><p>Spearman ρ = ${fmt(rho)} · Pairwise RMS difference = ${fmt(d.rms)}</p></div>
  <h3>Which topics group together?</h3><p>Positive separation means topics in a group resemble each other more than they resemble the rest. Look for agreement across columns.</p>
  <div class="tablewrap" role="region" tabindex="0" aria-label="Calculation results"><table><thead><tr><th>Topic group</th>${labels.map((l) => `<th>${l} · separation / z / p</th>`).join('')}</tr></thead><tbody>
  ${d.separation.map((r) => `<tr><th>${cohort(r.group)} (${r.count})</th>${r.results.map((v) => `<td>${v ? [v.observed, v.z, v.p].map(fmt).join(' / ') : 'Too few topics'}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
  <details><summary>How the two views are built</summary><p>Neighborhoods use the Jaccard similarity of undirected link sets, including relationships you marked. Two empty sets score zero. Wording uses the joint TF-IDF cosine from note titles and bodies. A merged topic adds its two unit vectors and normalizes the sum. Link text may influence both views.</p>
  <p>Spearman ranks use average ranks for ties, at least ten pairs and two varying inputs. RMS is the square root of the mean squared difference across all unordered pairs. A dash means undefined.</p>
  <p>As in consilience-engine, separation is the within-group mean minus the group-to-rest mean. The reference draws 1,000 same-size groups with seed 1. z uses their population standard deviation. p = (1 + number at least as high) / 1,001. The groups come from the maps themselves, so these are exploratory references and can reflect how the maps were built.</p></details>
  <details><summary>Graph burning and block structure</summary><p>Start one new topic per round. Earlier topics spread to their neighbors. Reaching the whole undirected graph takes ${d.burn.exact ? d.burn.b + ' rounds' : 'between ' + d.burn.lower_bound_proved + ' and ' + d.burn.upper_bound + ' rounds'} with a search budget of 40,000 steps. One sequence starts at ${(d.burn.sequence || []).map((i) => esc(d.names[i])).join(' → ')}.</p><p>${d.bic ? 'Degree-corrected block model BIC · one group ' + fmt(d.bic[0]) + ' · groups by map origin ' + fmt(d.bic[1]) + '. Lower is preferred under this model.' : 'Add links to compare block models.'}</p></details>`;
  } else if (mathTab === 'shape') {
    body = `<h3>What stays connected as the cutoff changes?</h3><p>Keep pairs at or above the cutoff. A loop is a route around a gap. When three topics all connect, their triangle fills in. Longer bars show loops that survive more cutoffs.</p>
  <label>Similarity cutoff · <output id="level"></output><input type="range" min="0" max="1" step="0.01" value="${threshold}" id="cut"></label><div id="barcode"></div>
  <div class="reading"><h3>Distance between the two loop diagrams</h3><p>Original ${fmt(d.native)} · After mean-centering ${fmt(d.centered)} · Pairwise RMS ${fmt(d.rms)}</p><p>Centering removes a difference in average similarity. A change in distance shows sensitivity to that choice.</p></div>
  <details><summary>Filtration and bottleneck calculation</summary><p>Adapted from the contact-map audit. Hold vertices fixed and add all unordered edges at −similarity, filling cliques at the last edge. Components follow a spanning forest. H₁ uses triangle boundaries over 𝔽₂. Lifetimes are [birth, death) in negative similarity units. Zero lifetimes are omitted. Bars below 0.0001 can round to zero in this display.</p><p>The bottleneck distance minimizes the largest ℓ∞ displacement under matching, with half-lifetime cost to the diagonal. Centering independently adds each lens’s mean similarity to both interval endpoints. The slider shows the original graphs. A small distance alone cannot validate a pairing.</p>
  ${d.raw.map((s, i) => `<p>${labels[i]} · mean ${fmt(s.mean)} · ${s.bars.map(([b, e]) => `[${fmt(b)}, ${fmt(e)})`).join(', ') || 'no bars'}</p>`).join('')}</details>`;
  } else {
    body = `<h3>What if an idea traveled along the arrows?</h3><p>Each topic passes a chosen fraction of a signal equally to the topics it links to. Try reversing the arrows. These are hypothetical paths, with no observed time series or evidence of influence.</p>`;
    if (d.arrows.length)
      body += `<div class="two"><label>Fraction passed on<select id="alpha">${options(
        [
          ['0.3', '30%'],
          ['0.6', '60%'],
          ['0.9', '90%'],
        ],
        alpha,
      )}</select></label><label>Link direction<select id="direction">${options(
        [
          ['0', 'As drawn'],
          ['1', 'Reversed'],
        ],
        direction,
      )}</select></label></div>
  <div id="spill"></div><details><summary>Two measures of spillover</summary><p>Only explicit note links supply arrows. We merge endpoints, remove loops and duplicate arrows, then build Φᵢⱼ = α / outdegree(j) for j → i. Empty columns are zero. Reversing arrows also recomputes degrees.</p>
  <p>With independent unit innovations, each normalized forecast variance share θᵢⱼ is the sum of squared (Φʰ)ᵢⱼ from h = 0 to 9 divided by the row total. TO is 100 × the off-diagonal column sum. FROM is the corresponding row sum. NET is TO − FROM in percentage points. Total connectedness is the mean FROM. TO can exceed 100 across recipients.</p>
  <p>IRF sums absolute off-diagonal responses down each column of Φʰ for h = 0 through 15. It measures cumulative transfer in signal units. This uses two calculations from the contagion work with a hypothetical network in place of a fitted one. A high score is no guarantee of impact.</p></details>`;
    else
      body +=
        '<p class="tip">Draw links between topics to try this. Shared names and similar wording supply no arrows.</p>';
  }
  show(
    'Explore the math',
    `<div class="pills">${[
      ['lenses', 'Words & links'],
      ['shape', 'Loops & gaps'],
      ['spread', 'What spreads?'],
    ]
      .map(([k, l]) =>
        btn(l, 'mathTab', '', mathTab === k ? 'active' : '', k, `aria-pressed="${mathTab === k}"`),
      )
      .join(
        '',
      )}</div>${mathSwitch()}${glossary()}${note}${body}<div class="row">${btn('Download calculations', 'saveMath', 'download', 'plain')}<small>Includes topic names and links</small></div>`,
    true,
  );
  function diagram() {
    $('#level').textContent = threshold.toFixed(2);
    let y = 17;
    let svg = '<text x="136" y="13">1.0</text><text x="392" y="13">0.5</text><text x="637" y="13">0</text>';
    $('#barcode').innerHTML =
      '<div class="two">' +
      d.raw
        .map((s, i) => {
          const h0 = n - s.merges.filter((t) => t <= -threshold).length;
          svg += `<text x="0" y="${y + 14}">${labels[i]}</text>`;
          y += 12;
          for (const [b, e] of s.bars) {
            svg += `<line class="${i ? 'txt' : ''}" y1="${y}" y2="${y}" x1="${140 + (1 + b) * 500}" x2="${140 + (1 + e) * 500}"/>`;
            y += 6;
          }
          y += 15;
          return `<div><strong>${labels[i]}</strong><p>${countText(h0, 'component', 'components')} · ${countText(bars(s, threshold), 'loop', 'loops')}</p></div>`;
        })
        .join('') +
      '</div>';
    let x = 140 + (1 - threshold) * 500;
    $('#barcode').innerHTML +=
      `<svg class="axis" viewBox="0 0 660 ${y}" aria-hidden="true">${svg}<line class="guidebar" y1="18" y2="${y}" x1="${x}" x2="${x}"/></svg>`;
  }
  function renderSpill() {
    const scene = d.scenarios[alpha][+direction],
      order = d.names.map((_, i) => i).sort((a, b) => scene.net[b] - scene.net[a]);
    $('#spill').innerHTML =
      `<div class="reading"><h3>Total connectedness · ${fmt(scene.total)}%</h3><p>Positive net values indicate a sender. Negative values indicate a receiver.</p></div><div class="tablewrap" role="region" tabindex="0" aria-label="Calculation results"><table><thead><tr><th>Topic</th><th>Links out</th><th>TO</th><th>FROM</th><th>NET</th><th>IRF</th></tr></thead><tbody>${order.map((i) => `<tr><th>${esc(d.names[i])}</th><td>${scene.degree[i]}</td>${['to', 'received', 'net', 'irf'].map((k) => '<td>' + fmt(scene[k][i]) + '</td>').join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  if ($('#cut')) {
    $('#cut').oninput = (e) => {
      threshold = +e.target.value;
      diagram();
    };
    diagram();
  }
  if ($('#alpha')) {
    $('#alpha').onchange = (e) => {
      alpha = e.target.value;
      renderSpill();
    };
    $('#direction').onchange = (e) => {
      direction = e.target.value;
      renderSpill();
    };
    renderSpill();
  }
}
actions.math = async () => {
  study = await waiting('Checking both views of these topics…', () => api('methods', pairData()));
  mathTab = 'lenses';
  overview = true;
  threshold = 0.25;
  alpha = '0.6';
  direction = '0';
  chosenPair = -1;
  sender = -1;
  mathView();
};
actions.mathTab = (id) => {
  mathTab = id;
  mathView();
};
actions.saveMath = () =>
  download(
    'Callosum-calculations.json',
    JSON.stringify(
      {
        schema: 'callosum-math/1',
        comparison: result.file,
        ids: 'zero-based in names',
        pairs: 'i, j, Jaccard, text cosine',
        raw: 'Jaccard then text, negative similarity',
        scenarios: 'as drawn then reversed, H=10, IRF through 15',
        ...study,
        examples: undefined,
      },
      null,
      2,
    ),
    'application/json',
  );
