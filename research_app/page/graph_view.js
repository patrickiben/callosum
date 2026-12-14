'use strict';
const label = (n) => n.t || n.l || n.title;
const pairData = () => ({ a: picks[0], b: picks[1], file: result?.file });
const key = (name, c) =>
  `<span class="key ${c}">${typeof shapeGlyphSvg === 'function' ? shapeGlyphSvg(c) : '<i></i>'}${esc(name)}</span>`;

let drawerCollapsed = false;

function traceVertexPath(ctx, x, y, r, shape) {
  ctx.beginPath();
  if (shape === 'square') {
    const s = r * 0.9;
    ctx.rect(x - s, y - s, s * 2, s * 2);
  } else if (shape === 'diamond') {
    const d = r * 1.24;
    ctx.moveTo(x, y - d);
    ctx.lineTo(x + d, y);
    ctx.lineTo(x, y + d);
    ctx.lineTo(x - d, y);
    ctx.closePath();
  } else if (shape === 'triUp') {
    const d = r * 1.24;
    ctx.moveTo(x, y - d);
    ctx.lineTo(x + d * 0.94, y + d * 0.8);
    ctx.lineTo(x - d * 0.94, y + d * 0.8);
    ctx.closePath();
  } else if (shape === 'triDown') {
    const d = r * 1.24;
    ctx.moveTo(x - d * 0.94, y - d * 0.8);
    ctx.lineTo(x + d * 0.94, y - d * 0.8);
    ctx.lineTo(x, y + d);
    ctx.closePath();
  } else {
    ctx.arc(x, y, r, 0, Math.PI * 2);
  }
}

function roundRectPath(ctx, x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

const graphBox = (name, legend, warnHtml = '') =>
  `<div class="plot">
    <div class="stage-hud-left">
      <div class="plothead">${legend}</div>
      ${warnHtml}
    </div>
    <div id="canvas" role="img" aria-label="${esc(name)}."></div>
    <div class="plottools">${ib('Zoom out', 'zoom', 'minus', '0.78')}${ib('Fit graph', 'zoom', 'focus', '0')}${ib('Zoom in', 'zoom', 'plus', '1.28')}</div>
    <div class="hint" id="hover"></div>
  </div>`;

function graph(nodes, edges, click) {
  const box = $('#canvas'),
    canvas = document.createElement('canvas');
  box.append(canvas);
  const ctx = canvas.getContext('2d'),
    split = nodes.some((v) => v.c === 'b' || v.c === 'ab'),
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
    showArrows = true,
    spill = null;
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
  function activeWidth() {
    const hasDrawer = innerWidth > 980 && !drawerCollapsed && !!$('.inspector');
    return hasDrawer ? Math.max(320, w - 418) : w;
  }
  function layout() {
    for (const arr of Object.values(sectors)) arr.length = 0;
    const aw = activeWidth();
    const keep = new Set(focus.flatMap((id) => [id, ...(byid.get(id)?.near || [])]));
    const weight = (n) => (focus.includes(n.id) ? 1e7 : keep.has(n.id) ? 1e6 : n.degree + (n.c === 'ab' ? 12 : 0));
    visible = [...nodes].sort((a, b) => weight(b) - weight(a)).slice(0, 180);
    const ids = new Set(visible.map((n) => n.id));
    shown = edges.filter(([u, v]) => ids.has(u) && ids.has(v) && u !== v);
    for (const n of visible) sectors[n.c].push(n);
    const topPad = 66,
      botPad = innerWidth > 980 ? 104 : 62,
      midY = topPad + (h - topPad - botPad) * 0.5,
      spanY = Math.max(120, h - topPad - botPad);
    for (const [c, arr] of Object.entries(sectors)) {
      const cx = split ? { a: 0.25, b: 0.75, ab: 0.5 }[c] : 0.5;
      arr.forEach((v, i) => {
        const t = i * 2.39996 + (c === 'b' ? 2 : 0.35),
          r = Math.sqrt((i + 0.35) / Math.max(1, arr.length));
        v.ax = cx;
        v.x = (cx + Math.cos(t) * r * (split ? 0.19 : 0.35)) * aw;
        v.y = midY + 0.42 * spanY * Math.sin(t) * r;
        if (c === 'ab') {
          v.x = aw * 0.5;
          v.y = topPad + spanY * (0.18 + (0.64 * (i + 0.5)) / Math.max(1, arr.length));
        }
      });
    }
    const ideal = Math.max(46, Math.min(132, Math.sqrt((aw * spanY) / Math.max(1, visible.length)) * 0.84));
    for (let turn = 0; turn < 92; turn++) {
      const heat = 1 - turn / 92;
      for (const a of visible) {
        a.fx = (a.ax * aw - a.x) * (a.c === 'ab' ? 0.2 : 0.028);
        a.fy = (midY - a.y) * 0.018;
      }
      for (let i = 0; i < visible.length; i++)
        for (let j = 0; j < i; j++) {
          const a = visible[i],
            b = visible[j],
            x = (a.x - b.x) * 0.72,
            y = a.y - b.y,
            d = Math.sqrt(x * x + y * y) || 1;
          const f = Math.min(0.75, (ideal * ideal * 3.5) / (d * d * d)) + (d < ideal * 0.6 ? 0.09 : 0);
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
        const f = ((d - ideal) * 0.044) / d;
        a.fx -= x * f;
        b.fx += x * f;
        a.fy -= y * f;
        b.fy += y * f;
      }
      visible.forEach((v) => {
        const l = split && v.c === 'b' ? 0.545 : 0.075,
          r = split && v.c === 'a' ? 0.455 : 0.925;
        v.x = Math.min(aw * r, Math.max(aw * l, v.x + Math.max(-14, Math.min(14, v.fx)) * heat));
        v.y = Math.min(h - botPad, Math.max(topPad, v.y + Math.max(-14, Math.min(14, v.fy)) * heat));
      });
    }
    draw();
  }
  function draw() {
    const pal = typeof getGraphPalette === 'function'
      ? getGraphPalette()
      : {
          a: '#7ab8ee',
          b: '#eba752',
          ab: '#dfa0cc',
          sender: '#eba752',
          neutral: '#8e94ab',
          receiver: '#7ab8ee',
          dark: true,
          ink: '#eeedfb',
          paper: '#101525',
          halo: 'rgba(16, 21, 37, 0.88)',
          edge: '#586084',
          unmapped: '#2d334f',
          shapes: true,
          edgePatterns: false,
          quietEdges: false,
          mono: false,
        };
    const colors = { a: pal.a, b: pal.b, ab: pal.ab };
    const ink = pal.ink,
      paper = pal.paper,
      aw = activeWidth();
    ctx.clearRect(0, 0, w, h);

    const hi = new Set(hover ? [hover, ...byid.get(hover).near] : focus);
    const spillMax = spill ? Math.max(1, ...[...spill.map.values()].map(Math.abs)) : 1;
    const nodeColor = (v) => {
      if (spill) {
        if (!spill.map.has(v.id)) return pal.unmapped;
        const net = spill.map.get(v.id);
        if (net > 0.5) return pal.sender;
        if (net < -0.5) return pal.receiver;
        return pal.neutral;
      }
      return colors[v.c];
    };
    const nodeShape = (v) => {
      if (!pal.shapes) return 'circle';
      if (spill) {
        if (!spill.map.has(v.id)) return 'circle';
        const net = spill.map.get(v.id);
        if (net > 0.5) return 'triUp';
        if (net < -0.5) return 'triDown';
        return 'circle';
      }
      return v.c === 'ab' ? 'diamond' : v.c === 'b' ? 'square' : 'circle';
    };
    for (const n of visible) {
      n.px = aw / 2 + (n.x - aw / 2) * k + dx;
      n.py = h / 2 + (n.y - h / 2) * k + dy;
      const baseR = Math.min(10.5, 4.8 + 1.45 * Math.sqrt(n.degree)) * (nodes.length > 70 ? 0.72 : 1);
      n.radius =
        spill && spill.map.has(n.id)
          ? baseR * (0.85 + 0.55 * Math.min(1, Math.abs(spill.map.get(n.id)) / spillMax))
          : baseR;
    }
    const drawArrows = showArrows || !!spill;
    const baseEdgeAlpha = pal.quietEdges ? 0.12 : pal.dark ? 0.34 : 0.42;
    const dimEdgeAlpha = pal.quietEdges ? 0.06 : 0.14;
    for (const edge of shown) {
      const [rawU, rawV, directed = true, edgeOrigin = 'a'] = edge;
      const u = spill?.reversed && directed ? rawV : rawU;
      const v = spill?.reversed && directed ? rawU : rawV;
      const a = byid.get(u),
        b = byid.get(v),
        on = hi.has(u) && hi.has(v);
      ctx.strokeStyle = on ? nodeColor(a) : pal.edge;
      ctx.globalAlpha = on ? 0.92 : hi.size ? dimEdgeAlpha : baseEdgeAlpha;
      ctx.lineWidth = on ? 1.9 : 1.05;
      if (pal.edgePatterns) {
        ctx.setLineDash(!directed || edgeOrigin === 'x' ? [2.2, 3.2] : edgeOrigin === 'b' ? [5.5, 3.5] : []);
      } else if (!directed) {
        ctx.setLineDash([3, 3]);
      } else {
        ctx.setLineDash([]);
      }
      ctx.beginPath();
      ctx.moveTo(a.px, a.py);
      ctx.lineTo(b.px, b.py);
      ctx.stroke();
      ctx.setLineDash([]);
      if (drawArrows && directed && (on || (!pal.quietEdges && nodes.length < 180))) {
        const t = Math.atan2(b.py - a.py, b.px - a.px),
          x = b.px - (b.radius + 5) * Math.cos(t),
          y = b.py - (b.radius + 5) * Math.sin(t);
        ctx.beginPath();
        for (const s of [-1, 1]) {
          ctx.moveTo(x, y);
          ctx.lineTo(x - 5.8 * Math.cos(t + s * 0.52), y - 5.8 * Math.sin(t + s * 0.52));
        }
        ctx.stroke();
      }
    }
    ctx.setLineDash([]);
    ctx.globalAlpha = 1;
    const boxes = [];
    for (const v of visible) {
      const on = hi.has(v.id),
        r = v.radius,
        inSpill = !spill || spill.map.has(v.id),
        col = nodeColor(v),
        shp = nodeShape(v);
      ctx.globalAlpha = (hi.size && !on) || !inSpill ? 0.34 : 1;
      // Luminous radial aura on dark-mode nodes (50% Chimera/Nebula glow — stronger on glued/active nodes)
      const isFocal = on || v.c === 'ab' || (spill && spill.map.has(v.id) && Math.abs(spill.map.get(v.id)) > spillMax * 0.45);
      if (pal.dark && (isFocal || inSpill)) {
        ctx.save();
        const glowR = r + (on ? 19 : isFocal ? 14 : 9);
        const g = ctx.createRadialGradient(v.px, v.py, r * 0.35, v.px, v.py, glowR);
        g.addColorStop(0, col);
        g.addColorStop(1, 'rgba(16, 21, 37, 0)');
        ctx.fillStyle = g;
        ctx.globalAlpha = on ? 0.46 : isFocal ? 0.28 : hi.size ? 0.06 : 0.16;
        ctx.beginPath();
        ctx.arc(v.px, v.py, glowR, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      } else if (isFocal) {
        ctx.save();
        const glowR = r + (on ? 15 : 11);
        const g = ctx.createRadialGradient(v.px, v.py, r * 0.5, v.px, v.py, glowR);
        g.addColorStop(0, col);
        g.addColorStop(1, 'rgba(0,0,0,0)');
        ctx.fillStyle = g;
        ctx.globalAlpha = on ? 0.3 : 0.18;
        ctx.beginPath();
        ctx.arc(v.px, v.py, glowR, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }
      ctx.fillStyle = col;
      traceVertexPath(ctx, v.px, v.py, r, shp);
      ctx.fill();
      ctx.strokeStyle = paper;
      ctx.lineWidth = 2;
      ctx.lineJoin = 'round';
      ctx.stroke();
      if (pal.mono && v.c === 'b' && !spill) {
        ctx.strokeStyle = paper;
        ctx.lineWidth = 1.4;
        traceVertexPath(ctx, v.px, v.py, Math.max(2, r * 0.52), 'square');
        ctx.stroke();
      }
      if (v.c === 'ab' || on) {
        ctx.fillStyle = paper;
        ctx.beginPath();
        ctx.arc(v.px, v.py, 2.1, 0, Math.PI * 2);
        ctx.fill();
      }
      boxes.push([v.px - r - 2, v.py - r - 2, v.px + r + 2, v.py + r + 2]);
    }
    ctx.textAlign = 'center';
    for (const v of [...visible].sort((a, b) => Number(hi.has(b.id)) - Number(hi.has(a.id)) || Number(b.c === 'ab') - Number(a.c === 'ab'))) {
      const on = hi.has(v.id),
        t = v.name.length > 26 ? v.name.slice(0, 25) + '…' : v.name;
      ctx.font = `${on || v.c === 'ab' ? 520 : 420} 11.5px -apple-system,BlinkMacSystemFont,'SF Pro Text',Inter,system-ui,sans-serif`;
      const tw = ctx.measureText(t).width,
        m = tw / 2 + 6,
        x = Math.max(m + 4, Math.min(aw - m - 4, v.px)),
        y = v.py + v.radius + 6;
      if (v.px < 0 || v.px > w || y > h - 18 || y < 12) continue;
      if (!on && boxes.some(([l, t0, r0, b0]) => x + m > l && x - m < r0 && y + 18 > t0 && y < b0)) continue;
      boxes.push([x - m, y, x + m, y + 18]);
      // Soft matte obsidian pill behind label so edges never cut across text
      ctx.globalAlpha = hi.size && !on ? 0.55 : 0.92;
      ctx.fillStyle = pal.halo;
      roundRectPath(ctx, x - m, y, m * 2, 16.5, 5);
      ctx.fill();
      ctx.fillStyle = ink;
      ctx.globalAlpha = hi.size && !on ? 0.52 : on || v.c === 'ab' ? 1 : 0.88;
      ctx.fillText(t, x, y + 12);
    }
    ctx.globalAlpha = 1;
  }
  function size() {
    w = Math.max(240, box.clientWidth);
    h = Math.max(240, box.clientHeight);
    const z = Math.min(2, devicePixelRatio || 1);
    canvas.width = w * z;
    canvas.height = h * z;
    ctx.setTransform(z, 0, 0, z, 0, 0);
    layout();
  }
  const hit = (e) => visible.find((v) => Math.hypot(e.offsetX - v.px, e.offsetY - v.py) < v.radius + 10);
  canvas.onpointerdown = (e) => {
    drag = { x: e.offsetX - dx, y: e.offsetY - dy, u: e.offsetX, v: e.offsetY };
    canvas.classList.add('drag');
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
    const hEl = $('#hover');
    if (n && hEl) {
      hEl.style.left = Math.min(w - 220, Math.max(12, e.offsetX + 14)) + 'px';
      hEl.style.top = Math.max(12, e.offsetY - 12) + 'px';
    }
    if (hover === n?.id) return;
    hover = n?.id;
    if (hEl) {
      hEl.textContent = n?.name || '';
      hEl.classList.toggle('on', !!n);
    }
    draw();
  };
  canvas.onpointerleave = () => {
    hover = null;
    const hEl = $('#hover');
    if (hEl) {
      hEl.textContent = '';
      hEl.classList.remove('on');
    }
    draw();
  };
  canvas.onpointercancel = () => {
    drag = null;
    canvas.classList.remove('drag');
  };
  canvas.onpointerup = (e) => {
    const n = hit(e),
      m = drag;
    drag = null;
    canvas.classList.remove('drag');
    hover = null;
    const hEl = $('#hover');
    if (hEl) hEl.classList.remove('on');
    if (m && n && Math.hypot(e.offsetX - m.u, e.offsetY - m.v) < 7) Promise.resolve(click(n)).catch(fail);
    draw();
  };
  let sizeRaf = 0;
  const ro = new ResizeObserver(() => {
    cancelAnimationFrame(sizeRaf);
    sizeRaf = requestAnimationFrame(size);
  });
  ro.observe(box);
  size();
  return {
    draw,
    relayout: () => {
      dx = dy = 0;
      k = 1;
      layout();
    },
    destroy: () => {
      cancelAnimationFrame(sizeRaf);
      ro.disconnect();
    },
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
    setArrows: (v) => {
      showArrows = !!v;
      draw();
    },
    setSpill: (s) => {
      spill = s;
      draw();
    },
  };
}

let filter = 'pairs',
  sel = null,
  term = '',
  indexMap,
  limit = 40,
  arrowsOn = true,
  mainSpill = null,
  ruleBData = null,
  ruleBRate = 0.05;

const modes = {
  pairs: 'Bridges',
  ruleb: 'Rule B',
  matches: 'Glue',
  similar: 'Lexical',
  across: 'Model',
  manual: 'Pair',
  decisions: 'Marks',
};

async function analyze(mode = 'compare', restore = false) {
  if (!picks[0] || !picks[1] || picks[0] === picks[1]) throw Error('Select two distinct vaults.');
  await waiting(
    mode === 'connect' ? 'Fitting 5-fold link-held-out ridge logistic model…' : 'Computing pushout join & structural scores…',
    async () => {
      const r = await api('analyze', { ...pairData(), mode });
      result = r;
      ruleBData = null;
      if (!restore) {
        sel = null;
        term = '';
        limit = 40;
        arrowsOn = true;
        mainSpill = null;
        if (typeof resetTopologyState === 'function') resetTopologyState();
        filter =
          mode === 'connect'
            ? 'across'
            : mode === 'similar'
              ? 'similar'
              : entries('pairs').length
                ? 'pairs'
                : entries('matches').length
                  ? 'matches'
                  : 'manual';
      }
      compareView();
    },
  );
}

function entries(k) {
  const r = result;
  if (!r) return [];
  const raw =
    {
      matches: [...r.glue, ...(r.ambiguous || []).map((x) => ({ ...x, uncertain: true }))],
      pairs: r.scored,
      ruleb: ruleBData?.proposals || [],
      similar: r.similar?.candidates,
      across: r.connect?.items,
      decisions: r.decisions,
      manual: [],
    }[k] || [];
  const notesOnly = raw.filter((x) => r.a.nodes[x.a]?.k === 'note' && r.b.nodes[x.b]?.k === 'note');
  if (k !== 'pairs') return notesOnly;
  // Deduplicate symmetric glued pushout vertex pairs (e.g. A:Anchor1<->B:Anchor2 and A:Anchor2<->B:Anchor1)
  const glueA = new Map(r.glue.map((g, gi) => [g.a, 'g' + gi]));
  const glueB = new Map(r.glue.map((g, gi) => [g.b, 'g' + gi]));
  const seen = new Set();
  return notesOnly.filter((x) => {
    const ka = glueA.get(x.a) || 'a' + x.a;
    const kb = glueB.get(x.b) || 'b' + x.b;
    const canon = ka < kb ? ka + '|' + kb : kb + '|' + ka;
    if (seen.has(canon)) return false;
    seen.add(canon);
    return true;
  });
}

function compareView() {
  const nodes = [],
    edges = [];
  indexMap = { a: [], b: [] };
  const overlaps = new Map(result.glue.map((x) => [x.b, x.a]));
  const hasTags = [...result.a.nodes, ...result.b.nodes].some((n) => n.k !== 'note');
  const allowNode = (n) => n.k === 'note' || !!visualPrefs.showTags;
  const keptIds = new Set();

  for (const s of ['a', 'b']) {
    result[s].nodes.forEach((n, i) => {
      if (!allowNode(n)) return;
      if (s === 'b' && overlaps.has(i)) {
        const j = overlaps.get(i);
        const target = nodes.find((nd) => nd.id === 'a' + j);
        if (target) {
          indexMap.b[i] = 'a' + j;
          target.c = 'ab';
          target.b = i;
          return;
        }
      }
      const id = s + i;
      indexMap[s][i] = id;
      keptIds.add(id);
      nodes.push({ id, [s]: i, name: label(n), c: s });
    });
    result[s].edges.forEach(([x, y]) => {
      const ux = indexMap[s][x],
        vy = indexMap[s][y];
      if (ux && vy && keptIds.has(ux) && keptIds.has(vy)) edges.push([ux, vy, true, s]);
    });
  }
  for (const [x, y] of result.links || []) {
    const ux = indexMap.a[x],
      vy = indexMap.b[y];
    if (ux && vy && keptIds.has(ux) && keptIds.has(vy)) edges.push([ux, vy, false, 'x']);
  }

  const headLegend = () =>
    mainSpill
      ? key('Net sender (+)', 'sender') +
        key('Balanced', 'neutral') +
        key('Net receiver (−)', 'receiver') +
        `<span class="smalltxt">${esc(mainSpill.label)}</span>` +
        btn('Clear', 'clearSpill', 'close', 'plain small clearspill')
      : key(bname(picks[0]), 'a') + key(`Glue (${result.glue.length})`, 'ab') + key(bname(picks[1]), 'b');

  const warnHtml = [
    result.stale ? '<p class="warn stage-warn">Vault files or marks changed since this join. Refresh to recompute.</p>' : '',
    ...result.messages.map((m) => `<p class="warn stage-warn">${esc(m)}</p>`),
  ].join('');

  const isExample = picks.some((id) => brain(id)?.kind === 'example');
  const uniqueBridges = entries('pairs').length;

  view(
    'compare',
    `${bname(picks[0])} ⊔ ${bname(picks[1])}`,
    `<div class="stage-canvas-wrap">
      ${graphBox('Pushout comparison between ' + picks.map(bname).join(' and '), headLegend(), warnHtml)}
      <button type="button" class="top-pill drawer-reopen" data-act="toggleDrawer">${ico('panel', 15)}<span>Inspector</span></button>
      <div class="stage-dock-wrap">
        <div class="dock" role="toolbar" aria-label="Graph analysis tools">
          ${btn('Audit A', 'openDiag', 'lab', '', picks[0])}
          ${btn('Audit B', 'openDiag', 'lab', '', picks[1])}
          ${btn('Diff', 'openDiff', 'diff')}
          ${btn('Topology & Spillover', 'math', 'graph', 'primary')}
          <span class="dock-divider" aria-hidden="true"></span>
          ${btn(visualPrefs?.quietEdges ? 'Quiet: on' : 'Quiet edges', 'toggleQuietEdges', '', '', '', `aria-pressed="${!!visualPrefs?.quietEdges}"`)}
          ${btn(arrowsOn ? 'Arrows' : 'Arrows', 'toggleArrows', 'arrow', '', '', `aria-pressed="${arrowsOn}"`)}
          ${hasTags ? btn(visualPrefs?.showTags ? 'Tags: on' : 'Tags', 'toggleTags', '', '', '', `aria-pressed="${!!visualPrefs?.showTags}"`) : ''}
          ${btn('Switch', 'reset', 'swap')}
        </div>
        <p class="truth">${result.a.notes} + ${result.b.notes} → ${joinedNoteCount()} notes · ${uniqueBridges} bridges${isExample ? ' · Fictional benchmark' : ''} · 100% local</p>
      </div>
      <aside class="inspector" aria-label="Candidate analysis">
        <div class="inspector-head">
          <div class="inspector-title">
            <h2 title="${esc(bname(picks[0]) + ' ⊔ ' + bname(picks[1]))}">${esc(bname(picks[0]))} ⊔ ${esc(bname(picks[1]))}</h2>
            <div class="row" style="gap:4px">
              ${ib('Refresh comparison', 'refresh', 'rotate')}
              ${ib('Hide inspector panel', 'toggleDrawer', 'panel')}
            </div>
          </div>
          <div id="controls"></div>
        </div>
        <div class="inspector-body" id="items"></div>
      </aside>
    </div>`,
    `spatial${drawerCollapsed ? ' drawer-collapsed' : ''}`,
  );

  work = graph(nodes, edges, (n) => {
    if (n.a != null && n.b != null && result.a.nodes[n.a].k === 'note' && result.b.nodes[n.b].k === 'note') {
      filter = 'matches';
      sel = entries('matches').find((x) => x.a === n.a && x.b === n.b);
      if (drawerCollapsed) actions.toggleDrawer();
      renderList();
    } else {
      const s = n.a != null ? 'a' : 'b';
      if (result[s].nodes[n[s]].k !== 'note') {
        say(n.name + ' · tag entity');
        return;
      }
      if (drawerCollapsed) actions.toggleDrawer();
      if (filter !== 'manual') setFilterMode('manual');
      $('#pick' + s).value = n[s];
      manualPair();
    }
  });
  work.setArrows(arrowsOn);
  if (mainSpill) work.setSpill(mainSpill);
  renderList();
}

function refreshPlotHead() {
  const el = $('.plothead');
  if (!el) return;
  if (current === 'compare' && result) {
    el.innerHTML = mainSpill
      ? key('Net sender (+)', 'sender') +
        key('Balanced', 'neutral') +
        key('Net receiver (−)', 'receiver') +
        `<span class="smalltxt">${esc(mainSpill.label)}</span>` +
        btn('Clear', 'clearSpill', 'close', 'plain small clearspill')
      : key(bname(picks[0]), 'a') + key(`Glue (${result.glue.length})`, 'ab') + key(bname(picks[1]), 'b');
  } else if (current === 'vaults' && typeof openID !== 'undefined' && openID) {
    el.innerHTML = key(bname(openID), 'a');
  }
}

function setFilterMode(k) {
  filter = k;
  sel = null;
  term = '';
  limit = 40;
  renderList();
}

const titles = (x) => [label(result.a.nodes[x.a]), label(result.b.nodes[x.b])];
function why(x) {
  if (x.uncertain) return 'Ambiguous key · review before gluing';
  if (filter === 'decisions') return { same: 'Glued (same identity)', related: 'Linked (related)', no: 'Kept separate' }[x.mark];
  if (filter === 'matches') return x.confirmed ? 'Author-confirmed identity' : x.kind || 'Exact normalized title match';
  if (filter === 'pairs') return 'via ' + x.through.map((n) => n.l).join(', ');
  if (filter === 'ruleb')
    return `p_null = ${fmt(x.p_null, 4)}${x.words?.length ? ' · ' + x.words.slice(0, 3).join(', ') : ''}`;
  if (filter === 'similar') return x.words.length ? x.words.slice(0, 4).join(', ') : 'TF-IDF cosine ≥ 0.30';
  if (filter === 'across') return '5-fold ridge logit · score ' + x.chance;
  return 'Direct pair inspection';
}

function renderList() {
  const r = result;
  $('#controls').innerHTML = `<div class="tabstrip">${Object.keys(modes)
    .filter((k) => k !== 'decisions' || r.decisions.length)
    .map((k) => {
      const showCount =
        k === 'manual' || (k === 'across' && !r.connect) || (k === 'ruleb' && !ruleBData) ? '' : ' ' + entries(k).length;
      return btn(modes[k] + showCount, 'mode', '', k === filter ? 'active' : '', k, `aria-pressed="${k === filter}"`);
    })
    .join('')}</div>`;
  if (sel && filter !== 'manual') {
    detail();
    return;
  }
  const descriptions = {
    pairs: 'Two-hop unlinked pairs ordered by Resource Allocation.',
    ruleb: 'Within-vault distance ≥ 3 TF-IDF null cutoff.',
    matches: 'Vertices glued in G_A ⊔_S G_B.',
    similar: 'Corpus TF-IDF cosine ≥ 0.30 across cross-vault pairs.',
    across: '5-fold ridge logistic link model.',
    manual: 'Inspect any pair across Vault A and Vault B.',
    decisions: 'Recorded identity and link marks.',
  };
  const list = $('#items');
  list.innerHTML = `<p class="smalltxt" style="margin:0 0 8px">${descriptions[filter]}</p>`;

  if (filter === 'manual') {
    list.innerHTML +=
      ['a', 'b']
        .map(
          (s, idx) =>
            `<label>${key(bname(picks[idx]), s)}<select id="pick${s}">${options(
              [['', 'Select a note'], ...r[s].nodes.flatMap((n, i) => (n.k === 'note' ? [[i, label(n) + (n.file?.includes('/') ? ' · ' + n.file : '')]] : []))],
              sel?.[s],
            )}</select></label>`,
        )
        .join('') + '<div id="chosen"></div>';
    for (const s of ['a', 'b']) $('#pick' + s).onchange = manualPair;
    manualPair();
    return;
  }

  work?.focus([]);

  if (filter === 'ruleb') {
    list.innerHTML += `<div class="ablation-bar">
      <label class="togglechk"><span>Tail r</span>
        <select id="ruleBRateSel" style="width:auto;display:inline-block;margin:0 0 0 6px;padding:4px 8px">
          ${options([['0.1', '0.10'], ['0.05', '0.05'], ['0.02', '0.02'], ['0.01', '0.01']], String(ruleBRate))}
        </select>
      </label>
      ${btn(ruleBData ? 'Recalibrate' : 'Calibrate Rule B', 'runRuleB', 'lab', 'primary small')}
      ${ruleBData ? btn('LaTeX', 'exportRuleBLatex', 'download', 'plain small') + btn('Trace', 'exportRuleBTrace', 'download', 'plain small') + btn('Capsule', 'exportRuleBCapsule', 'lock', 'soft small') : ''}
    </div>`;
    const selEl = $('#ruleBRateSel');
    if (selEl) selEl.onchange = (e) => (ruleBRate = +e.target.value);
    if (!ruleBData) {
      list.innerHTML += `<p class="smalltxt">Calibrates the (1 − r) cutoff from within-vault pairs at distance ≥ 3.</p>`;
      return;
    }
    const nd = ruleBData.null_distribution,
      cv = ruleBData.cross_vault,
      col = cv.if_all_glued;
    list.innerHTML += `<div class="kpi-grid" style="grid-template-columns:1fr 1fr;margin:6px 0 10px">
      <div class="kpi"><small>Cutoff (r=${ruleBData.rate})</small><strong>${fmt(ruleBData.cutoff, 4)}</strong></div>
      <div class="kpi"><small>Far null pairs</small><strong>${nd.far_pairs_total} (${nd.far_pairs_a}+${nd.far_pairs_b})</strong></div>
      <div class="kpi"><small>Cross ≥ bar</small><strong>${cv.passed_cutoff} (${cv.novel_unmatched} new)</strong></div>
      <div class="kpi"><small>1-to-1 / mutual</small><strong>${cv.one_to_one_matching} / ${cv.mutual_best}</strong></div>
    </div>
    <p class="smalltxt" style="margin:0 0 8px">Injectivity: gluing all ${cv.passed_cutoff} proposals collapses ${col.a_notes_merged + col.b_notes_merged} within-vault notes.</p>`;
  }

  if (filter === 'across' && !r.connect) {
    list.innerHTML += `<div class="miniStat"><p class="smalltxt">5-fold held-out ridge logistic model (λ = 1) on within-vault links.</p><div class="row" style="margin-top:8px">${btn('Fit 5-fold link model', 'model', 'graph', 'primary small')}</div></div>`;
    return;
  }
  if (filter === 'similar' && !r.similar) {
    list.innerHTML += btn('Run TF-IDF baseline', 'wording', 'graph', 'soft small');
    return;
  }
  if (filter === 'across' && r.connect) {
    list.innerHTML += `<details><summary>5-fold CV &amp; fitted coefficients</summary><p>${r.connect.proposed.length} temporary mutual-best joins. ${esc(r.connect.folds_higher ?? '—')} folds favored structural+lexical over wording alone.</p><p class="mono">Combined: ${esc(r.connect.heldout.combination.join(', '))}<br>Wording: ${esc(r.connect.heldout.wording_alone.join(', '))}</p><pre>${esc(JSON.stringify({ training: r.connect.inside, coefficients: r.connect.coefficients, heldOut: r.connect.calibration }, null, 2))}</pre></details>`;
  }

  const exportRow =
    filter === 'pairs' && entries('pairs').length
      ? `<div class="row" style="margin:0 0 4px">${btn('CSV', 'exportBridgesCsv', 'download', 'plain small')}${btn('LaTeX', 'exportBridgesLatex', 'download', 'plain small')}</div>`
      : '';
  list.innerHTML += `${exportRow}<input type="search" id="find" placeholder="Filter notes or intermediaries…" aria-label="Filter candidates" value="${esc(term)}"><div id="rows"></div>`;
  $('#find').oninput = (e) => {
    term = e.target.value;
    limit = 40;
    rows();
  };
  rows();
}

function rows() {
  const a = entries(filter)
    .map((x, i) => ({ x, i }))
    .filter(({ x }) => [...titles(x), why(x)].join(' ').toLowerCase().includes(term.toLowerCase()));
  const primaryMetric = (x) => {
    if (filter === 'pairs') return `RA ${fmt(x.ra, 3)}`;
    if (filter === 'ruleb') return `cos ${fmt(x.score, 3)}`;
    if (filter === 'similar') return `cos ${fmt(x.score, 3)}`;
    if (filter === 'across') return `p ${x.chance}`;
    if (filter === 'matches') return 'glued';
    return '';
  };
  const secondaryMetric = (x) => {
    if (filter === 'pairs') return `cos ${fmt(x.sim, 2)} · J ${fmt(x.ja, 2)} · |C| ${x.shared}`;
    if (filter === 'ruleb') return [x.in_one_to_one ? '1-to-1' : '', x.is_mutual_best ? 'mutual' : '', x.already_glued ? 'glued' : ''].filter(Boolean).join(' · ');
    if (filter === 'across') return `cos ${fmt(x.sim, 2)} · |C| ${x.shared}`;
    return '';
  };
  $('#rows').innerHTML =
    a
      .slice(0, limit)
      .map(({ x, i }) => {
        const [u, v] = titles(x);
        const rightMeta = secondaryMetric(x);
        return `<button type="button" class="row-item" data-act="detail" data-id="${i}">
          <div class="row-top">
            <strong>${esc(u)}${u === v ? '' : ' ↔ ' + esc(v)}</strong>
            <span class="row-metric">${esc(primaryMetric(x))}</span>
          </div>
          <div class="row-sub">
            <span>${esc(why(x))}</span>
            ${rightMeta ? `<span class="mono">${esc(rightMeta)}</span>` : ''}
          </div>
        </button>`;
      })
      .join('') +
    (a.length > limit ? btn('Show more', 'more', 'down', 'plain small') : '') +
    (!a.length ? `<div class="empty"><p>${term ? 'No pairs match this filter.' : 'No candidate pairs in this view.'}</p></div>` : '');
}

function manualPair() {
  const a = $('#picka').value,
    b = $('#pickb').value;
  sel = null;
  $('#chosen').innerHTML = '';
  work?.focus([indexMap.a[a], indexMap.b[b]].filter(Boolean));
  if (a !== '' && b !== '') {
    sel = { a: +a, b: +b };
    detail();
  }
}

function selectedCard(x) {
  return state.saved.find((c) =>
    ['a', 'b'].every((s, i) => c.identity.some(([id, k]) => id === picks[i] && k === 'note:' + result[s].nodes[x[s]].file)),
  );
}

function detail() {
  const r = result,
    x = sel,
    card = selectedCard(x),
    decision = r.decisions.find((d) => d.a === x.a && d.b === x.b),
    t = titles(x),
    ids = [indexMap.a[x.a], indexMap.b[x.b], ...(x.through || []).map((n) => indexMap.a[n.a] || indexMap.b[n.b])].filter(Boolean);
  work?.focus(ids);
  const pane = $(filter === 'manual' ? '#chosen' : '#items');
  const calcHtml =
    filter === 'pairs'
      ? `<div class="telemetry"><span>RA ${fmt(x.ra)}</span><span>AA ${fmt(x.aa)}</span><span>J ${fmt(x.ja)}</span><span>|C| ${x.shared}</span><span>cos ${fmt(x.sim)}</span></div>
         <p class="smalltxt" style="margin-top:6px">Intermediaries: ${x.through.map((n) => `${esc(n.l)} (k=${n.links}, 1/k=${(1 / n.links).toFixed(3)})`).join(' · ')}</p>`
      : filter === 'ruleb'
        ? `<div class="telemetry"><span>cos ${fmt(x.score)}</span><span>bar ${fmt(ruleBData?.cutoff)}</span><span>p_null ${fmt(x.p_null)}</span><span>${x.in_one_to_one ? '1-to-1' : 'non-1-to-1'}</span></div>`
        : filter === 'similar'
          ? `<div class="telemetry"><span>TF-IDF cos ${fmt(x.score)}</span><span>bar ${r.similar.threshold}</span></div>`
          : filter === 'across'
            ? `<div class="telemetry"><span>logit ${x.chance}</span><span>cos ${fmt(x.sim)}</span><span>|C| ${x.shared}</span></div>`
            : '';

  const aHasLinks =
    r.a.edges.some(([u, v]) => u === x.a || v === x.a) ||
    (r.links || []).some(([u]) => u === x.a) ||
    r.glue.some((g) => g.a === x.a && r.b.edges.some(([u, v]) => u === g.b || v === g.b));
  const focusTarget = aHasLinks ? 'a:' + x.a : 'b:' + x.b;

  pane.innerHTML = `${filter !== 'manual' ? btn('Back to ' + modes[filter], 'backList', 'back', 'plain small') : ''}
    <div class="pairinfo">${['a', 'b']
      .map((s, i) => {
        const n = r[s].nodes[x[s]];
        const fmEntries = Object.entries(n.fm || {});
        const fmLine = fmEntries.length ? `<p class="mono" style="font-size:0.72rem;margin-top:6px">${fmEntries.map(([fk, fv]) => `${esc(fk)}: ${esc(fv)}`).join(' · ')}</p>` : '';
        return `<div>${key(bname(picks[i]), s)}<h3>${esc(t[i])}</h3><p>${esc(n.x || 'No body text.')}</p>${fmLine}</div>`;
      })
      .join('')}</div>
    <p class="reason">${esc(why(x))}</p>
    ${calcHtml}
    <div class="row pad">
      ${card ? btn('Open saved', 'openSavedPair', 'saved', 'soft small', card.id) : btn('Save pair', 'keep', 'saved', 'primary small')}
      ${btn('2-hop lens', 'mathFocus', 'focus', 'soft small', focusTarget)}
    </div>
    <div class="rule">
      <h4>Pushout mark</h4>
      <div class="row">${[['same', 'Glue'], ['related', 'Link'], ['no', 'Separate'], ...(decision ? [['unmarked', 'Clear']] : [])]
        .map(([k, v]) => btn(v, 'mark', '', decision?.mark === k ? 'active small' : 'small', k))
        .join('')}</div>
      <p class="smalltxt">Saved to <code>vault_marks_*.jsonl</code> and recomputes the pushout join.</p>
    </div>`;
  if (filter !== 'manual') pane.scrollTop = 0;
}

function joinedNoteCount() {
  if (!result) return 0;
  const aNotes = result.a.nodes.filter((n) => n.k === 'note').length;
  const bNotes = result.b.nodes.filter((n) => n.k === 'note').length;
  const matched = result.glue.filter((g) => result.a.nodes[g.a]?.k === 'note' && result.b.nodes[g.b]?.k === 'note').length;
  return aNotes + bNotes - matched;
}

Object.assign(actions, {
  zoom: (id) => work?.zoom(+id),
  toggleDrawer: () => {
    drawerCollapsed = !drawerCollapsed;
    main.classList.toggle('drawer-collapsed', drawerCollapsed);
    work?.relayout();
  },
  toggleTags: () => {
    visualPrefs.showTags = !visualPrefs.showTags;
    savePrefs();
    if (current === 'compare' && result) compareView();
  },
  mode: setFilterMode,
  more: () => {
    limit += 40;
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
  refresh: () => analyze(),
  model: () => analyze('connect'),
  wording: () => analyze('similar'),
  toggleArrows: () => {
    arrowsOn = !arrowsOn;
    work?.setArrows(arrowsOn);
    const b = $('[data-act="toggleArrows"]');
    if (b) {
      b.setAttribute('aria-pressed', String(arrowsOn));
    }
  },
  clearSpill: () => {
    mainSpill = null;
    work?.setSpill(null);
    refreshPlotHead();
  },
  runRuleB: async () => {
    ruleBData = await waiting(`Calibrating within-vault Rule B null (r = ${ruleBRate})…`, () =>
      api('rule-b', {
        ...pairData(),
        rate: ruleBRate,
        strip_links: typeof stripLinks !== 'undefined' ? stripLinks : true,
        strip_code: typeof stripCode !== 'undefined' ? stripCode : true,
        include_frontmatter: typeof includeFrontmatter !== 'undefined' ? includeFrontmatter : false,
        extra_stopwords: typeof extraStopwords !== 'undefined' ? extraStopwords : '',
      }),
    );
    renderList();
  },
  exportRuleBLatex: () => {
    if (!ruleBData?.latex) return;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.tex`, ruleBData.latex, 'application/x-tex');
  },
  exportRuleBTrace: () => {
    if (!ruleBData?.trace) return;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.trace.json`, JSON.stringify(ruleBData.trace, null, 2) + '\n', 'application/json');
  },
  exportRuleBCapsule: () => {
    if (!ruleBData) return;
    return exportCapsuleDownload(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-rule-b.repro.json`, {
      kind: 'rule-b-calibration',
      ...pairData(),
      rate: ruleBData.rate,
      strip_links: ruleBData.ablation?.strip_links ?? true,
      strip_code: ruleBData.ablation?.strip_code ?? true,
      include_frontmatter: ruleBData.ablation?.include_frontmatter ?? false,
      extra_stopwords: (ruleBData.ablation?.extra_stopwords || []).join(','),
    });
  },
  exportBridgesCsv: () => {
    const items = entries('pairs');
    const lines = ['vault_a_note,vault_b_note,ra,adamic_adar,jaccard,common_neighbors,tfidf_cosine,intermediaries'];
    const csvCell = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
    for (const x of items) {
      const [u, v] = titles(x);
      lines.push([csvCell(u), csvCell(v), fmt(x.ra, 6), fmt(x.aa, 6), fmt(x.ja, 6), x.shared, fmt(x.sim, 6), csvCell(x.through.map((n) => n.l).join('; '))].join(','));
    }
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-bridges.csv`, lines.join('\n') + '\n', 'text/csv');
  },
  exportBridgesLatex: () => {
    const items = entries('pairs').slice(0, 25);
    const body = items
      .map((x) => {
        const [u, v] = titles(x);
        return `    ${escTex(u)} & ${escTex(v)} & ${fmt(x.ra, 4)} & ${fmt(x.aa, 4)} & ${fmt(x.ja, 4)} & ${x.shared} & ${fmt(x.sim, 4)} \\\\`;
      })
      .join('\n');
    const tex = `% Requires \\usepackage{booktabs}\n\\begin{table}[htbp]\n  \\centering\n  \\caption{Top two-hop cross-graph bridge candidates (${escTex(bname(picks[0]))} and ${escTex(bname(picks[1]))}).}\n  \\label{tab:bridges}\n  \\begin{tabular}{llrrrrr}\n    \\toprule\n    Vault A & Vault B & RA & AA & Jaccard & $|C|$ & TF-IDF \\\\\n    \\midrule\n${body}\n    \\bottomrule\n  \\end{tabular}\n\\end{table}\n`;
    download(`${fname(bname(picks[0]) + '-' + bname(picks[1]))}-bridges.tex`, tex, 'application/x-tex');
  },
  keep: async () => {
    if (result.stale) throw Error('Refresh the comparison first.');
    const listKey = filter === 'decisions' || filter === 'ruleb' ? 'manual' : filter;
    state.saved = await api('keep', {
      ...pairData(),
      i: sel.a,
      j: sel.b,
      list: listKey,
      why: why(sel),
      score: sel.score ?? sel.ra ?? sel.chance ?? '',
    });
    nav();
    detail();
    say('Candidate pair saved.');
  },
  mark: async (mark) => {
    if (result.stale) throw Error('Refresh the comparison first.');
    await api('mark', { ...pairData(), i: sel.a, j: sel.b, mark });
    result.stale = true;
    await analyze();
    if (mark !== 'unmarked') setFilterMode('decisions');
    say(mark === 'unmarked' ? 'Mark cleared.' : 'Pushout join updated.');
  },
});
