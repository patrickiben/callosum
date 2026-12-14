'use strict';
// Both levels read the same results. Changing the explanation never changes the calculation.
let overview = true,
  chosenPair = -1,
  sender = -1;
const pointValue = (x) =>
  Math.abs(x) < 1e-10 ? '0' : Math.abs(x) < 0.0005 ? 'under 0.1' : String(+Math.abs(100 * x).toFixed(1));
const pointText = (x) => pointValue(x) + (pointValue(x) === '1' ? ' point' : ' points');
const displayName = (i) => esc(study.names[i]);
function plainReason(k, x, extra) {
  let why = '';
  if (k === 'pairs')
    why =
      'Both topics have a link to ' +
      x.through.map((n) => esc(n.l)).join(' and ') +
      '. A meeting point with only a few links tells us more about this particular pair than one linked to everything.';
  if (k === 'similar')
    why =
      'The notes use some of the same words. A word that appears in just a few notes counts more than one used everywhere. Compare what each person means before joining them.';
  if (k === 'across')
    why =
      'This pair resembles links already drawn inside the maps. The model checks how often it can spot links we hid from it. Only you can say if this would be a useful collaboration.';
  return why ? `<p>${why}</p><details><summary>Show the calculation</summary>${extra}</details>` : extra;
}
function mathSwitch() {
  return `<div class="how"><span>How much detail?</span><div class="switch">${btn('Walk me through it', 'level', '', overview ? 'active' : '', 'guide', `aria-pressed="${overview}"`)}${btn('Show the math', 'level', '', overview ? '' : 'active', 'math', `aria-pressed="${!overview}"`)}</div></div>`;
}
function mathBar() {
  const sc = study?.scope || { kind: 'full', included: study.names.length, total: study.names.length };
  const stepWord = sc.hops === 1 ? 'step' : 'steps';
  const scopeText =
    sc.kind === 'neighborhood'
      ? `<strong>Around “${esc(sc.seed)}”</strong> · ${sc.included} of ${sc.total} topics (${sc.hops} ${stepWord} out${sc.truncated ? ', up to 48' : ''})`
      : `<strong>Whole map</strong> · ${sc.included} topics`;
  const scopeBtns =
    sc.kind === 'neighborhood'
      ? btn('Change topic', 'openFocus', 'focus', 'plain small') +
        (sc.total <= 48 ? btn('Whole map', 'mathWhole', '', 'plain small') : '')
      : btn('Focus on one topic', 'openFocus', 'focus', 'plain small');
  const stripToggle =
    mathTab !== 'spread'
      ? `<label class="togglechk"><input type="checkbox" id="stripLinksToggle" ${study.strip_links ? 'checked' : ''}><span>Ignore link names in wording</span></label>`
      : '';
  return `<div class="mathbar"><div class="row"><span>${scopeText}</span>${scopeBtns}</div>${stripToggle}</div>`;
}
function wireMathBar() {
  const el = $('#stripLinksToggle');
  if (el) {
    el.onchange = async () => {
      if (busy) {
        el.checked = !!study?.strip_links;
        return;
      }
      stripLinks = el.checked;
      await runMath({ keepTab: true });
    };
  }
}
const words = {
  lenses: [
    [
      'Neighbors',
      'Topics linked to a topic. Here we count a link in either direction. Jaccard is the share of all distinct neighbors that both topics have in common.',
    ],
    [
      'TF-IDF and cosine',
      'A note becomes a list of word weights. Words common throughout the collection get less weight. Cosine asks how closely the word patterns line up.',
    ],
    [
      'Spearman ρ',
      'Sort all pairs by each score. A value near +1 means similar order, near −1 means reverse order, and near zero means little consistent tendency. It does not measure the sizes of the gaps.',
    ],
    [
      'Pairwise RMS',
      'Root mean square of the gaps. Square the difference for each pair, average those squares and take a square root. It gives bigger gaps extra weight. Multiply by 100 to get the point scale in the walkthrough.',
    ],
    [
      'Separation, z and p',
      'Separation measures how much more alike topics are inside a group. z counts standard deviations from the average of shuffled groups. p compares against groups that did at least as well after shuffling. Neither gives the chance that your idea works.',
    ],
    [
      'Graph burning and BIC',
      'Graph burning asks how quickly every topic could be reached by starting at one more topic each round. BIC compares how well two models describe the links while charging for added complexity.',
    ],
  ],
  shape: [
    ['Cutoff', 'The minimum score for a connection to count. A higher cutoff keeps fewer connections.'],
    [
      'Component and loop',
      'A component is a group you can travel through without a gap. A topic alone counts as one group. A loop goes around a hole that connected triangles cannot fill.',
    ],
    [
      'Filtration, H₁ and 𝔽₂',
      'A filtration adds connections in order. H₁ tracks independent loops. Working over 𝔽₂ means that two copies of the same edge cancel.',
    ],
    [
      'Bottleneck distance',
      'Match bars between the two pictures as closely as possible. The score is the largest shift in the best matching. Short unmatched bars can shrink away at half their length.',
    ],
    [
      'Mean-centering',
      'Move each picture by its own average similarity. This checks whether a difference remains after removing a general tendency for one score to run higher.',
    ],
    [
      'Pairwise RMS',
      'A separate check on every pair of topics, including pairs outside loops. Larger differences count more. It stays fixed while you move the cutoff.',
    ],
  ],
  spread: [
    [
      'TO, FROM and NET',
      'TO adds up what a topic sends to others. FROM counts what it receives. NET subtracts FROM from TO. These are scenario results, not measured influence.',
    ],
    [
      'Connectedness',
      'Average share of modeled variation arriving from other topics. It summarizes the whole map and does not tell you which way an idea travels.',
    ],
    [
      'IRF and Φ',
      'An impulse response follows one small push over successive steps. IRF here adds what reaches other topics. Φ is a table of the fraction sent along each arrow in one step.',
    ],
  ],
};
function glossary() {
  return `<details class="dictionary"><summary>What do these terms mean?</summary>${words[mathTab].map(([k, v]) => `<p><strong>${k}</strong> · ${v}</p>`).join('')}</details>`;
}
actions.level = (id) => {
  overview = id === 'guide';
  mathView();
  $(`[data-act=level][data-id="${id}"]`).focus();
};
function mathView() {
  if (!overview) {
    technicalView();
    return;
  }
  const d = study,
    tab = mathTab;
  const controls = `<div class="pills">${[
    ['lenses', 'Words & links'],
    ['shape', 'Loops & gaps'],
    ['spread', 'What spreads?'],
  ]
    .map(([k, l]) => btn(l, 'mathTab', '', tab === k ? 'active' : '', k, `aria-pressed="${tab === k}"`))
    .join('')}</div>${mathSwitch()}`;
  const question = {
    lenses: 'Do the same ideas show up in different words?',
    shape: 'What holds the map together?',
    spread: 'Where might an idea travel?',
  }[tab];
  const preface = {
    lenses:
      'Pick two topics. We can compare the other topics they link to and the words used to describe them.',
    shape:
      'Try a simple example, then see what happens on your maps. Move the slider to decide how similar two topics must be to draw a line.',
    spread:
      'Imagine each topic passes along part of a message, split equally among the arrows leaving it. This is a what-if exercise.',
  }[tab];
  show(
    'Explore the math',
    `${controls}${mathBar()}<div class="lesson"><h3>${question}</h3><p>${preface}</p><div id="walk"></div></div>
 <details><summary>Which topics did we use?</summary><p>We counted each match once. That leaves ${countText(d.names.length, 'topic', 'topics')} and ${countText(d.pairs.length, 'possible pair', 'possible pairs')}. Tags and links to missing notes are left out. ${d.strip_links ? 'Link names are left out of note wording so links don’t raise the wording score.' : 'Link names are included in wording, so the two views can overlap.'}</p></details>
 <div class="row">${btn('Download calculations', 'saveMath', 'download', 'plain')}<small>Includes topic names and links</small></div>`,
    true,
  );
  wireMathBar();
  if (tab === 'lenses') walkPairs();
  else if (tab === 'shape') walkLoops();
  else walkSpread();
}
function gapHelp() {
  return `<details><summary>How big are the differences overall?</summary>
 <p>Across ${countText(study.pairs.length, 'pair', 'pairs')}, the gap comes to <strong>${pointText(study.rms)} on a 100-point scale</strong> when we give extra weight to big differences. Zero means every pair gets the same score from both views.</p>
 <p>For example, imagine two pairs. Their gaps are 0 and 40 points. An ordinary average gives 20. Giving the larger gap extra weight gives about 28.3. This measure is called the root mean square, or RMS.</p>
 <details><summary>Show me how 28.3 works</summary><ol><li>Multiply each gap by itself. You get 0 × 0 = 0 and 40 × 40 = 1,600.</li><li>Find the middle of those two results. (0 + 1,600) ÷ 2 = 800.</li><li>Find the number that gives 800 when multiplied by itself. It’s about 28.3. This brings the answer back to points.</li></ol></details>
 <p>Large gaps can be worth a conversation. No score tells you the odds of a successful project.</p></details>`;
}
function walkPairs() {
  const d = study,
    order = d.pairs.map((_, i) => i),
    gap = (i) => Math.abs(d.pairs[i][2] - d.pairs[i][3]);
  order.sort((a, b) => gap(b) - gap(a));
  if (chosenPair < 0) chosenPair = order[0];
  $('#walk').innerHTML = `<label>Topic pairs, largest differences first<select id="duo">${options(
    order.map((i) => {
      const [a, b] = d.pairs[i];
      return [i, d.names[a] + ' & ' + d.names[b]];
    }),
    chosenPair,
  )}</select></label>
 <div id="evidence" aria-live="polite"></div>${gapHelp()}<details><summary>What can I do with this?</summary><p>Pick a pair with a large gap. Ask whether two people use different words for the same activity, or use the same word for different things. Return to Explore and use Pick two to review a pair from opposite maps.</p></details>`;
  function update() {
    const [a, b, links, text] = d.pairs[chosenPair],
      terms = d.examples[chosenPair];
    const near = (id) =>
      new Set(d.edges.filter((edge) => edge.includes(id)).map(([u, v]) => (u === id ? v : u)));
    const left = near(a),
      right = near(b),
      common = [...left].filter((i) => right.has(i)),
      all = new Set([...left, ...right]);
    const list = (ids) =>
      ids.slice(0, 4).map(displayName).join(', ') +
      (ids.length > 4 ? ' and ' + (ids.length - 4) + ' others' : '');
    function scoreRow(title, score, detail, c) {
      return `<div class="scoreline ${c}"><div class="between"><strong>${title}</strong><strong>${pointValue(score)} / 100</strong></div><progress aria-label="${title}" max="100" value="${100 * score}"></progress><p>${detail}</p></div>`;
    }
    const byLinks = all.size
      ? common.length
        ? all.size === 1
          ? `Both connect only to ${list(common)}, so their links match perfectly.`
          : `Both connect to ${list(common)}. Of the ${all.size} topics connected to either one, ${common.length} connect to both.`
        : 'They have no neighboring topics in common.'
      : 'Neither has a link to another topic. With no overlap to count, the link score is zero.';
    const byWords = terms.length
      ? 'Shared words include “' +
        terms.map(esc).join('”, “') +
        '”. The score rises when the notes use the same words in similar proportions. Rarer words count more.'
      : 'We found no shared words after filtering common terms.';
    const message =
      links === text
        ? 'These views give this pair the same score.'
        : links > text
          ? 'These topics connect to similar things, even if people describe them differently.'
          : 'The words match more closely than the links. Ask what the two descriptions have in common.';
    $('#evidence').innerHTML =
      `${scoreRow('Other topics in common', links, byLinks, 'a')}${scoreRow('Similar wording', text, byWords, 'b')}
   <div class="reading"><h4>${pointText(gap(chosenPair))} apart</h4><p>${message} A score of 100 means a complete match on that measure.</p></div>`;
  }
  $('#duo').onchange = (e) => {
    chosenPair = +e.target.value;
    update();
  };
  update();
}
function memberships(d, i, cut) {
  const parts = d.names.map((_, j) => j);
  for (const [u, v, s, t] of d.pairs) {
    if ((i ? t : s) < cut) continue;
    const a = parts[u],
      b = parts[v];
    if (a !== b)
      parts.forEach((k, j) => {
        if (k === b) parts[j] = a;
      });
  }
  return [...new Set(parts)]
    .map((k) => parts.flatMap((v, j) => (k === v ? [j] : [])))
    .sort((a, b) => b.length - a.length);
}
function walkLoops() {
  const d = study;
  $('#walk').innerHTML = `<div class="walkbox">
 <div class="sketch"><svg viewBox="0 0 180 140" id="square" aria-hidden="true"></svg><small>Four-topic example</small></div>
 <div><h4 id="exTitle"></h4><p id="explain"></p>
 <div class="pills">${[
   [90, 'Break apart'],
   [55, 'Make a loop'],
   [25, 'Fill the gap'],
 ]
   .map(([v, l]) => btn(l, 'square', '', 'small', v))
   .join('')}</div></div></div>
 <label for="cut" class="between">Minimum similarity <output id="level"></output></label>
 <input type="range" min="0" max="100" step="1" value="${Math.round(threshold * 100)}" id="cut">
 <div class="between ends"><span>Keep every pair</span><span>Keep only exact matches</span></div>
 <div id="barcode" aria-live="polite"></div>
 <details><summary>Why count loops?</summary><p>Groups tell you where you can get from one topic to another. Loops show where there is a way around a gap. In a filled triangle, all three topics are already linked to each other. We count the holes that remain after filling in every triangle.</p><p>In Show the math, every horizontal bar tracks one loop as the minimum changes. Longer bars mean a loop survives more settings. The distances there compare the whole range of settings.</p></details>${gapHelp()}`;
  function update() {
    const on = threshold <= 0.8,
      full = threshold <= 0.35,
      pts = [
        [34, 22],
        [146, 22],
        [146, 118],
        [34, 118],
      ];
    $('#square').innerHTML = `${full ? '<rect x="34" y="22" width="112" height="96" class="wash"/>' : ''}
  <path d="M34 22H146V118H34Z" class="${on ? 'edge' : 'ghost'}"/>
  ${full ? '<path d="M34 22L146 118" class="edge"/>' : ''}
  ${pts.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="14"/><text x="${x}" y="${y + 5}">${'ABCD'[i]}</text>`).join('')}`;
    $('#exTitle').textContent = full
      ? 'The gap fills in'
      : on
        ? 'A path around a gap'
        : 'Four separate topics';
    $('#explain').textContent = full
      ? 'The diagonal scores 35. It splits the square into two triangles. We fill both, so no hole remains.'
      : on
        ? 'The sides score 80. They form a square with a hole in the middle. Lower the slider to 35 to add a shortcut.'
        : 'Each side scores 80, below your minimum. Lower the slider to 80 to connect the four topics.';
    $('#level').textContent = Math.round(threshold * 100) + ' out of 100';
    $('#cut').setAttribute('aria-valuetext', $('#level').textContent);
    const stats = d.raw.map((s, i) => {
      const groups = memberships(d, i, threshold);
      return { groups, loops: s.bars.filter(([b, e]) => b <= -threshold && -threshold < e).length };
    });
    $('#barcode').innerHTML =
      `<h4>On the maps you’re comparing</h4><div class="two">${stats.map(({ groups, loops }, i) => `<div class="miniStat">${key(i ? 'By similar wording' : 'By shared neighbors', i ? 'b' : 'a')}<strong>${countText(groups.length, 'group', 'groups')} · ${countText(loops, 'loop', 'loops')}</strong></div>`).join('')}</div>
  <p>${stats[0].groups.length === stats[1].groups.length ? 'Both views have the same number of groups. Their members can still differ.' : 'At this setting, ' + (stats[0].groups.length < stats[1].groups.length ? 'links' : 'words') + ' bring the topics into fewer groups.'} One topic on its own counts as a group.</p>
  <details><summary>Which topics are together?</summary>${stats.map(({ groups }, i) => `<h4>${i ? 'Wording' : 'Shared neighbors'}</h4><ol>${groups.map((g) => `<li>${g.map(displayName).join(', ')}</li>`).join('')}</ol>`).join('')}</details>`;
  }
  $('#cut').oninput = (e) => {
    threshold = +e.target.value / 100;
    update();
  };
  actions.square = (id) => {
    $('#cut').value = id;
    threshold = +id / 100;
    update();
  };
  update();
}

function walkSpread() {
  const d = study;
  if (!d.arrows.length) {
    $('#walk').innerHTML =
      '<div class="tip">Draw a link between topics to follow a message. Matching words alone don’t tell us which way to send it.</div>';
    return;
  }
  $('#walk').innerHTML = `<div class="two"><label>How much travels on?<select id="alpha">${options(
    [
      ['0.3', '30%'],
      ['0.6', '60%'],
      ['0.9', '90%'],
    ],
    alpha,
  )}</select></label>
 <label>Which way?<select id="direction">${options(
   [
     ['0', 'Follow the arrows'],
     ['1', 'Reverse every arrow'],
   ],
   direction,
 )}</select></label></div>
 <div id="spillGraph"></div><div id="routing"></div><div id="spill" aria-live="polite"></div>`;
  function update() {
    const scene = d.scenarios[alpha][+direction],
      order = d.names.map((_, i) => i).sort((a, b) => scene.net[b] - scene.net[a]);
    const links = direction === '0' ? d.arrows : d.arrows.map(([u, v]) => [v, u]);
    const out = (i) => links.filter(([a, b]) => a === i).map(([a, b]) => b);
    if (sender === -1 || sender >= d.names.length) sender = order.find((i) => out(i).length) ?? order[0];
    renderSpillGraph($('#spillGraph'), d, scene, {
      focusNode: sender,
      cascade: true,
      technical: false,
      onPick: (idx) => {
        sender = idx;
        update();
      },
    });
    const next = out(sender),
      share = (100 * Number(alpha)) / next.length;
    const chances = new Map();
    for (const i of next) {
      const further = out(i);
      for (const j of further)
        chances.set(j, (chances.get(j) || 0) + (share * Number(alpha)) / further.length);
    }
    const amount = (x) => String(+x.toFixed(2));
    const recipient = (i, x) => `<li>${displayName(i)} · ${amount(x)} units</li>`;
    $('#routing').innerHTML = `<label>Start with 100 units at<select id="startNode">${options(
      d.names.map((name, i) => [i, name]),
      sender,
    )}</select></label>`;
    $('#startNode').onchange = (e) => {
      sender = +e.target.value;
      update();
      $('#startNode').focus();
    };
    const hi = order[0],
      lo = order.at(-1);
    $('#spill').innerHTML =
      `<div class="two"><div class="miniStat"><strong>After one step</strong>${next.length ? `<p>${Math.round(100 * Number(alpha))} units split ${next.length === 1 ? 'along one arrow' : 'evenly among ' + next.length + ' arrows'}.</p><ul>${next.map((i) => recipient(i, share)).join('')}</ul>` : '<p>No arrows leave this topic. The message stops here.</p>'}</div>
  <div class="miniStat"><strong>After two steps</strong>${chances.size ? `<p>Each recipient passes on the same fraction.</p><ul>${[...chances].map(([j, x]) => recipient(j, x)).join('')}</ul>` : '<p>No more arrows carry this message.</p>'}</div></div>
  <div class="reading"><h4>Across the whole map</h4><p>${scene.net[hi] > 1e-10 ? `If we try starting everywhere, <strong>${displayName(hi)}</strong> is among the strongest senders. <strong>${displayName(lo)}</strong> is among the strongest receivers.` : 'Sending and receiving balance out across these topics.'} Try reversing the arrows to see what changes.</p></div>
  <details><summary>How is the whole map different?</summary><p>The two steps above follow one message. The comparison starts a separate signal at every topic and follows each for ten time points. It compares how much variation each topic contributes to others with how much it receives. Changing just the starting topic leaves this comparison alone.</p><p>The arrows here come from links people made in their notes. They do not establish who will influence whom in real life.</p></details>`;
  }
  $('#alpha').onchange = (e) => {
    alpha = e.target.value;
    update();
  };
  $('#direction').onchange = (e) => {
    direction = e.target.value;
    update();
  };
  update();
}
