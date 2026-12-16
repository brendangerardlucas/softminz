'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const ui = require('./view_controls.js');

test('initial state defaults to separate Omniscience, Safety off, and SoftMinZ sort', () => {
  const state = ui.initial();
  assert.deepEqual(state, {mode: 'split', safety: 'off', sort: 'smz'});
  assert.equal(ui.viewId(state), 'view-split-off');
});

test('omniscience mode, safety mode, and sort compose independently across all 6 views', () => {
  let state = ui.initial();
  state = ui.update(state, 'mode', 'combined');
  assert.deepEqual(state, {mode: 'combined', safety: 'off', sort: 'smz'});
  assert.equal(ui.viewId(state), 'view-combined-off');

  state = ui.update(state, 'safety', 'pos');
  assert.deepEqual(state, {mode: 'combined', safety: 'pos', sort: 'smz'});
  assert.equal(ui.viewId(state), 'view-combined-pos');

  state = ui.update(state, 'sort', 'cost');
  assert.deepEqual(state, {mode: 'combined', safety: 'pos', sort: 'cost'});
  assert.equal(ui.viewId(state), 'view-combined-pos');

  state = ui.update(state, 'safety', 'neg');
  assert.deepEqual(state, {mode: 'combined', safety: 'neg', sort: 'cost'});
  assert.equal(ui.viewId(state), 'view-combined-neg');

  state = ui.update(state, 'mode', 'split');
  assert.deepEqual(state, {mode: 'split', safety: 'neg', sort: 'cost'});
  assert.equal(ui.viewId(state), 'view-split-neg');

  state = ui.update(state, 'safety', 'off');
  assert.deepEqual(state, {mode: 'split', safety: 'off', sort: 'cost'});
  assert.equal(ui.viewId(state), 'view-split-off');
});

test('removed benchmark-set key and invalid values are rejected', () => {
  const state = ui.initial();
  assert.throws(() => ui.update(state, 'set', 'sci'), TypeError);
  assert.throws(() => ui.update(state, 'safety', 'invalid'), TypeError);
  assert.throws(() => ui.update(state, 'mode', 'all'), TypeError);
  assert.throws(() => ui.update(state, 'sort', 'rank'), TypeError);
});

test('mount wires all 6 views, unhides controls, and preserves sort across toggles', () => {
  class El {
    constructor(attrs = {}) {
      this.attrs = attrs;
      this.dataset = {};
      this.style = {};
      this.hidden = false;
      this.textContent = '';
      this.classes = new Set();
      this.events = {};
      this.classList = {
        toggle: (name, on) => { if (on) this.classes.add(name); else this.classes.delete(name); },
        contains: name => this.classes.has(name),
      };
    }
    getAttribute(k) { return this.attrs[k] ?? null; }
    setAttribute(k, v) { this.attrs[k] = String(v); }
    addEventListener(k, fn) { this.events[k] = fn; }
  }

  const keys = ['split-off', 'combined-off', 'split-pos', 'combined-pos', 'split-neg', 'combined-neg'];
  const byId = {};
  const links = [];
  const makeLink = (dataset, href = '#') => {
    const el = new El({href});
    Object.assign(el.dataset, dataset);
    links.push(el);
    return el;
  };
  const modeSplit = makeLink({mode: 'split'});
  const modeCombined = makeLink({mode: 'combined'});
  const safetyOff = makeLink({safety: 'off'});
  const safetyPos = makeLink({safety: 'pos'});
  const safetyNeg = makeLink({safety: 'neg'});
  const sortCost = makeLink({sort: 'cost'}, '#rank-cost-anchor');
  const sortSmz = makeLink({sort: 'smz'}, '#rank-smz-anchor');

  byId['mode-controls'] = new El(); byId['mode-controls'].hidden = true;
  byId['safety-controls'] = new El(); byId['safety-controls'].hidden = true;
  byId['ranknote'] = new El();
  byId['ranknote-cost'] = new El();
  for (const key of keys) {
    byId['view-' + key] = new El();
    byId[key + '-smz-table'] = new El();
    byId[key + '-cost-table'] = new El();
  }
  byId['ranking'] = {querySelectorAll: sel => sel === 'a' ? links : []};
  const doc = {getElementById: id => byId[id] || null};

  ui.mount(doc);
  assert.equal(byId['mode-controls'].hidden, false);
  assert.equal(byId['safety-controls'].hidden, false);
  assert.equal(byId['view-split-off'].style.display, 'block');
  assert.equal(byId['view-split-neg'].style.display, 'none');
  assert.equal(byId['split-off-smz-table'].style.display, 'block');
  assert.equal(byId['split-off-cost-table'].style.display, 'none');

  let prevented = false;
  sortCost.events.click({preventDefault: () => { prevented = true; }});
  assert.equal(prevented, true);
  assert.equal(byId['split-off-cost-table'].style.display, 'block');

  safetyNeg.events.click({preventDefault: () => {}});
  assert.equal(byId['view-split-neg'].style.display, 'block');
  assert.equal(byId['view-split-off'].style.display, 'none');
  assert.equal(byId['split-neg-cost-table'].style.display, 'block');
  assert.equal(byId['split-neg-smz-table'].style.display, 'none');

  modeCombined.events.click({preventDefault: () => {}});
  assert.equal(byId['view-combined-neg'].style.display, 'block');
  assert.equal(byId['combined-neg-cost-table'].style.display, 'block');
  assert.equal(modeCombined.attrs['aria-pressed'], 'true');
  assert.equal(safetyNeg.attrs['aria-pressed'], 'true');
  assert.equal(sortCost.attrs['aria-pressed'], 'true');
  assert.equal(sortSmz.attrs['aria-pressed'], 'false');
});
