/* Embedded by public_watch.py. No dependencies or network requests. */
(function () {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var MARKERS = ['o', 's', 'D', '^', 'v', 'P', 'X', '*', 'h', '<', '>', 'p'];

  function formatZ(value) {
    return (Math.abs(value) < 0.0005 ? 0 : value).toFixed(3).replace('-', '−');
  }

  function formatDelta(value) {
    return (value >= 0.0005 ? '+' : '') + formatZ(value);
  }

  function formatSigned2(value) {
    var v = Math.abs(value) < 0.005 ? 0 : value;
    return (v > 0 ? '+' : '') + v.toFixed(2).replace('-', '−');
  }

  function formatScore(value) {
    return (Math.abs(value) < 0.005 ? 0 : value).toFixed(2).replace('-', '−');
  }

  function deltaClass(value) {
    return Math.abs(value) < 0.0005 ? 'h2h-tie' : value > 0 ? 'h2h-positive' : 'h2h-negative';
  }

  function formatCost(value) {
    return value === null || !Number.isFinite(value) ? '—' : '$' + value.toFixed(4);
  }

  function formatCostShort(value) {
    return value === null || !Number.isFinite(value) ? '—' : '$' + value.toFixed(3);
  }

  function formatTickX(value) {
    if (value >= 1) return '$' + Number(value.toPrecision(6));
    return '$' + value.toFixed(3).replace(/0+$/, '').replace(/\.$/, '');
  }

  function formatTickY(value, decimals) {
    var v = Math.abs(value) < 1e-9 ? 0 : value;
    return v.toFixed(decimals).replace('-', '−');
  }

  function nextSelection(selected, slug) {
    var list = Array.isArray(selected) ? selected.slice() : [];
    var idx = list.indexOf(slug);
    if (idx !== -1) {
      list.splice(idx, 1);
      return list;
    }
    list.push(slug);
    return list.slice(-2);
  }

  // Anton Mikhailov's Turbo colormap polynomial approximation (matches matplotlib turbo).
  function turboColor(t) {
    var x = Math.max(0, Math.min(1, t));
    var r = 0.13572138 + x * (4.61539260 + x * (-42.66032258 + x * (132.13108234 + x * (-152.94239396 + x * 59.28637943))));
    var g = 0.09140261 + x * (2.19418839 + x * (4.84296658 + x * (-14.18503333 + x * (4.27729857 + x * 2.82956604))));
    var b = 0.10667330 + x * (12.64194608 + x * (-60.58204836 + x * (110.36276771 + x * (-89.90310912 + x * 27.34824973))));
    function ch(v) { return Math.round(Math.max(0, Math.min(1, v)) * 255); }
    return 'rgb(' + ch(r) + ',' + ch(g) + ',' + ch(b) + ')';
  }

  function svgEl(doc, tag, attrs) {
    var node = doc.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) { node.setAttribute(k, String(attrs[k])); });
    }
    return node;
  }

  function htmlEl(doc, tag, className, text) {
    var node = doc.createElement(tag);
    if (className) node.classList.add.apply(node.classList, className.split(' '));
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function polyPoints(pairs) {
    return pairs.map(function (p) { return p[0].toFixed(2) + ',' + p[1].toFixed(2); }).join(' ');
  }

  function starPath(rOuter, rInner) {
    var pts = [];
    for (var i = 0; i < 10; i++) {
      var r = i % 2 === 0 ? rOuter : rInner;
      var a = -Math.PI / 2 + i * Math.PI / 5;
      pts.push([r * Math.cos(a), r * Math.sin(a)]);
    }
    return polyPoints(pts);
  }

  function regularPoly(sides, r, rot) {
    var pts = [];
    for (var i = 0; i < sides; i++) {
      var a = rot + i * (2 * Math.PI / sides);
      pts.push([r * Math.cos(a), r * Math.sin(a)]);
    }
    return polyPoints(pts);
  }

  function makeMarker(doc, shape, r, fill, stroke, strokeWidth) {
    var attrs = {fill: fill, stroke: stroke || '#ffffff', 'stroke-width': strokeWidth == null ? 1.15 : strokeWidth, 'stroke-linejoin': 'round'};
    if (shape === 'o') {
      return svgEl(doc, 'circle', Object.assign({cx: 0, cy: 0, r: r}, attrs));
    }
    if (shape === 's') {
      var s = r * 1.72;
      return svgEl(doc, 'rect', Object.assign({x: (-s / 2).toFixed(2), y: (-s / 2).toFixed(2), width: s.toFixed(2), height: s.toFixed(2), rx: 0.8}, attrs));
    }
    if (shape === 'D') {
      var d = r * 1.24;
      return svgEl(doc, 'polygon', Object.assign({points: polyPoints([[0, -d], [d, 0], [0, d], [-d, 0]])}, attrs));
    }
    if (shape === '^') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(3, r * 1.28, -Math.PI / 2)}, attrs));
    }
    if (shape === 'v') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(3, r * 1.28, Math.PI / 2)}, attrs));
    }
    if (shape === '<') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(3, r * 1.28, Math.PI)}, attrs));
    }
    if (shape === '>') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(3, r * 1.28, 0)}, attrs));
    }
    if (shape === 'h') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(6, r * 1.15, -Math.PI / 2)}, attrs));
    }
    if (shape === 'p') {
      return svgEl(doc, 'polygon', Object.assign({points: regularPoly(5, r * 1.2, -Math.PI / 2)}, attrs));
    }
    if (shape === '*') {
      return svgEl(doc, 'polygon', Object.assign({points: starPath(r * 1.48, r * 0.62)}, attrs));
    }
    if (shape === 'P') {
      var a = r * 1.12, b = r * 0.42;
      var pts = [[-b, -a], [b, -a], [b, -b], [a, -b], [a, b], [b, b], [b, a], [-b, a], [-b, b], [-a, b], [-a, -b], [-b, -b]];
      return svgEl(doc, 'polygon', Object.assign({points: polyPoints(pts)}, attrs));
    }
    if (shape === 'X') {
      var u = r * 0.96, v = r * 0.44;
      var xpts = [
        [0, -v], [u - v, -u], [u, -(u - v)], [v, 0], [u, u - v], [u - v, u],
        [0, v], [-(u - v), u], [-u, u - v], [-v, 0], [-u, -(u - v)], [-(u - v), -u]
      ];
      return svgEl(doc, 'polygon', Object.assign({points: polyPoints(xpts)}, attrs));
    }
    return svgEl(doc, 'circle', Object.assign({cx: 0, cy: 0, r: r}, attrs));
  }

  function computeFrontier(plotted) {
    var hasFlag = plotted.some(function (m) { return typeof m.frontier === 'boolean'; });
    if (hasFlag) {
      return plotted.filter(function (m) { return m.frontier; }).sort(function (a, b) {
        return a.cost_task - b.cost_task || b.softminz - a.softminz || a.name.localeCompare(b.name);
      });
    }
    var sorted = plotted.slice().sort(function (a, b) { return a.cost_task - b.cost_task; });
    var front = [];
    var best = -Infinity;
    sorted.forEach(function (m) {
      if (m.softminz > best) {
        front.push(m);
        best = m.softminz;
      }
    });
    return front;
  }

  function logTicks(xLo, xHi) {
    var eMin = Math.floor(xLo);
    var eMax = Math.ceil(xHi);
    var major = [];
    var minor = [];
    for (var e = eMin; e <= eMax; e++) {
      var base = Math.pow(10, e);
      if (e >= xLo - 1e-9 && e <= xHi + 1e-9) major.push(base);
      for (var k = 2; k <= 9; k++) {
        var val = k * base;
        var lv = Math.log10(val);
        if (lv >= xLo && lv <= xHi) minor.push(val);
      }
    }
    if (major.length < 3) {
      var extra = [];
      for (var e2 = eMin; e2 <= eMax; e2++) {
        var b2 = Math.pow(10, e2);
        [1, 2, 5].forEach(function (mult) {
          var v = mult * b2;
          var lv = Math.log10(v);
          if (lv >= xLo && lv <= xHi) extra.push(v);
        });
      }
      if (extra.length >= major.length) major = extra;
    }
    return {major: major, minor: minor};
  }

  function linearTicks(yLo, yHi) {
    var span = yHi - yLo;
    var steps = [0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 5.0];
    var step = steps[steps.length - 1];
    for (var i = 0; i < steps.length; i++) {
      if (span / steps[i] <= 8) {
        step = steps[i];
        break;
      }
    }
    var start = Math.ceil(yLo / step - 1e-9) * step;
    var ticks = [];
    for (var v = start; v <= yHi + 1e-9; v += step) {
      ticks.push(Math.round(v * 1e6) / 1e6);
    }
    var decimals = step <= 0.25 ? 2 : 1;
    return {ticks: ticks, decimals: decimals};
  }

  function findFallbackImg(container) {
    var parent = container.parentElement;
    if (!parent || !parent.children) return null;
    var kids = parent.children;
    for (var i = 0; i < kids.length; i++) {
      var el = kids[i];
      if (el && el.tagName && String(el.tagName).toLowerCase() === 'img') {
        var hasPlot = (el.classList && el.classList.contains('plot')) ||
          String(el.className || '').split(/\s+/).indexOf('plot') !== -1;
        if (hasPlot) return el;
      }
    }
    return null;
  }

  function validatePayload(data) {
    if (!data || !Array.isArray(data.components) || !data.components.length) return false;
    var compsOk = data.components.every(function (c) {
      return c && typeof c.key === 'string' && typeof c.label === 'string';
    });
    if (!compsOk || !Array.isArray(data.models) || !data.models.length) return false;
    var seen = new Set();
    return data.models.every(function (m) {
      if (!m || typeof m.slug !== 'string' || !m.slug || seen.has(m.slug) || typeof m.name !== 'string') {
        return false;
      }
      seen.add(m.slug);
      return Array.isArray(m.z) && m.z.length === data.components.length && m.z.every(Number.isFinite) &&
        Number.isFinite(m.mean_z) && Number.isFinite(m.worst_z) && Number.isFinite(m.softminz) &&
        (m.cost_task === null || Number.isFinite(m.cost_task));
    });
  }

  function mountPlot(doc, container) {
    var prefix = container.getAttribute('data-plot');
    if (!prefix) return null;
    var source = doc.getElementById(prefix + '-data');
    if (!source) return null;
    var data;
    try { data = JSON.parse(source.textContent); } catch (_) { return null; }
    if (!validatePayload(data)) return null;

    var plotted = data.models.filter(function (m) {
      return m.cost_task !== null && Number.isFinite(m.cost_task) && m.cost_task > 0;
    });
    if (!plotted.length) return null;

    var bySlug = new Map();
    data.models.forEach(function (m, idx) {
      bySlug.set(m.slug, Object.assign({rank: typeof m.rank === 'number' ? m.rank : idx + 1}, m));
    });

    var front = computeFrontier(plotted);
    var frontMeta = new Map();
    front.forEach(function (m, i) {
      var t = front.length > 1 ? 0.06 + 0.88 * i / (front.length - 1) : 0.15;
      frontMeta.set(m.slug, {
        index: i + 1,
        shape: MARKERS[i % MARKERS.length],
        color: turboColor(t),
      });
    });

    // Plot coordinate system
    var W = 680, H = 430;
    var pad = {l: 68, r: 22, t: 18, b: 52};
    var pw = W - pad.l - pad.r;
    var ph = H - pad.t - pad.b;

    var logXs = plotted.map(function (m) { return Math.log10(m.cost_task); });
    var ys = plotted.map(function (m) { return m.softminz; });
    var logMin = Math.min.apply(null, logXs);
    var logMax = Math.max.apply(null, logXs);
    if (logMax - logMin < 1e-9) { logMin -= 0.5; logMax += 0.5; }
    var xPad = (logMax - logMin) * 0.055;
    var xLo = logMin - xPad, xHi = logMax + xPad;

    var yMin = Math.min.apply(null, ys);
    var yMax = Math.max.apply(null, ys);
    if (yMax - yMin < 1e-9) { yMin -= 0.5; yMax += 0.5; }
    var yPad = (yMax - yMin) * 0.075;
    var yLo = yMin - yPad, yHi = yMax + yPad;

    function sx(cost) { return pad.l + ((Math.log10(cost) - xLo) / (xHi - xLo)) * pw; }
    function sy(smz) { return pad.t + ((yHi - smz) / (yHi - yLo)) * ph; }

    var coords = new Map();
    plotted.forEach(function (m) {
      coords.set(m.slug, {x: sx(m.cost_task), y: sy(m.softminz)});
    });

    // Build DOM skeleton
    var titleText = container.getAttribute('data-title') || 'SoftMinZ vs AA Coding Agent cost per task';
    var titleEl = htmlEl(doc, 'div', 'plot-title', titleText);
    var stage = htmlEl(doc, 'div', 'plot-stage');
    var svgWrap = htmlEl(doc, 'div', 'plot-svg-wrap');
    var svg = svgEl(doc, 'svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'plot-svg',
      role: 'group',
      'aria-label': titleText + '. Interactive scatter plot; select points to inspect or compare.',
    });

    // Background frame
    svg.append(svgEl(doc, 'rect', {
      x: pad.l, y: pad.t, width: pw, height: ph,
      fill: '#ffffff', stroke: '#cbd5df', 'stroke-width': 1,
    }));

    // Gridlines and ticks
    var xTickInfo = logTicks(xLo, xHi);
    var yTickInfo = linearTicks(yLo, yHi);
    var gridLayer = svgEl(doc, 'g', {class: 'plot-grid'});
    xTickInfo.minor.forEach(function (val) {
      var x = sx(val);
      gridLayer.append(svgEl(doc, 'line', {x1: x.toFixed(2), y1: pad.t + ph, x2: x.toFixed(2), y2: pad.t + ph + 3.5, stroke: '#9aa8b6', 'stroke-width': 0.9}));
    });
    xTickInfo.major.forEach(function (val) {
      var x = sx(val);
      gridLayer.append(svgEl(doc, 'line', {x1: x.toFixed(2), y1: pad.t, x2: x.toFixed(2), y2: pad.t + ph, stroke: '#e6ecf2', 'stroke-width': 1}));
      gridLayer.append(svgEl(doc, 'line', {x1: x.toFixed(2), y1: pad.t + ph, x2: x.toFixed(2), y2: pad.t + ph + 5.5, stroke: '#5c6b7a', 'stroke-width': 1}));
      var lbl = svgEl(doc, 'text', {x: x.toFixed(2), y: (pad.t + ph + 19).toFixed(2), 'text-anchor': 'middle', class: 'plot-tick'});
      lbl.textContent = formatTickX(val);
      gridLayer.append(lbl);
    });
    yTickInfo.ticks.forEach(function (val) {
      var y = sy(val);
      gridLayer.append(svgEl(doc, 'line', {x1: pad.l, y1: y.toFixed(2), x2: pad.l + pw, y2: y.toFixed(2), stroke: '#e6ecf2', 'stroke-width': 1}));
      gridLayer.append(svgEl(doc, 'line', {x1: pad.l - 5.5, y1: y.toFixed(2), x2: pad.l, y2: y.toFixed(2), stroke: '#5c6b7a', 'stroke-width': 1}));
      var lbl = svgEl(doc, 'text', {x: (pad.l - 9).toFixed(2), y: (y + 4).toFixed(2), 'text-anchor': 'end', class: 'plot-tick'});
      lbl.textContent = formatTickY(val, yTickInfo.decimals);
      gridLayer.append(lbl);
    });

    // Axis labels
    var xAxisLbl = svgEl(doc, 'text', {x: (pad.l + pw / 2).toFixed(2), y: (H - 10).toFixed(2), 'text-anchor': 'middle', class: 'plot-axis-label'});
    xAxisLbl.textContent = 'AA Coding Agent cost per task (USD, log scale)';
    gridLayer.append(xAxisLbl);
    var yAxisLbl = svgEl(doc, 'text', {
      x: 18, y: (pad.t + ph / 2).toFixed(2),
      transform: 'rotate(-90 18 ' + (pad.t + ph / 2).toFixed(2) + ')',
      'text-anchor': 'middle', class: 'plot-axis-label',
    });
    yAxisLbl.textContent = 'SoftMinZ (soft-min of cohort z-scores)';
    gridLayer.append(yAxisLbl);
    svg.append(gridLayer);

    // Pareto frontier dashed polyline
    if (front.length > 1) {
      var polyStr = front.map(function (m) {
        var pt = coords.get(m.slug);
        return pt.x.toFixed(2) + ',' + pt.y.toFixed(2);
      }).join(' ');
      svg.append(svgEl(doc, 'polyline', {
        points: polyStr, fill: 'none', stroke: '#7a8894',
        'stroke-width': 1.5, 'stroke-dasharray': '5,3.5', opacity: 0.9,
      }));
    }

    // Points layer (non-frontier first, frontier on top)
    var pointsLayer = svgEl(doc, 'g', {class: 'plot-points'});
    var selectLayer = svgEl(doc, 'g', {class: 'plot-selection-layer'});
    var tooltip = htmlEl(doc, 'div', 'plot-tooltip');
    tooltip.hidden = true;
    tooltip.setAttribute('role', 'tooltip');

    var selected = [], pickOrder = [];
    var pointGroups = new Map();
    var legendButtons = new Map();

    function showTooltip(slug) {
      var m = bySlug.get(slug);
      var pt = coords.get(slug);
      if (!m || !pt) return;
      var slotIdx = selected.indexOf(slug);
      var tipTitle = htmlEl(doc, 'div', 'plot-tip-name', m.name);
      var meta = 'SoftMinZ ' + formatScore(m.softminz) + ' · ' + formatCostShort(m.cost_task) + '/task · #' + m.rank;
      if (frontMeta.has(slug)) meta += ' · Pareto';
      var tipMeta = htmlEl(doc, 'div', 'plot-tip-meta', meta);
      var hintText = slotIdx !== -1 ? 'Selected as ' + (slotIdx === 0 ? 'A' : 'B') + ' — click to deselect' :
        selected.length === 0 ? 'Click to inspect z-scores' :
        selected.length === 1 ? 'Click to compare with A' : 'Click to compare with ' + (selected[1] === pickOrder[1] ? 'B' : 'A');
      var tipHint = htmlEl(doc, 'div', 'plot-tip-hint', hintText);
      tooltip.replaceChildren(tipTitle, tipMeta, tipHint);
      tooltip.hidden = false;
      var xPct = (pt.x / W) * 100;
      var yPct = (pt.y / H) * 100;
      tooltip.style.left = xPct > 50 ? 'calc(' + xPct + '% - 254px)' : (xPct + 2.5) + '%';
      tooltip.style.top = Math.max(4, Math.min(76, yPct + (yPct < 24 ? 5 : -18))) + '%';
    }

    function hideTooltip() {
      tooltip.hidden = true;
    }

    function renderSelectionOverlay() {
      var nodes = [];
      selected.forEach(function (slug, idx) {
        var pt = coords.get(slug);
        if (!pt) return;
        var slot = idx === 0 ? 'A' : 'B';
        var color = idx === 0 ? '#0f2a43' : '#b45309';
        var g = svgEl(doc, 'g', {class: 'plot-sel-marker', 'pointer-events': 'none'});
        g.append(svgEl(doc, 'circle', {
          cx: pt.x.toFixed(2), cy: pt.y.toFixed(2), r: 10.5,
          fill: 'none', stroke: '#ffffff', 'stroke-width': 4,
        }));
        g.append(svgEl(doc, 'circle', {
          cx: pt.x.toFixed(2), cy: pt.y.toFixed(2), r: 10.5,
          fill: 'none', stroke: color, 'stroke-width': 2.4,
        }));
        var dx = pt.x > W - 55 ? -22 : 12;
        var dy = pt.y < pad.t + 28 ? 14 : -22;
        var bx = pt.x + dx;
        var by = pt.y + dy;
        g.append(svgEl(doc, 'rect', {
          x: bx.toFixed(2), y: by.toFixed(2), width: 17, height: 17, rx: 4,
          fill: color, stroke: '#ffffff', 'stroke-width': 1.2,
        }));
        var lbl = svgEl(doc, 'text', {
          x: (bx + 8.5).toFixed(2), y: (by + 12.5).toFixed(2),
          'text-anchor': 'middle', fill: '#ffffff', class: 'plot-sel-tag',
        });
        lbl.textContent = slot;
        g.append(lbl);
        nodes.push(g);
      });
      selectLayer.replaceChildren.apply(selectLayer, nodes);

      pointGroups.forEach(function (g, slug) {
        var idx = selected.indexOf(slug);
        g.setAttribute('aria-pressed', String(idx !== -1));
        g.classList.toggle('is-selected', idx !== -1);
      });
      legendButtons.forEach(function (entry, slug) {
        var idx = selected.indexOf(slug);
        entry.btn.setAttribute('aria-pressed', String(idx !== -1));
        entry.btn.classList.toggle('is-selected-a', idx === 0);
        entry.btn.classList.toggle('is-selected-b', idx === 1);
        entry.tag.textContent = idx === 0 ? 'A' : idx === 1 ? 'B' : '';
        entry.tag.hidden = idx === -1;
      });
    }

    var panel = htmlEl(doc, 'div', 'plot-panel');
    var panelHead = htmlEl(doc, 'div', 'plot-panel-head');
    var panelTitle = htmlEl(doc, 'div', 'plot-panel-title');
    var panelActions = htmlEl(doc, 'div', 'plot-panel-actions');
    var panelBody = htmlEl(doc, 'div', 'plot-panel-body');
    panelBody.setAttribute('aria-live', 'polite');

    var rankedPlotted = plotted.map(function (m) {
      return bySlug.get(m.slug);
    }).sort(function (a, b) {
      return a.rank - b.rank || a.name.localeCompare(b.name);
    });

    var picker = htmlEl(doc, 'div', 'plot-picker');
    var pickerField = htmlEl(doc, 'div', 'plot-picker-field');
    var pickerListId = prefix + '-picker-list';
    var pickerInput = htmlEl(doc, 'input', 'plot-picker-input');
    pickerInput.type = 'text';
    pickerInput.value = '';
    pickerInput.setAttribute('data-plot-picker-input', '');
    pickerInput.setAttribute('role', 'combobox');
    pickerInput.setAttribute('aria-autocomplete', 'list');
    pickerInput.setAttribute('aria-expanded', 'false');
    pickerInput.setAttribute('aria-controls', pickerListId);
    pickerInput.setAttribute('aria-label', 'Search and select a plotted candidate');
    pickerInput.setAttribute('autocomplete', 'off');
    pickerInput.setAttribute('placeholder', 'Find point\u2026');
    var pickerToggle = htmlEl(doc, 'button', 'plot-picker-toggle', '\u25be');
    pickerToggle.setAttribute('type', 'button');
    pickerToggle.setAttribute('data-plot-picker-toggle', '');
    pickerToggle.setAttribute('aria-label', 'Toggle candidate dropdown');
    pickerToggle.setAttribute('aria-expanded', 'false');
    pickerField.append(pickerInput, pickerToggle);

    var pickerMenu = htmlEl(doc, 'div', 'plot-picker-menu');
    pickerMenu.id = pickerListId;
    pickerMenu.hidden = true;
    pickerMenu.setAttribute('data-plot-picker-list', '');
    pickerMenu.setAttribute('role', 'listbox');
    pickerMenu.setAttribute('aria-label', 'Plotted candidates');
    picker.append(pickerField, pickerMenu);

    var pickerOpen = false;
    var pickerMatches = [];
    var pickerActive = -1;

    function filterCandidates(query) {
      var q = String(query || '').trim().toLowerCase();
      if (!q) return rankedPlotted.slice();
      var tokens = q.split(/\s+/);
      return rankedPlotted.filter(function (m) {
        var hay = (m.name + ' ' + m.slug + ' #' + m.rank).toLowerCase();
        return tokens.every(function (tok) { return hay.indexOf(tok) !== -1; });
      });
    }

    function updatePickerActive() {
      var kids = pickerMenu.children || [];
      var activeId = '';
      for (var i = 0; i < kids.length; i++) {
        var isAct = i === pickerActive && kids[i].getAttribute && kids[i].getAttribute('data-picker-slug') !== null;
        if (kids[i].classList) kids[i].classList.toggle('is-active', isAct);
        if (isAct && kids[i].id) activeId = kids[i].id;
      }
      if (activeId) pickerInput.setAttribute('aria-activedescendant', activeId);
      else pickerInput.removeAttribute('aria-activedescendant');
    }

    function renderPickerList() {
      pickerMatches = filterCandidates(pickerInput.value);
      if (pickerActive >= pickerMatches.length) pickerActive = pickerMatches.length - 1;
      if (!pickerMatches.length) {
        var empty = htmlEl(doc, 'div', 'plot-picker-empty', 'No matching plotted points');
        empty.setAttribute('role', 'option');
        empty.setAttribute('aria-disabled', 'true');
        pickerMenu.replaceChildren(empty);
        pickerActive = -1;
        updatePickerActive();
        return;
      }
      var opts = pickerMatches.map(function (m, i) {
        var idx = selected.indexOf(m.slug);
        var btn = htmlEl(doc, 'button', 'plot-picker-opt' +
          (idx === 0 ? ' is-selected-a' : idx === 1 ? ' is-selected-b' : ''));
        btn.id = pickerListId + '-opt-' + i;
        btn.setAttribute('type', 'button');
        btn.setAttribute('role', 'option');
        btn.setAttribute('data-picker-slug', m.slug);
        btn.setAttribute('aria-selected', String(idx !== -1));
        var nameSpan = htmlEl(doc, 'span', 'plot-picker-name', '#' + m.rank + ' ' + m.name);
        var metaSpan = htmlEl(doc, 'span', 'plot-picker-meta',
          formatScore(m.softminz) + ' \u00b7 ' + formatCostShort(m.cost_task));
        btn.append(nameSpan, metaSpan);
        if (idx !== -1) {
          btn.append(htmlEl(doc, 'span', 'plot-badge plot-badge-' + (idx === 0 ? 'a' : 'b') + ' plot-picker-badge',
            idx === 0 ? 'A' : 'B'));
        }
        btn.addEventListener('click', function (ev) {
          if (ev && ev.stopPropagation) ev.stopPropagation();
          selectSlug(m.slug);
          pickerInput.value = '';
          closePicker();
          hideTooltip();
        });
        btn.addEventListener('pointerenter', function () { showTooltip(m.slug); });
        btn.addEventListener('pointerleave', hideTooltip);
        return btn;
      });
      pickerMenu.replaceChildren.apply(pickerMenu, opts);
      updatePickerActive();
    }

    function openPicker() {
      pickerOpen = true;
      pickerMenu.hidden = false;
      pickerInput.setAttribute('aria-expanded', 'true');
      pickerToggle.setAttribute('aria-expanded', 'true');
      renderPickerList();
    }

    function closePicker() {
      pickerOpen = false;
      pickerActive = -1;
      pickerMenu.hidden = true;
      pickerInput.setAttribute('aria-expanded', 'false');
      pickerToggle.setAttribute('aria-expanded', 'false');
      pickerInput.removeAttribute('aria-activedescendant');
    }

    pickerInput.addEventListener('focus', function () {
      if (!pickerOpen) openPicker();
    });
    pickerInput.addEventListener('click', function (ev) {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      if (!pickerOpen) openPicker();
    });
    pickerInput.addEventListener('input', function () {
      pickerActive = -1;
      if (!pickerOpen) openPicker();
      else renderPickerList();
    });
    pickerInput.addEventListener('keydown', function (ev) {
      var key = ev && ev.key;
      if (key === 'Escape') {
        if (pickerOpen) {
          if (ev.preventDefault) ev.preventDefault();
          closePicker();
          hideTooltip();
        }
        return;
      }
      if (key === 'ArrowDown' || key === 'ArrowUp') {
        if (ev.preventDefault) ev.preventDefault();
        if (!pickerOpen) openPicker();
        if (!pickerMatches.length) return;
        pickerActive = key === 'ArrowDown'
          ? (pickerActive + 1) % pickerMatches.length
          : (pickerActive <= 0 ? pickerMatches.length - 1 : pickerActive - 1);
        updatePickerActive();
        var activeEl = pickerMenu.children[pickerActive];
        if (activeEl && activeEl.scrollIntoView) activeEl.scrollIntoView({block: 'nearest'});
        showTooltip(pickerMatches[pickerActive].slug);
        return;
      }
      if (key === 'Enter') {
        if (!pickerOpen && !String(pickerInput.value || '').trim()) return;
        if (ev.preventDefault) ev.preventDefault();
        if (!pickerOpen) renderPickerList();
        if (!pickerMatches.length) return;
        var chosen = pickerMatches[pickerActive >= 0 ? pickerActive : 0];
        selectSlug(chosen.slug);
        pickerInput.value = '';
        closePicker();
        hideTooltip();
      }
    });
    pickerToggle.addEventListener('click', function (ev) {
      if (ev && ev.stopPropagation) ev.stopPropagation();
      if (pickerOpen) {
        closePicker();
        hideTooltip();
      } else {
        openPicker();
        if (pickerInput.focus) pickerInput.focus();
      }
    });
    if (doc.addEventListener) {
      doc.addEventListener('click', function (ev) {
        if (!pickerOpen || !ev || !ev.target) return;
        if (picker.contains && !picker.contains(ev.target)) {
          closePicker();
          hideTooltip();
        }
      });
    }

    var swapBtn = makeActionBtn('Swap A / B', 'swap', swapSelection);
    var clearBtn = makeActionBtn('Clear', 'clear', clearSelection);
    panelActions.append(picker, swapBtn, clearBtn);
    panelHead.append(panelTitle, panelActions);
    panel.append(panelHead, panelBody);

    function metricPill(label, value) {
      var box = htmlEl(doc, 'div', 'plot-metric');
      box.append(htmlEl(doc, 'span', 'plot-metric-label', label), htmlEl(doc, 'strong', 'plot-metric-val', value));
      return box;
    }

    function makeSlotPill(letter, model) {
      var wrap = htmlEl(doc, 'span', 'plot-chosen');
      wrap.append(htmlEl(doc, 'span', 'plot-badge plot-badge-' + letter.toLowerCase(), letter));
      wrap.append(htmlEl(doc, 'span', 'plot-chosen-name', model.name));
      wrap.append(htmlEl(doc, 'span', 'plot-chosen-rank', '#' + model.rank + '/' + data.cohort_size));
      if (frontMeta.has(model.slug)) {
        wrap.append(htmlEl(doc, 'span', 'plot-frontier-pill', 'Pareto'));
      }
      return wrap;
    }

    function makeActionBtn(label, action, onClick) {
      var btn = htmlEl(doc, 'button', 'plot-btn', label);
      btn.setAttribute('type', 'button');
      btn.setAttribute('data-plot-action', action);
      btn.addEventListener('click', onClick);
      return btn;
    }

    function renderPanel() {
      swapBtn.hidden = selected.length !== 2;
      clearBtn.hidden = selected.length === 0;
      if (pickerOpen) renderPickerList();

      if (!selected.length) {
        panelTitle.className = 'plot-panel-title';
        panelTitle.replaceChildren(htmlEl(doc, 'p', 'plot-hint',
          'Click or tap any point on the plot, or use the dropdown to search and select candidates.'));
        panelBody.replaceChildren();
        return;
      }

      if (selected.length === 1) {
        var m = bySlug.get(selected[0]);
        panelTitle.className = 'plot-panel-title';
        panelTitle.replaceChildren(makeSlotPill('A', m));

        var metrics = htmlEl(doc, 'div', 'plot-metrics');
        metrics.append(
          metricPill('SoftMinZ', formatScore(m.softminz)),
          metricPill('Cost / task', formatCost(m.cost_task)),
          metricPill('Mean z', formatZ(m.mean_z)),
          metricPill('Worst z', formatZ(m.worst_z))
        );

        var wrap = htmlEl(doc, 'div', 'h2h-wrap plot-table-wrap');
        var tbl = htmlEl(doc, 'table');
        var thead = htmlEl(doc, 'thead');
        var htr = htmlEl(doc, 'tr');
        htr.append(
          htmlEl(doc, 'th', '', 'Component'),
          htmlEl(doc, 'th', 'num', 'Cohort z-score'),
          htmlEl(doc, 'th', 'plot-bar-col', 'Relative z')
        );
        thead.append(htr);

        var tbody = htmlEl(doc, 'tbody');
        var maxAbsZ = Math.max(2.0, Math.max.apply(null, m.z.map(Math.abs)));
        data.components.forEach(function (comp, i) {
          var z = m.z[i];
          var tr = htmlEl(doc, 'tr');
          tr.setAttribute('data-component', comp.key);
          var th = htmlEl(doc, 'th', '', comp.label);
          th.scope = 'row';
          var tdZ = htmlEl(doc, 'td', 'num ' + deltaClass(z), formatZ(z));
          var tdBar = htmlEl(doc, 'td', 'plot-bar-cell');
          var track = htmlEl(doc, 'div', 'plot-bar-track');
          var fill = htmlEl(doc, 'div', 'plot-bar-fill ' + (z >= 0 ? 'pos' : 'neg'));
          var pct = Math.min(50, (Math.abs(z) / maxAbsZ) * 50);
          fill.style.width = pct.toFixed(1) + '%';
          if (z >= 0) fill.style.left = '50%';
          else fill.style.right = '50%';
          track.append(fill);
          tdBar.append(track);
          tr.append(th, tdZ, tdBar);
          tbody.append(tr);
        });
        tbl.append(thead, tbody);
        wrap.append(tbl);
        panelBody.replaceChildren(
          htmlEl(doc, 'p', 'note plot-panel-note', 'Select a second point on the plot or from the dropdown to compare side by side.'),
          metrics,
          wrap
        );
        return;
      }

      // Two models selected: side-by-side comparison directly below the figure
      var a = bySlug.get(selected[0]);
      var b = bySlug.get(selected[1]);
      panelTitle.className = 'plot-panel-title plot-pair';
      panelTitle.replaceChildren(makeSlotPill('A', a), htmlEl(doc, 'span', 'plot-vs', 'vs'), makeSlotPill('B', b));

      var note2 = htmlEl(doc, 'p', 'note plot-panel-note',
        'Δz = A − B (unrounded single-cohort z-scores, shown to 3 decimals). Selecting a third point keeps the two most recently selected candidates.');

      var wrap2 = htmlEl(doc, 'div', 'h2h-wrap plot-table-wrap');
      var tbl2 = htmlEl(doc, 'table');
      var thead2 = htmlEl(doc, 'thead');
      var htr2 = htmlEl(doc, 'tr');
      htr2.append(
        htmlEl(doc, 'th', '', 'Component'),
        htmlEl(doc, 'th', 'num', 'A: ' + a.name + ' z'),
        htmlEl(doc, 'th', 'num', 'B: ' + b.name + ' z'),
        htmlEl(doc, 'th', 'num', 'Δz (A − B)')
      );
      thead2.append(htr2);

      var tbody2 = htmlEl(doc, 'tbody');
      data.components.forEach(function (comp, i) {
        var az = a.z[i], bz = b.z[i], delta = az - bz;
        var cls = deltaClass(delta);
        var display = formatDelta(delta);
        var winner = cls === 'h2h-tie' ? 'tie at displayed precision' :
          'favors ' + (delta > 0 ? a.name : b.name);
        var tr = htmlEl(doc, 'tr');
        tr.setAttribute('data-component', comp.key);
        var th = htmlEl(doc, 'th', '', comp.label);
        th.scope = 'row';
        var tdDelta = htmlEl(doc, 'td', 'num ' + cls, display);
        tdDelta.setAttribute('aria-label', display + ', ' + winner);
        tr.append(th, htmlEl(doc, 'td', 'num', formatZ(az)), htmlEl(doc, 'td', 'num', formatZ(bz)), tdDelta);
        tbody2.append(tr);
      });

      var tfoot2 = htmlEl(doc, 'tfoot');
      var smzDiff = a.softminz - b.softminz;
      var smzCls = Math.abs(smzDiff) < 0.005 ? 'h2h-tie' : smzDiff > 0 ? 'h2h-positive' : 'h2h-negative';
      var costDeltaStr = '—';
      if (a.cost_task !== null && b.cost_task !== null && b.cost_task > 0) {
        var cd = a.cost_task - b.cost_task;
        var sign = cd > 0 ? '+' : cd < 0 ? '−' : '';
        costDeltaStr = sign + '$' + Math.abs(cd).toFixed(4) + ' (' + (a.cost_task / b.cost_task).toFixed(2) + '×)';
      }
      var summaryRows = [
        ['SoftMinZ', formatScore(a.softminz), formatScore(b.softminz), formatSigned2(smzDiff), smzCls],
        ['Mean z', formatZ(a.mean_z), formatZ(b.mean_z), formatDelta(a.mean_z - b.mean_z), deltaClass(a.mean_z - b.mean_z)],
        ['Worst z', formatZ(a.worst_z), formatZ(b.worst_z), formatDelta(a.worst_z - b.worst_z), deltaClass(a.worst_z - b.worst_z)],
        ['Cost per task', formatCost(a.cost_task), formatCost(b.cost_task), costDeltaStr, 'h2h-tie'],
      ];
      summaryRows.forEach(function (spec) {
        var tr = htmlEl(doc, 'tr', 'plot-summary-row');
        var th = htmlEl(doc, 'th', '', spec[0]);
        th.scope = 'row';
        tr.append(
          th,
          htmlEl(doc, 'td', 'num', spec[1]),
          htmlEl(doc, 'td', 'num', spec[2]),
          htmlEl(doc, 'td', 'num ' + spec[4], spec[3])
        );
        tfoot2.append(tr);
      });

      tbl2.append(thead2, tbody2, tfoot2);
      wrap2.append(tbl2);
      panelBody.replaceChildren(note2, wrap2);
    }

    function selectSlug(slug) {
      if (!bySlug.has(slug)) return;
      pickOrder = nextSelection(pickOrder, slug);
      selected = pickOrder;
      renderSelectionOverlay();
      renderPanel();
    }

    function swapSelection() {
      if (selected.length !== 2) return;
      selected = [selected[1], selected[0]];
      renderSelectionOverlay();
      renderPanel();
    }

    function clearSelection() {
      selected = pickOrder = [];
      renderSelectionOverlay();
      renderPanel();
    }

    // Draw non-frontier points first, then frontier points on top.
    var orderedPoints = plotted.filter(function (m) { return !frontMeta.has(m.slug); })
      .concat(front);

    orderedPoints.forEach(function (m) {
      var pt = coords.get(m.slug);
      var fm = frontMeta.get(m.slug);
      var g = svgEl(doc, 'g', {
        class: 'plot-pt' + (fm ? ' plot-pt-frontier' : ''),
        transform: 'translate(' + pt.x.toFixed(2) + ',' + pt.y.toFixed(2) + ')',
        tabindex: '0',
        role: 'button',
        'data-point-slug': m.slug,
        'aria-pressed': 'false',
        'aria-label': m.name + ', SoftMinZ ' + formatScore(m.softminz) + ', cost ' + formatCostShort(m.cost_task) + ' per task' + (fm ? ', Pareto frontier' : ''),
      });
      var glyph = fm
        ? makeMarker(doc, fm.shape, fm.shape === '*' ? 6.6 : 5.8, fm.color, '#ffffff', 1.15)
        : makeMarker(doc, 'o', 4.8, '#b6c3d0', '#ffffff', 0.9);
      glyph.setAttribute('class', 'plot-glyph');
      var hit = svgEl(doc, 'circle', {cx: 0, cy: 0, r: 10, fill: 'transparent', stroke: 'none', class: 'plot-hit'});
      g.append(glyph, hit);

      g.addEventListener('click', function (ev) {
        // Pointer clicks bubble to the nearest-point resolver, even on overlapping hit circles.
        if (ev && ev.detail) return;
        if (ev && ev.stopPropagation) ev.stopPropagation();
        selectSlug(m.slug);
        if (!tooltip.hidden) showTooltip(m.slug);
      });
      g.addEventListener('keydown', function (ev) {
        if (ev && (ev.key === 'Enter' || ev.key === ' ')) {
          if (ev.preventDefault) ev.preventDefault();
          selectSlug(m.slug);
        }
      });
      g.addEventListener('pointerenter', function () { showTooltip(m.slug); });
      g.addEventListener('pointerleave', hideTooltip);
      g.addEventListener('focus', function () { showTooltip(m.slug); });
      g.addEventListener('blur', hideTooltip);

      pointsLayer.append(g);
      pointGroups.set(m.slug, g);
    });

    // Keep fractional touch coordinates before browsers snap clicks to a nearby hit target.
    var down = null;
    svg.addEventListener('pointerdown', function (ev) { down = ev; });
    svg.addEventListener('pointercancel', function () { down = null; });
    svg.addEventListener('click', function (ev) {
      ev = down || ev;
      down = null;
      hideTooltip();
      if (!ev || !svg.getBoundingClientRect) return;
      var rect = svg.getBoundingClientRect();
      if (!rect || !rect.width || !rect.height) return;
      var vx = ((ev.clientX - rect.left) / rect.width) * W;
      var vy = ((ev.clientY - rect.top) / rect.height) * H;
      var bestSlug = null, bestD2 = 20 * 20;
      coords.forEach(function (pt, slug) {
        var dx = pt.x - vx, dy = pt.y - vy;
        var d2 = dx * dx + dy * dy;
        if (d2 < bestD2) { bestD2 = d2; bestSlug = slug; }
      });
      if (bestSlug) selectSlug(bestSlug);
    });

    svg.append(pointsLayer, selectLayer);
    svgWrap.append(svg, tooltip);

    // Clickable Pareto frontier legend beside the plot
    var legend = htmlEl(doc, 'details', 'plot-legend');
    legend.open = !doc.defaultView || doc.defaultView.matchMedia('(min-width: 861px)').matches;
    legend.setAttribute('aria-label', 'Pareto frontier legend');
    legend.append(htmlEl(doc, 'summary', 'plot-legend-title', 'Pareto frontier — cheapest first'));
    var otherRow = htmlEl(doc, 'div', 'plot-legend-other');
    var otherSvg = svgEl(doc, 'svg', {viewBox: '-8 -8 16 16', class: 'plot-swatch', 'aria-hidden': 'true'});
    otherSvg.append(makeMarker(doc, 'o', 4.5, '#b6c3d0', '#ffffff', 0.8));
    otherRow.append(otherSvg, htmlEl(doc, 'span', '', 'Other plotted candidates (N=' + (plotted.length - front.length) + ')'));
    legend.append(otherRow);

    var legendList = htmlEl(doc, 'div', 'plot-legend-list');
    front.forEach(function (m) {
      var fm = frontMeta.get(m.slug);
      var btn = htmlEl(doc, 'button', 'plot-legend-item');
      btn.setAttribute('type', 'button');
      btn.setAttribute('data-legend-slug', m.slug);
      btn.setAttribute('aria-pressed', 'false');
      var sw = svgEl(doc, 'svg', {viewBox: '-9 -9 18 18', class: 'plot-swatch', 'aria-hidden': 'true'});
      sw.append(makeMarker(doc, fm.shape, fm.shape === '*' ? 6.2 : 5.4, fm.color, '#ffffff', 1.0));
      var lbl = htmlEl(doc, 'span', 'plot-legend-label', fm.index + '. ' + m.name);
      var cost = htmlEl(doc, 'span', 'plot-legend-cost', formatCostShort(m.cost_task));
      var tag = htmlEl(doc, 'span', 'plot-legend-tag', '');
      tag.hidden = true;
      btn.append(sw, lbl, cost, tag);
      btn.addEventListener('click', function () { selectSlug(m.slug); });
      btn.addEventListener('pointerenter', function () { showTooltip(m.slug); });
      btn.addEventListener('pointerleave', hideTooltip);
      legendList.append(btn);
      legendButtons.set(m.slug, {btn: btn, tag: tag});
    });
    legend.append(legendList);

    stage.append(svgWrap, legend);
    container.replaceChildren(titleEl, stage, panel);
    renderSelectionOverlay();
    renderPanel();

    container.hidden = false;
    var fallback = findFallbackImg(container);
    if (fallback) fallback.hidden = true;

    return {
      select: selectSlug,
      swap: swapSelection,
      clear: clearSelection,
      getSelected: function () { return selected.slice(); },
    };
  }

  function mount(doc) {
    if (!doc || !doc.querySelectorAll) return null;
    var containers = Array.prototype.slice.call(doc.querySelectorAll('[data-plot]'));
    var handles = [];
    containers.forEach(function (container) {
      var handle = mountPlot(doc, container);
      if (handle) handles.push(handle);
    });
    return handles.length ? handles : null;
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = {
      nextSelection: nextSelection,
      formatZ: formatZ,
      formatDelta: formatDelta,
      deltaClass: deltaClass,
      formatCost: formatCost,
      turboColor: turboColor,
      mount: mount,
    };
  }
  if (typeof document !== 'undefined') mount(document);
}());
