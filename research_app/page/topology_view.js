'use strict';
let study = null,
  mathTab = 'lenses',
  threshold = 0.25,
  alpha = '0.6',
  direction = '0',
  mathFocus = null,
  mathHops = 2,
  stripLinks = true,
  stripCode = true,
  includeFrontmatter = false,
  extraStopwords = '',
  alphaSweep = true,
  spillSelected = -1;

function resetTopologyState() {
  study = null;
  mathFocus = null;
}

const cohortLabel = (k) => ({ a: 'Vault A only', b: 'Vault B only', shared: 'Glued (shared)' })[k] || k;
const countText = (n, a, b) => `${n} ${n === 1 ? a : b}`;

function spillLayout(n, arrows) {
  const W = 720,
    H = 340,
    deg = Array(n).fill(0);
  for (const [u, v] of arrows) {
    deg[u]++;
    deg[v]++;
  }
  const active = [],
    isolated = [];
  for (let i = 0; i < n; i++) (deg[i] ? active : isolated).push(i);
  const pts = Array.from({ length: n }, () => ({ x: W / 2, y: H / 2, fx: 0, fy: 0 }));
  const rx = W * 0.38,
    ry = (isolated.length ? H - 54 : H) * 0.37,
    cy = isolated.length ? (H - 38) / 2 : H / 2;
  active.forEach((idx, k) => {
    const a = (2 * Math.PI * k) / Math.max(1, active.length) - Math.PI / 2;
    pts[idx].x = W / 2 + rx * Math.cos(a);
    pts[idx].y = cy + ry * Math.sin(a);
  });
  isolated.forEach((idx, k) => {
    pts[idx].x = ((k + 1) * W) / (isolated.length + 1);
    pts[idx].y = H - 20;
  });
  const ideal = Math.max(52, Math.min(116, Math.sqrt((W * H) / Math.max(1, active.length)) * 0.84));
  for (let step = 0; step < 84; step++) {
    const heat = 1 - step / 84;
    for (const i of active) {
      pts[i].fx = (W / 2 - pts[i].x) * 0.015;
      pts[i].fy = (cy - pts[i].y) * 0.019;
    }
    for (let aIdx = 0; aIdx < active.length; aIdx++)
      for (let bIdx = 0; bIdx < aIdx; bIdx++) {
        const a = pts[active[aIdx]],
          b = pts[active[bIdx]],
          dx = a.x - b.x,
          dy = a.y - b.y,
          d = Math.hypot(dx, dy) || 1;
        const f = Math.min(0.85, (ideal * ideal * 2.9) / (d * d * d));
        a.fx += dx * f;
        b.fx -= dx * f;
        a.fy += dy * f;
        b.fy -= dy * f;
      }
    for (const [u, v] of arrows) {
      const a = pts[u],
        b = pts[v],
        dx = a.x - b.x,
        dy = a.y - b.y,
        d = Math.hypot(dx, dy) || 1;
      const f = ((d - ideal) * 0.045) / d;
      a.fx -= dx * f;
      b.fx += dx * f;
      a.fy -= dy * f;
      b.fy += dy * f;
    }
    for (const i of active) {
      pts[i].x = Math.max(58, Math.min(W - 58, pts[i].x + Math.max(-14, Math.min(14, pts[i].fx)) * heat));
      pts[i].y = Math.max(26, Math.min(isolated.length ? H - 56 : H - 30, pts[i].y + Math.max(-14, Math.min(14, pts[i].fy)) * heat));
    }
  }
  return { W, H, pts };
}

function renderSpillGraph(targetEl, d, scene, focusNode, onPick) {
  if (!targetEl || !d.arrows.length) return;
  const rev = direction === '1';
  const links = rev ? d.arrows.map(([u, v]) => [v, u]) : d.arrows;
  const { W, H, pts } = spillLayout(d.names.length, d.arrows);
  const pal = typeof getGraphPalette === 'function'
    ? getGraphPalette()
    : {
        sender: '#c24e00',
        neutral: '#64748b',
        receiver: '#00639a',
        paper: '#ffffff',
        edge: '#94a3b8',
        shapes: true,
      };
  const maxAbs = Math.max(1, ...scene.net.map(Math.abs));
  const colOf = (net) => (net > 0.5 ? pal.sender : net < -0.5 ? pal.receiver : pal.neutral);
  const radOf = (net) => 6.5 + 6.5 * Math.min(1, Math.abs(net) / maxAbs);
  const outEdges = new Set(),
    inEdges = new Set();
  if (focusNode >= 0) {
    for (const [u, v] of links) {
      if (u === focusNode) outEdges.add(`${u}:${v}`);
      if (v === focusNode) inEdges.add(`${u}:${v}`);
    }
  }
  const edgeSvg = links
    .map(([u, v]) => {
      const a = pts[u],
        b = pts[v],
        dx = b.x - a.x,
        dy = b.y - a.y,
        dist = Math.hypot(dx, dy) || 1,
        r1 = radOf(scene.net[u]) + 2.5,
        r2 = radOf(scene.net[v]) + 7.5;
      if (dist <= r1 + r2) return '';
      const x1 = a.x + (dx * r1) / dist,
        y1 = a.y + (dy * r1) / dist,
        x2 = b.x - (dx * r2) / dist,
        y2 = b.y - (dy * r2) / dist,
        k = `${u}:${v}`,
        isOut = outEdges.has(k),
        isIn = !isOut && inEdges.has(k);
      const stroke = isOut ? pal.sender : isIn ? pal.receiver : pal.edge;
      const sw = isOut ? 2.4 : isIn ? 2.1 : 1.2;
      const op = focusNode >= 0 ? (isOut ? 0.96 : isIn ? 0.88 : 0.2) : 0.58;
      const dash = isIn ? ' stroke-dasharray="5 3.2"' : '';
      const marker = isOut ? 'url(#sp-hi)' : isIn ? 'url(#sp-sec)' : 'url(#sp-arr)';
      return `<line x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke="${stroke}" stroke-width="${sw}" stroke-opacity="${op}"${dash} marker-end="${marker}"/>`;
    })
    .join('');

  const svgNodeGlyph = (cx, cy, r, net, fill, border) => {
    if (pal.shapes && net > 0.5) {
      const d = r * 1.22;
      const ptsStr = `${cx.toFixed(1)},${(cy - d).toFixed(1)} ${(cx + d * 0.96).toFixed(1)},${(cy + d * 0.8).toFixed(1)} ${(cx - d * 0.96).toFixed(1)},${(cy + d * 0.8).toFixed(1)}`;
      return `<polygon points="${ptsStr}" fill="${fill}" stroke="${border}" stroke-width="1.9" stroke-linejoin="round"/>`;
    }
    if (pal.shapes && net < -0.5) {
      const d = r * 1.22;
      const ptsStr = `${(cx - d * 0.96).toFixed(1)},${(cy - d * 0.8).toFixed(1)} ${(cx + d * 0.96).toFixed(1)},${(cy - d * 0.8).toFixed(1)} ${cx.toFixed(1)},${(cy + d).toFixed(1)}`;
      return `<polygon points="${ptsStr}" fill="${fill}" stroke="${border}" stroke-width="1.9" stroke-linejoin="round"/>`;
    }
    return `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${r.toFixed(1)}" fill="${fill}" stroke="${border}" stroke-width="1.9"/>`;
  };

  const occupied = d.names.map((_, i) => {
    const p = pts[i],
      r = radOf(scene.net[i]);
    return [p.x - r, p.y - r, p.x + r, p.y + r];
  });
  const showLabel = new Set();
  const priority = d.names
    .map((_, i) => i)
    .sort((a, b) => (a === focusNode ? -1 : b === focusNode ? 1 : Math.abs(scene.net[b]) - Math.abs(scene.net[a])));
  for (const i of priority) {
    const p = pts[i],
      r = radOf(scene.net[i]),
      short = d.names[i].length > 18 ? d.names[i].slice(0, 17) + '…' : d.names[i],
      halfW = short.length * 3.1 + 4,
      lx = Math.max(halfW + 6, Math.min(W - halfW - 6, p.x)),
      yTop = p.y + r + 3,
      yBot = yTop + 13;
    if (
      i === focusNode ||
      !occupied.some(([l, t, r0, b0]) => lx + halfW > l && lx - halfW < r0 && yBot > t && yTop < b0)
    ) {
      showLabel.add(i);
      occupied.push([lx - halfW, yTop, lx + halfW, yBot]);
    }
  }

  const nodeSvg = d.names
    .map((name, i) => {
      const p = pts[i],
        net = scene.net[i],
        r = radOf(net),
        fill = colOf(net),
        isFocus = i === focusNode,
        short = name.length > 18 ? name.slice(0, 17) + '…' : name,
        halfW = short.length * 3.1 + 4,
        lx = Math.max(halfW + 6, Math.min(W - halfW - 6, p.x)),
        tip = `${name} · NET ${net >= 0 ? '+' : ''}${net.toFixed(2)} · TO ${scene.to[i].toFixed(2)} · FROM ${scene.received[i].toFixed(2)}`;
      return `<g class="snode" data-snode="${i}" tabindex="0" role="button" aria-label="${esc(tip)}"><title>${esc(tip)}</title>${
        isFocus ? `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${(r + 6.2).toFixed(1)}" fill="${fill}" fill-opacity="0.2" stroke="${fill}" stroke-width="1.8"/>` : ''
      }${svgNodeGlyph(p.x, p.y, r, net, fill, pal.paper)}${
        showLabel.has(i) ? `<text class="slbl" x="${lx.toFixed(1)}" y="${(p.y + r + 13).toFixed(1)}">${esc(short)}</text>` : ''
      }</g>`;
    })
    .join('');

  const info =
    focusNode >= 0
      ? `<strong>${esc(d.names[focusNode])}</strong> · <span class="mono">NET ${scene.net[focusNode] >= 0 ? '+' : ''}${scene.net[focusNode].toFixed(2)} · TO ${scene.to[focusNode].toFixed(2)} · FROM ${scene.received[focusNode].toFixed(2)} · IRF ${scene.irf[focusNode].toFixed(2)} · k_out = ${scene.degree[focusNode]}</span>`
      : 'Select any vertex to highlight outgoing (solid) and incoming (dashed) directed arcs.';

  targetEl.innerHTML = `<div class="spillviz">
    <div class="spillviz-head">
      <div class="row">${key('Net sender (+)', 'sender')}${key('Balanced', 'neutral')}${key('Net receiver (−)', 'receiver')}</div>
      <div class="row"><small class="mono">α = ${alpha} · ${rev ? 'reversed' : 'as drawn'} · TCI = ${fmt(scene.total, 2)}%</small>${btn('Overlay on main canvas', 'applySpill', 'compare', 'soft small')}</div>
    </div>
    <svg class="spillmap" viewBox="0 0 ${W} ${H}" role="img" aria-label="Directed spillover network">
      <defs>
        <marker id="sp-arr" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M1 1.5 L9 5 L1 8.5 z" fill="${pal.edge}"/></marker>
        <marker id="sp-hi" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M1 1.5 L9 5 L1 8.5 z" fill="${pal.sender}"/></marker>
        <marker id="sp-sec" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M1 1.5 L9 5 L1 8.5 z" fill="${pal.receiver}"/></marker>
      </defs>
      ${edgeSvg}${nodeSvg}
    </svg>
    <p class="sstat">${info}</p>
  </div>`;

  targetEl.querySelectorAll('[data-snode]').forEach((g) => {
    const pick = () => onPick(+g.dataset.snode);
    g.addEventListener('click', pick);
    g.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        pick();
      }
    });
  });
}

function topologyBar() {
  const sc = study?.scope || { kind: 'full', included: study.names.length, total: study.names.length };
  const scopeText =
    sc.kind === 'neighborhood'
      ? `<strong>Subgraph around “${esc(sc.seed)}”</strong> · ${sc.included} of ${sc.total} topics (${sc.hops}-hop BFS${sc.truncated ? ', capped at 48' : ''})`
      : `<strong>Full joined graph</strong> · ${sc.included} topics · ${study.pairs.length} pairs · ${study.arrows.length} directed edges`;
  const scopeBtns =
    sc.kind === 'neighborhood'
      ? btn('Change seed', 'openFocus', 'focus', 'plain small') + (sc.total <= 48 ? btn('Full graph', 'mathWhole', '', 'plain small') : '')
      : btn('Subgraph BFS lens', 'openFocus', 'focus', 'plain small');
  return `<div class="mathbar"><div>${scopeText}</div><div class="row">${scopeBtns}</div></div>
    <div class="ablation-bar">
      <label class="togglechk"><input type="checkbox" id="stripLinksToggle" ${stripLinks ? 'checked' : ''}><span>Strip <code>[[wikilinks]]</code></span></label>
      <label class="togglechk"><input type="checkbox" id="stripCodeToggle" ${stripCode ? 'checked' : ''}><span>Strip code blocks</span></label>
      <label class="togglechk"><input type="checkbox" id="frontmatterToggle" ${includeFrontmatter ? 'checked' : ''}><span>Include YAML frontmatter</span></label>
      <label class="togglechk"><input type="checkbox" id="alphaSweepToggle" ${alphaSweep ? 'checked' : ''}><span>9-point α sweep</span></label>
      <label class="togglechk"><span>Extra stopwords</span><input type="text" id="extraSwInput" placeholder="comma-separated" value="${esc(extraStopwords)}"></label>
      ${btn('Apply', 'applyAblation', 'tick', 'soft small')}
    </div>`;
}

function renderTopologyModal() {
  const d = study,
    labels = ['Neighborhood Jaccard (J)', 'Corpus TF-IDF cosine (T)'],
    n = d.names.length;
  const activeAlphas = Object.keys(d.scenarios || {}).sort();
  if (activeAlphas.length && !d.scenarios[alpha]) alpha = activeAlphas.includes('0.6') ? '0.6' : activeAlphas[0];
  const barsAt = (s, t) => s.bars.filter(([b, e]) => b <= -t && -t < e).length;
  let body = '';

  if (mathTab === 'lenses') {
    const deltaBic = d.bic ? d.bic[1] - d.bic[0] : null;
    body = `<div class="kpi-grid">
      <div class="kpi"><small>Joined topics (|V|)</small><strong>${n}</strong></div>
      <div class="kpi"><small>Unordered pairs</small><strong>${d.pairs.length}</strong></div>
      <div class="kpi"><small>Spearman ρ(J, T)</small><strong>${fmt(d.rho)}</strong></div>
      <div class="kpi"><small>Pairwise RMS(J, T)</small><strong>${fmt(d.rms)}</strong></div>
      <div class="kpi"><small>Graph burning b(G)</small><strong>${d.burn.exact ? d.burn.b : `[${d.burn.lower_bound_proved}, ${d.burn.upper_bound}]`}</strong></div>
      <div class="kpi"><small>Block ΔBIC (2-grp − 1-grp)</small><strong>${deltaBic == null ? '—' : (deltaBic >= 0 ? '+' : '') + fmt(deltaBic, 2)}</strong></div>
    </div>
    <h3>Within-cohort separation (1,000 permutation draws, seed = 1)</h3>
    <div class="tablewrap" role="region" tabindex="0" aria-label="Cohort separation table"><table>
      <thead><tr><th>Cohort</th><th class="num">|G|</th><th>Jaccard · S / z / p</th><th>TF-IDF · S / z / p</th></tr></thead>
      <tbody>
        ${d.separation
          .map(
            (r) =>
              `<tr><th>${esc(cohortLabel(r.group))}</th><td class="num">${r.count}</td>${r.results
                .map((v) => `<td class="mono">${v ? `${fmt(v.observed)} / ${fmt(v.z, 2)} / ${fmt(v.p, 4)}` : '— (2 ≤ |G| < n required)'}</td>`)
                .join('')}</tr>`,
          )
          .join('')}
      </tbody>
    </table></div>
    <div class="two">
      <div class="miniStat">
        <strong>Graph burning cover</strong>
        <p class="smalltxt">Minimum rounds to cover the undirected skeleton (40,000-step exact branch-and-bound): <strong>${
          d.burn.exact ? `${d.burn.b} rounds` : `bounds [${d.burn.lower_bound_proved}, ${d.burn.upper_bound}]`
        }</strong>. Ignition sequence: <span class="mono">${(d.burn.sequence || []).map((i) => esc(d.names[i])).join(' → ') || '—'}</span>.</p>
      </div>
      <div class="miniStat">
        <strong>Degree-corrected Poisson block-model BIC</strong>
        <p class="smalltxt">${
          d.bic
            ? `1-group configuration BIC = <span class="mono">${fmt(d.bic[0], 2)}</span> · Vault-origin partition BIC = <span class="mono">${fmt(d.bic[1], 2)}</span> (lower BIC favored under λ_ij = θ_i θ_j ω_{g_i g_j}).`
            : 'Requires at least one undirected edge.'
        }</p>
      </div>
    </div>
    <p class="smalltxt">Exploratory note: cohort labels derive from the input vault partition itself; permutation p-values measure excess internal cohesion relative to random same-size subsets, not out-of-sample significance.</p>`;
  } else if (mathTab === 'shape') {
    body = `<div class="kpi-grid">
      <div class="kpi"><small>Bottleneck d_B (native)</small><strong>${fmt(d.native)}</strong></div>
      <div class="kpi"><small>Bottleneck d_B (mean-centered)</small><strong>${fmt(d.centered)}</strong></div>
      <div class="kpi"><small>Mean Jaccard</small><strong>${fmt(d.raw[0].mean)}</strong></div>
      <div class="kpi"><small>Mean TF-IDF cosine</small><strong>${fmt(d.raw[1].mean)}</strong></div>
      <div class="kpi"><small>H₁ bars (Jaccard)</small><strong>${d.raw[0].bars.length}</strong></div>
      <div class="kpi"><small>H₁ bars (TF-IDF)</small><strong>${d.raw[1].bars.length}</strong></div>
    </div>
    <label>Filtration similarity threshold τ = <output id="level" class="mono"></output><input type="range" min="0" max="1" step="0.01" value="${threshold}" id="cut"></label>
    <div id="barcode"></div>
    <details open><summary>Explicit H₁ persistence intervals [birth, death) in −similarity coordinates over 𝔽₂</summary>
      ${d.raw
        .map(
          (s, i) =>
            `<p class="mono"><strong>${esc(labels[i])}</strong> (mean ${fmt(s.mean)}): ${
              s.bars.map(([b, e]) => `[${fmt(b)}, ${fmt(e)})`).join(', ') || 'no positive-length H₁ intervals'
            }</p>`,
        )
        .join('')}
    </details>`;
  } else {
    if (activeAlphas.length) {
      body = `<div class="two">
        <label>Attenuation parameter α<select id="alpha">${options(
          activeAlphas.map((a) => [a, `α = ${a} (${Math.round(Number(a) * 100)}%)`]),
          alpha,
        )}</select></label>
        <label>Arc orientation<select id="direction">${options(
          [
            ['0', 'As drawn (j → i)'],
            ['1', 'Reversed (i → j)'],
          ],
          direction,
        )}</select></label>
      </div>
      <div id="spillGraph"></div>
      <div id="spill"></div>`;
    } else {
      body = `<p class="tip">No explicit directed note-to-note links are present in this scope. Glue and lexical cosine supply no directed arcs.</p>`;
    }
  }

  show(
    'Topology, Homology & Directed Spillover',
    `<div class="pills">${[
      ['lenses', 'Lenses & Block BIC'],
      ['shape', 'H₁ Persistence (𝔽₂)'],
      ['spread', 'Directed Spillover'],
    ]
      .map(([k, l]) => btn(l, 'mathTab', '', mathTab === k ? 'active' : '', k, `aria-pressed="${mathTab === k}"`))
      .join('')}</div>
    ${topologyBar()}
    ${body}
    <div class="row pad">
      ${btn('Capsule (.repro.json)', 'saveMathCapsule', 'lock', 'primary small')}
      ${btn('Calculations JSON', 'saveMath', 'download', 'soft small')}
      ${btn('.trace.json', 'saveMathTrace', 'download', 'plain small')}
      ${mathTab === 'lenses' ? btn('Separation LaTeX', 'exportLensesLatex', 'download', 'plain small') : ''}
      ${activeAlphas.length ? btn('α-sweep CSV', 'exportSweepCsv', 'download', 'plain small') + btn('Spillover LaTeX', 'exportSpillLatex', 'download', 'plain small') : ''}
    </div>`,
    true,
  );

  for (const [selId, setter] of [
    ['#stripLinksToggle', (v) => (stripLinks = v)],
    ['#stripCodeToggle', (v) => (stripCode = v)],
    ['#frontmatterToggle', (v) => (includeFrontmatter = v)],
    ['#alphaSweepToggle', (v) => (alphaSweep = v)],
  ]) {
    const el = $(selId);
    if (el) {
      el.onchange = async () => {
        if (busy) return;
        setter(el.checked);
        await runTopology({ keepTab: true });
      };
    }
  }

  function drawBarcodes() {
    $('#level').textContent = threshold.toFixed(2);
    const pal = typeof getGraphPalette === 'function' ? getGraphPalette() : { a: '#00639a', b: '#c24e00' };
    let y = 18;
    let svg = '<text x="165" y="13">1.0</text><text x="405" y="13">0.5</text><text x="640" y="13">0.0</text>';
    $('#barcode').innerHTML =
      '<div class="two">' +
      d.raw
        .map((s, i) => {
          const h0 = n - s.merges.filter((t) => t <= -threshold).length;
          svg += `<text x="0" y="${y + 13}">${i === 0 ? '● Jaccard (J, solid)' : '■ TF-IDF (T, dashed)'}</text>`;
          y += 12;
          for (const [b, e] of s.bars) {
            const x1 = 170 + (1 + b) * 475,
              x2 = 170 + (1 + e) * 475;
            const dash = i ? ' stroke-dasharray="7 3.5"' : '';
            svg += `<line class="${i ? 'txt' : ''}" y1="${y}" y2="${y}" x1="${x1}" x2="${x2}"${dash}/>`;
            if (i === 0) {
              svg += `<circle cx="${x1}" cy="${y}" r="2.2" fill="${pal.a}"/>`;
            } else {
              svg += `<rect x="${x1 - 2.1}" y="${y - 2.1}" width="4.2" height="4.2" fill="${pal.b}"/>`;
            }
            y += 7.5;
          }
          y += 14;
          return `<div class="miniStat"><strong>${key(labels[i], i ? 'b' : 'a')}</strong><p class="smalltxt mono" style="margin-top:4px">At τ = ${threshold.toFixed(2)}: β₀ = ${countText(h0, 'component', 'components')} · β₁ = ${countText(barsAt(s, threshold), 'loop', 'loops')}</p></div>`;
        })
        .join('') +
      '</div>';
    const xLine = 170 + (1 - threshold) * 475;
    $('#barcode').innerHTML += `<svg class="axis" viewBox="0 0 665 ${y}" aria-hidden="true">${svg}<line class="guidebar" y1="18" y2="${y}" x1="${xLine}" x2="${xLine}"/></svg>`;
  }

  function drawSpillSection() {
    const scene = d.scenarios[alpha][+direction];
    const order = d.names.map((_, i) => i).sort((a, b) => scene.net[b] - scene.net[a]);
    if (spillSelected < 0 || spillSelected >= d.names.length) spillSelected = order[0];
    renderSpillGraph($('#spillGraph'), d, scene, spillSelected, (idx) => {
      spillSelected = idx;
      drawSpillSection();
    });
    $('#spill').innerHTML = `<div class="tablewrap" role="region" tabindex="0" aria-label="Spillover table"><table>
      <thead><tr><th>Topic</th><th class="num">k_out</th><th class="num">TO (%)</th><th class="num">FROM (%)</th><th class="num">NET (pp)</th><th class="num">IRF (H=15)</th></tr></thead>
      <tbody>${order
        .map(
          (i) =>
            `<tr><th>${esc(d.names[i])}</th><td class="num">${scene.degree[i]}</td><td class="num">${fmt(scene.to[i], 2)}</td><td class="num">${fmt(scene.received[i], 2)}</td><td class="num">${scene.net[i] >= 0 ? '+' : ''}${fmt(scene.net[i], 2)}</td><td class="num">${fmt(scene.irf[i], 3)}</td></tr>`,
        )
        .join('')}</tbody>
    </table></div>
    <p class="smalltxt">Static variance-decomposition scenario (Φ_ij = α / k_j^out, H = 10, identity innovations; Σ NET = 0). Identifies no causal or temporal effect.</p>`;
  }

  if ($('#cut')) {
    $('#cut').oninput = (e) => {
      threshold = +e.target.value;
      drawBarcodes();
    };
    drawBarcodes();
  }
  if ($('#alpha')) {
    $('#alpha').onchange = (e) => {
      alpha = e.target.value;
      drawSpillSection();
    };
    $('#direction').onchange = (e) => {
      direction = e.target.value;
      drawSpillSection();
    };
    drawSpillSection();
  }
}

function focusPickerModal() {
  const opts = [];
  for (const [s, idx] of [
    ['a', 0],
    ['b', 1],
  ]) {
    result[s].nodes.forEach((n, i) => {
      if (n.k === 'note') opts.push([`${s}:${i}`, `${bname(picks[idx])} · ${label(n)}`]);
    });
  }
  show(
    'Subgraph BFS Neighborhood Lens (≤ 48 topics)',
    `<p>Exact flag-complex H₁ reduction and 1,000-draw permutation separation are bounded at 48 joined topics so no nodes are ever silently sampled or dropped. Select a seed topic and hop radius; IDF weights remain computed over the full two-vault corpus.</p>
    <label>Seed topic<select id="focusSeed">${options(opts, mathFocus ? `${mathFocus.side}:${mathFocus.index}` : opts[0]?.[0])}</select></label>
    <label>BFS radius (hops)<select id="focusHops">${options([['1', '1 hop'], ['2', '2 hops (default)'], ['3', '3 hops']], String(mathHops))}</select></label>
    <div class="row end pad">${btn('Cancel', 'close', '', 'plain')}${btn('Compute neighborhood lens', 'runFocus', 'focus', 'primary')}</div>`,
  );
}

async function runTopology({ focus = mathFocus, hops = mathHops, keepTab = false } = {}) {
  const swEl = $('#extraSwInput');
  if (swEl) extraStopwords = swEl.value;
  const req = {
    ...pairData(),
    strip_links: stripLinks,
    strip_code: stripCode,
    include_frontmatter: includeFrontmatter,
    extra_stopwords: extraStopwords,
    alpha_sweep: alphaSweep,
  };
  if (focus) {
    req.focus = focus;
    req.hops = hops;
  }
  const next = await waiting('Computing homology filtration, block BIC, and spillover sweep…', () => api('methods-research', req));
  if (!next) return;
  study = next;
  mathFocus = focus;
  mathHops = hops;
  if (!keepTab) {
    mathTab = 'lenses';
    threshold = 0.25;
    alpha = '0.6';
    direction = '0';
  }
  spillSelected = -1;
  renderTopologyModal();
}

Object.assign(actions, {
  math: async () => {
    if (joinedNoteCount() > 48) {
      focusPickerModal();
      return;
    }
    await runTopology({ focus: null, keepTab: false });
  },
  openFocus: focusPickerModal,
  mathFocus: async (id) => {
    const [side, raw] = String(id).split(':');
    await runTopology({ focus: { side, index: +raw }, hops: mathHops, keepTab: false });
  },
  runFocus: async () => {
    const [side, raw] = String($('#focusSeed')?.value || '').split(':');
    const hops = +($('#focusHops')?.value || 2);
    if (!side || raw === undefined) throw Error('Select a seed topic.');
    await runTopology({ focus: { side, index: +raw }, hops, keepTab: false });
  },
  mathWhole: () => runTopology({ focus: null, keepTab: true }),
  applyAblation: () => runTopology({ keepTab: true }),
  mathTab: (id) => {
    mathTab = id;
    renderTopologyModal();
  },
  applySpill: () => {
    if (!study?.scenarios?.[alpha]) return;
    const scene = study.scenarios[alpha][+direction];
    const map = new Map();
    (study.node_refs || []).forEach((ref, i) => {
      const id = ref.a != null ? indexMap.a[ref.a] : indexMap.b[ref.b];
      if (id) map.set(id, scene.net[i]);
    });
    mainSpill = {
      map,
      reversed: direction === '1',
      label: `Spillover (α = ${alpha}, ${direction === '1' ? 'reversed' : 'as drawn'})`,
    };
    closeBox();
    work?.setSpill(mainSpill);
    refreshPlotHead();
  },
  saveMath: () =>
    download(
      `${fname(bname(picks[0]) + '-' + bname(picks[1]))}-calculations.json`,
      JSON.stringify({ comparison: result.file, ...study }, null, 2) + '\n',
      'application/json',
    ),
  saveMathTrace: () => {
    if (!study?.trace) return;
    download(
      `${fname(bname(picks[0]) + '-' + bname(picks[1]))}-calculations.trace.json`,
      JSON.stringify(study.trace, null, 2) + '\n',
      'application/json',
    );
  },
  saveMathCapsule: () => {
    if (!study) return;
    const req = {
      kind: 'topology-and-spillover',
      ...pairData(),
      strip_links: study.ablation?.strip_links ?? stripLinks,
      strip_code: study.ablation?.strip_code ?? stripCode,
      include_frontmatter: study.ablation?.include_frontmatter ?? includeFrontmatter,
      extra_stopwords: (study.ablation?.extra_stopwords || []).join(','),
      alpha_sweep: study.ablation?.alpha_sweep ?? alphaSweep,
    };
    if (study.scope?.kind === 'neighborhood') {
      req.focus = study.scope.focus;
      req.hops = study.scope.hops;
    }
    return exportCapsuleDownload(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-topology.repro.json`, req);
  },
  exportSweepCsv: () => {
    if (!study?.scenarios) return;
    const csvCell = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    const rowsOut = ['alpha,orientation,total_connectedness_pct,topic,out_degree,to_pct,from_pct,net_pp,irf_h15'];
    for (const aKey of Object.keys(study.scenarios).sort()) {
      ['as_drawn', 'reversed'].forEach((orient, idx) => {
        const sc = study.scenarios[aKey][idx];
        study.names.forEach((nm, i) => {
          rowsOut.push(
            [aKey, orient, sc.total.toFixed(6), csvCell(nm), sc.degree[i], sc.to[i].toFixed(6), sc.received[i].toFixed(6), sc.net[i].toFixed(6), sc.irf[i].toFixed(6)].join(','),
          );
        });
      });
    }
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-spillover-sweep.csv`, rowsOut.join('\n') + '\n', 'text/csv');
  },
  exportSpillLatex: () => {
    if (!study?.scenarios?.[alpha]) return;
    const sc = study.scenarios[alpha][+direction];
    const order = study.names.map((_, i) => i).sort((a, b) => sc.net[b] - sc.net[a]);
    const lines = order
      .map(
        (i) =>
          `    ${escTex(study.names[i])} & ${sc.degree[i]} & ${sc.to[i].toFixed(2)} & ${sc.received[i].toFixed(2)} & ${sc.net[i] >= 0 ? '+' : ''}${sc.net[i].toFixed(2)} & ${sc.irf[i].toFixed(3)} \\\\`,
      )
      .join('\n');
    const tex = `% Requires \\usepackage{booktabs}\n\\begin{table}[htbp]\n  \\centering\n  \\caption{Static directed spillover scenario ($\\alpha = ${alpha}$, ${direction === '1' ? 'reversed' : 'as drawn'}, TCI = ${sc.total.toFixed(2)}\\%).}\n  \\label{tab:spillover}\n  \\begin{tabular}{lrrrrr}\n    \\toprule\n    Topic & $k_{\\mathrm{out}}$ & TO (\\%) & FROM (\\%) & NET (pp) & IRF ($H=15$) \\\\\n    \\midrule\n${lines}\n    \\bottomrule\n  \\end{tabular}\n\\end{table}\n`;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-spillover.tex`, tex, 'application/x-tex');
  },
  exportLensesLatex: () => {
    if (!study) return;
    const lines = study.separation
      .map((r) => {
        const cols = r.results.map((v) => (v ? `${fmt(v.observed)} & ${fmt(v.z, 2)} & ${fmt(v.p, 4)}` : '— & — & —')).join(' & ');
        return `    ${escTex(cohortLabel(r.group))} & ${r.count} & ${cols} \\\\`;
      })
      .join('\n');
    const tex = `% Requires \\usepackage{booktabs}\n\\begin{table}[htbp]\n  \\centering\n  \\caption{Within-cohort separation across neighborhood Jaccard and TF-IDF cosine ($\\rho = ${fmt(study.rho)}$, RMS = ${fmt(study.rms)}).}\n  \\label{tab:separation}\n  \\begin{tabular}{lrrrrrrr}\n    \\toprule\n    Cohort & $|G|$ & $S_J$ & $z_J$ & $p_J$ & $S_T$ & $z_T$ & $p_T$ \\\\\n    \\midrule\n${lines}\n    \\bottomrule\n  \\end{tabular}\n\\end{table}\n`;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-separation.tex`, tex, 'application/x-tex');
  },
});
