/* Orthogonal in-page state: no control changes the URL hash. */
(function () {
  'use strict';
  const MODES = ['split', 'combined'];
  const SAFETIES = ['off', 'pos', 'neg'];
  const SORTS = ['smz', 'cost'];
  const VIEW_KEYS = [];
  MODES.forEach(m => SAFETIES.forEach(s => VIEW_KEYS.push(m + '-' + s)));

  function initial() { return {mode: 'split', safety: 'off', sort: 'smz'}; }
  function update(state, key, value) {
    const valid = {mode: MODES, safety: SAFETIES, sort: SORTS};
    if (!valid[key] || !valid[key].includes(value)) throw new TypeError('Invalid view state');
    return Object.assign({}, state, {[key]: value});
  }
  function viewId(state) { return 'view-' + state.mode + '-' + state.safety; }

  function mount(doc) {
    const ranking = doc.getElementById('ranking');
    if (!ranking || !VIEW_KEYS.every(k => doc.getElementById('view-' + k))) return;
    let state = initial();
    const byId = id => doc.getElementById(id);
    const links = Array.from(ranking.querySelectorAll('a'));
    const anchors = {'#rank-smz-anchor': ['sort', 'smz'], '#rank-cost-anchor': ['sort', 'cost']};
    function changeFor(link) {
      if (link.dataset && link.dataset.mode) return ['mode', link.dataset.mode];
      if (link.dataset && link.dataset.safety) return ['safety', link.dataset.safety];
      if (link.dataset && link.dataset.sort) return ['sort', link.dataset.sort];
      return anchors[link.getAttribute('href')];
    }
    function render() {
      VIEW_KEYS.forEach(key => {
        const active = ('view-' + key) === viewId(state);
        byId('view-' + key).style.display = active ? 'block' : 'none';
        SORTS.forEach(sort => {
          const tbl = byId(key + '-' + sort + '-table');
          if (tbl) tbl.style.display = state.sort === sort ? 'block' : 'none';
        });
      });
      links.forEach(link => {
        const change = changeFor(link); if (!change) return;
        const active = state[change[0]] === change[1];
        link.classList.toggle('on', active);
        link.setAttribute('aria-pressed', String(active));
        link.style.background = active ? 'var(--accent)' : '#fff';
        link.style.color = active ? '#fff' : 'var(--ink)';
        link.style.fontWeight = active ? '600' : '500';
      });
      const nSmz = byId('ranknote'), nCost = byId('ranknote-cost');
      if (nSmz) nSmz.style.display = state.sort === 'smz' ? 'inline' : 'none';
      if (nCost) nCost.style.display = state.sort === 'cost' ? 'inline' : 'none';
    }
    links.forEach(link => {
      const change = changeFor(link);
      if (change) link.addEventListener('click', event => {
        event.preventDefault(); state = update(state, change[0], change[1]); render();
      });
    });
    const modeCtl = byId('mode-controls'); if (modeCtl) modeCtl.hidden = false;
    const safetyCtl = byId('safety-controls'); if (safetyCtl) safetyCtl.hidden = false;
    render();
  }
  if (typeof module !== 'undefined' && module.exports) module.exports = {initial, update, viewId, mount};
  if (typeof document !== 'undefined') mount(document);
}());
