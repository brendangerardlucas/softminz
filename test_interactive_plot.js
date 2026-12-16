'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const plot = require('./interactive_plot.js');

class MockEl {
  constructor(tag) {
    this.tagName = tag;
    this.textContent = '';
    this.className = '';
    this.hidden = false;
    this.style = {};
    this.dataset = {};
    this.attributes = {};
    this.children = [];
    this.events = {};
    this.parentElement = null;
    this.classes = new Set();
    this.classList = {
      add: (...ns) => ns.forEach(n => this.classes.add(n)),
      remove: (...ns) => ns.forEach(n => this.classes.delete(n)),
      toggle: (n, on) => { if (on) this.classes.add(n); else this.classes.delete(n); },
      contains: n => this.classes.has(n),
    };
  }
  set innerHTML(_) { throw new Error('Untrusted data must not enter innerHTML'); }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[camel] = String(v);
    }
    if (k === 'class') this.className = String(v);
  }
  getAttribute(k) { return this.attributes[k] ?? null; }
  removeAttribute(k) { delete this.attributes[k]; }
  append(...nodes) {
    for (const n of nodes) {
      if (n && typeof n === 'object') n.parentElement = this;
      this.children.push(n);
    }
  }
  replaceChildren(...nodes) {
    this.children = [];
    this.append(...nodes);
  }
  addEventListener(k, fn) {
    if (!this.events[k]) this.events[k] = [];
    this.events[k].push(fn);
  }
  dispatch(k, ev = {}) {
    for (const fn of (this.events[k] || [])) fn(ev);
  }
  findAll(pred, out = []) {
    if (pred(this)) out.push(this);
    for (const c of this.children) if (c && typeof c === 'object' && c.findAll) c.findAll(pred, out);
    return out;
  }
  allText() {
    let s = this.textContent || '';
    for (const c of this.children) {
      if (typeof c === 'string') s += c;
      else if (c && c.allText) s += ' ' + c.allText();
    }
    return s;
  }
}

function samplePayload() {
  return {
    cohort_size: 4,
    generated: '2026-12-16',
    components: [
      {key: 'fc', label: 'FrontierCode-AA 2.0'},
      {key: 'tb', label: 'Terminal-Bench 4.1'},
      {key: 'si', label: 'AA Safety Index (inverted, −z)'},
    ],
    models: [
      {slug: 'm1', name: 'Antigravity CLI - Neon', rank: 1, frontier: true, z: [1.138118894, 0.80, -0.50], mean_z: 0.479372965, worst_z: -0.50, softminz: 0.25, cost_task: 6.86},
      {slug: 'm2', name: 'Codex - Terra', rank: 2, frontier: true, z: [1.403595288, 0.20, 0.60], mean_z: 0.734531763, worst_z: 0.20, softminz: 0.61, cost_task: 1.53},
      {slug: 'm3', name: 'Claude Code - Opus', rank: 3, frontier: false, z: [0.90, 0.70, -0.80], mean_z: 0.266666667, worst_z: -0.80, softminz: 0.05, cost_task: 12.61},
      {slug: 'm4', name: 'Muse Code - Unpriced', rank: 4, frontier: false, z: [-0.50, -0.20, 0.10], mean_z: -0.20, worst_z: -0.50, softminz: -0.24, cost_task: null},
    ],
  };
}

function makeDoc(payloadText) {
  const byId = {};
  const dataEl = new MockEl('script');
  dataEl.textContent = payloadText;
  byId['h2h-split-off-data'] = dataEl;

  const fallbackImg = new MockEl('img');
  fallbackImg.className = 'plot';
  const container = new MockEl('div');
  container.hidden = true;
  container.setAttribute('data-plot', 'h2h-split-off');
  container.setAttribute('data-title', 'SoftMinZ vs cost — K=3');
  const viewWrap = new MockEl('div');
  viewWrap.append(fallbackImg, container);

  const doc = {
    getElementById: id => byId[id] || null,
    createElement: tag => new MockEl(tag),
    createElementNS: (_ns, tag) => new MockEl(tag),
    querySelectorAll: sel => sel === '[data-plot]' ? [container] : [],
  };
  return {doc, container, fallbackImg, dataEl};
}

test('nextSelection keeps up to two most recently clicked models and toggles off on re-click', () => {
  assert.deepEqual(plot.nextSelection([], 'a'), ['a']);
  assert.deepEqual(plot.nextSelection(['a'], 'b'), ['a', 'b']);
  assert.deepEqual(plot.nextSelection(['a', 'b'], 'c'), ['b', 'c']);
  assert.deepEqual(plot.nextSelection(['a'], 'a'), []);
  assert.deepEqual(plot.nextSelection(['a', 'b'], 'a'), ['b']);
  assert.deepEqual(plot.nextSelection(['a', 'b'], 'b'), ['a']);
});

test('mount renders SVG points for priced models only, hides fallback image, and shows breakdown then comparison', () => {
  const {doc, container, fallbackImg} = makeDoc(JSON.stringify(samplePayload()));
  const handles = plot.mount(doc);
  assert.equal(handles.length, 1);
  assert.equal(container.hidden, false);
  assert.equal(fallbackImg.hidden, true);

  // Only the 3 priced models appear as plotted points (unpriced m4 is excluded from log-cost axis).
  const pointHits = container.findAll(el => el.getAttribute('data-point-slug') !== null);
  assert.equal(pointHits.length, 3);
  assert.deepEqual(pointHits.map(el => el.getAttribute('data-point-slug')).sort(), ['m1', 'm2', 'm3']);

  // Initially 0 selected -> hint shown, no z-score table yet.
  const panel = container.findAll(el => el.classList.contains('plot-panel'))[0];
  assert(panel);
  assert.equal(panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component')).length, 0);

  // Click point 1 (m1) -> single-model z-score breakdown directly below figure.
  const hit1 = pointHits.find(el => el.getAttribute('data-point-slug') === 'm1');
  hit1.dispatch('click', {stopPropagation: () => {}});
  const rows1 = panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component'));
  assert.equal(rows1.length, 3);
  assert(panel.allText().includes('Antigravity CLI - Neon'));
  assert.equal(rows1[0].children[1].textContent, '1.138');
  assert.equal(rows1[2].children[1].textContent, '−0.500');

  // Click point 2 (m2) -> side-by-side comparison table directly below figure with full-precision Δz.
  const hit2 = pointHits.find(el => el.getAttribute('data-point-slug') === 'm2');
  hit2.dispatch('click', {stopPropagation: () => {}});
  const rows2 = panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component'));
  assert.equal(rows2.length, 3);
  assert.equal(rows2[0].children[1].textContent, '1.138');
  assert.equal(rows2[0].children[2].textContent, '1.404');
  // 1.138118894 - 1.403595288 = -0.265476394 -> −0.265 (full precision, not 1.138 - 1.404 = -0.266!)
  assert.equal(rows2[0].children[3].textContent, '−0.265');

  // Click point 3 (m3) -> keeps two most recently clicked: [m2, m3]!
  const hit3 = pointHits.find(el => el.getAttribute('data-point-slug') === 'm3');
  hit3.dispatch('click', {stopPropagation: () => {}});
  const txt3 = panel.allText();
  assert(txt3.includes('Codex - Terra'));
  assert(txt3.includes('Claude Code - Opus'));
  assert(!txt3.includes('Antigravity CLI - Neon'));

  // Swap button reverses [m2, m3] -> [m3, m2] and negates Δz.
  const preDelta = panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component'))[0].children[3].textContent;
  const swapBtn = panel.findAll(el => el.getAttribute('data-plot-action') === 'swap')[0];
  assert(swapBtn);
  swapBtn.dispatch('click', {});
  const postDelta = panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component'))[0].children[3].textContent;
  assert.notEqual(preDelta, postDelta);
  assert.equal(preDelta.slice(1), postDelta.slice(1));

  // Swapping columns must not change which candidate was picked last.
  handles[0].select('m1');
  assert.deepEqual(handles[0].getSelected(), ['m3', 'm1']);

  // Clear button resets selection.
  const clearBtn = panel.findAll(el => el.getAttribute('data-plot-action') === 'clear')[0];
  assert(clearBtn);
  clearBtn.dispatch('click', {});
  assert.equal(panel.findAll(el => el.tagName === 'tr' && el.getAttribute('data-component')).length, 0);
});

test('keyboard Enter/Space selects point and hostile model names never touch innerHTML', () => {
  const payload = samplePayload();
  payload.models[0].name = '</script><img src=x onerror=alert(1)>';
  const {doc, container} = makeDoc(JSON.stringify(payload));
  plot.mount(doc);
  const hit1 = container.findAll(el => el.getAttribute('data-point-slug') === 'm1')[0];
  let prevented = false;
  hit1.dispatch('keydown', {key: 'Enter', preventDefault: () => { prevented = true; }});
  assert.equal(prevented, true);
  const panel = container.findAll(el => el.classList.contains('plot-panel'))[0];
  assert(panel.allText().includes('</script><img src=x onerror=alert(1)>'));
});

test('malformed JSON leaves fallback image visible and interactive container hidden', () => {
  const {doc, container, fallbackImg} = makeDoc('not-valid-json');
  assert.equal(plot.mount(doc), null);
  assert.equal(container.hidden, true);
  assert.equal(fallbackImg.hidden, false);
});
