/*
 * Графики FocusStudy без сборки и сторонних библиотек.
 * Перенесены с 21st.dev с сохранением устройства и поведения:
 *   Radial Progress (PrequelUI Animate, MIT), Activity Heatmap (kuratlielia), Bar Chart Interactive (paceui).
 * Данные приходят из Django через json_script.
 */
(function () {
  'use strict';

  var NS = 'http://www.w3.org/2000/svg';
  var DAY = 86400000;
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function svg(tag, attrs, parent) {
    var node = document.createElementNS(NS, tag);
    for (var k in attrs) node.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(node);
    return node;
  }
  function html(tag, cls, parent, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  }
  function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }
  function plural(n, forms) {
    var m10 = n % 10, m100 = n % 100;
    if (m10 === 1 && m100 !== 11) return forms[0];
    if (m10 >= 2 && m10 <= 4 && (m100 < 12 || m100 > 14)) return forms[1];
    return forms[2];
  }
  // cubic-bezier(0.22, 1, 0.36, 1), как ease в исходном компоненте
  function bezier(x1, y1, x2, y2) {
    var cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
    var cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
    return function (x) {
      var t = x;
      for (var i = 0; i < 8; i++) {
        var e = ((ax * t + bx) * t + cx) * t - x, d = (3 * ax * t + 2 * bx) * t + cx;
        if (Math.abs(e) < 1e-5 || !d) break;
        t -= e / d;
      }
      t = clamp(t, 0, 1);
      return ((ay * t + by) * t + cy) * t;
    };
  }
  var easeOut = bezier(0.22, 1, 0.36, 1);
  function whenVisible(node, amount, cb) {
    if (!('IntersectionObserver' in window)) { cb(); return; }
    var io = new IntersectionObserver(function (entries) {
      if (entries.some(function (e) { return e.isIntersecting; })) { io.disconnect(); cb(); }
    }, { threshold: amount, rootMargin: '0px 0px -10% 0px' });
    io.observe(node);
  }
  function readJSON(id) {
    var node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  }
  var toUtc = function (iso) { return Date.parse(iso + 'T00:00:00Z'); };

  /* ---------------- Radial Progress ---------------- */

  function radialProgress(root) {
    var value = clamp(+root.dataset.value || 0, 0, 100);
    var size = +root.dataset.size || 180;
    var stroke = +root.dataset.stroke || 12;
    var tickCount = Math.max(4, Math.round(+root.dataset.ticks || 48));
    var duration = Math.max(0.2, +root.dataset.duration || 1.4) * 1000;
    var radius = Math.max(1, (size - stroke) / 2), c = size / 2;
    var id = 'rp' + Math.random().toString(36).slice(2, 8);

    root.style.width = root.style.height = size + 'px';
    root.setAttribute('role', 'progressbar');
    root.setAttribute('aria-valuemin', '0');
    root.setAttribute('aria-valuemax', '100');
    root.setAttribute('aria-valuenow', Math.round(value));
    root.setAttribute('aria-valuetext', Math.round(value) + '%');

    var s = svg('svg', { width: size, height: size, viewBox: '0 0 ' + size + ' ' + size, class: 'rp-svg', 'aria-hidden': 'true' });
    var grad = svg('linearGradient', { id: id, x1: '0%', y1: '0%', x2: '100%', y2: '100%' }, svg('defs', {}, s));
    svg('stop', { offset: '0%', 'stop-color': 'currentColor', 'stop-opacity': '0.45' }, grad);
    svg('stop', { offset: '100%', 'stop-color': 'currentColor', 'stop-opacity': '1' }, grad);
    svg('circle', { cx: c, cy: c, r: radius, fill: 'none', stroke: 'currentColor', 'stroke-opacity': '0.12', 'stroke-width': stroke, 'stroke-linecap': 'round' }, s);
    var arc = svg('circle', {
      cx: c, cy: c, r: radius, fill: 'none', stroke: 'url(#' + id + ')', 'stroke-width': stroke, 'stroke-linecap': 'round',
      pathLength: 1, 'stroke-dasharray': '1 1', 'stroke-dashoffset': 1, class: 'rp-arc'
    }, s);
    arc.style.opacity = 0;
    // Риски вокруг кольца: каждая шестая длиннее, пройденные ярче
    for (var i = 0; i < tickCount; i++) {
      var major = i % 6 === 0, active = (i / tickCount) * 100 <= value;
      var inner = radius + stroke / 2 + 4, outer = inner + (major ? 6 : 3);
      svg('line', {
        x1: c, y1: c - inner, x2: c, y2: c - outer, stroke: 'currentColor', 'stroke-opacity': active ? 0.55 : 0.12,
        'stroke-width': major ? 1.5 : 1, 'stroke-linecap': 'round', transform: 'rotate(' + ((i / tickCount) * 360 + 90) + ' ' + c + ' ' + c + ')'
      }, s);
    }
    root.appendChild(s);

    var center = html('div', 'rp-center', root);
    var num = html('span', 'rp-num', center, '0');
    num.style.fontSize = Math.max(24, Math.round(size * 0.26)) + 'px';
    html('small', 'rp-pct', num, '%');
    if (root.dataset.label) html('span', 'rp-label', center, root.dataset.label);
    var digits = num.firstChild;

    whenVisible(root, 0, function () {
      if (value > 0) arc.style.opacity = 1;
      if (reduce) { arc.style.transition = 'none'; arc.setAttribute('stroke-dashoffset', 1 - value / 100); digits.nodeValue = Math.round(value); return; }
      requestAnimationFrame(function () { arc.setAttribute('stroke-dashoffset', 1 - value / 100); });
      var t0 = performance.now();
      (function step(t) {
        var k = Math.min(1, (t - t0) / duration);
        digits.nodeValue = Math.round(value * easeOut(k));
        if (k < 1) requestAnimationFrame(step);
      })(t0);
    });
  }

  /* ---------------- Activity Heatmap ---------------- */

  function activityHeatmap(root, data) {
    var unit = ['сдача', 'сдачи', 'сдач'];
    var weekStartsOn = 1;
    var days = data.days;
    var start = toUtc(days[0].date), length = days.length;
    var counts = days.map(function (d) { return Math.max(0, d.count); });
    var maxCount = counts.reduce(function (a, b) { return Math.max(a, b); }, 0);
    var bounds = [Math.max(1, Math.ceil(maxCount * 0.25)), Math.max(2, Math.ceil(maxCount * 0.5)), Math.max(3, Math.ceil(maxCount * 0.75))];
    var levels = counts.map(function (n) { return n <= 0 ? 0 : n <= bounds[0] ? 1 : n <= bounds[1] ? 2 : n <= bounds[2] ? 3 : 4; });
    var lead = (new Date(start).getUTCDay() - weekStartsOn + 7) % 7;
    var weeks = Math.ceil((lead + length) / 7);
    var total = counts.reduce(function (a, b) { return a + b; }, 0);
    var perLevel = [0, 0, 0, 0, 0];
    levels.forEach(function (l) { perLevel[l]++; });

    var fmtMonth = new Intl.DateTimeFormat('ru', { month: 'short', timeZone: 'UTC' });
    var fmtLong = new Intl.DateTimeFormat('ru', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
    var fmtShort = new Intl.DateTimeFormat('ru', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
    var fmtWeekday = new Intl.DateTimeFormat('ru', { weekday: 'short', timeZone: 'UTC' });

    var months = [];
    for (var i = 0; i < length; i++) {
      var dt = new Date(start + i * DAY);
      if (i === 0 || dt.getUTCDate() === 1) months.push({ col: Math.floor((lead + i) / 7), label: fmtMonth.format(dt).replace('.', '') });
    }
    // Неполный первый месяц оставляет подпись, только если до следующей есть место
    if (months.length > 1 && months[1].col - months[0].col < 3) months.shift();

    root.textContent = '';
    root.classList.add('hm');

    var head = html('div', 'hm-head', root);
    var summary = html('p', 'hm-summary', head);
    var totalEl = html('span', 'hm-total', summary);
    var num = html('span', 'hm-num', totalEl);
    String(total).split('').forEach(function (ch, idx) {
      var place = html('span', 'hm-place', num, ch);
      place.style.animationDelay = Math.min((String(total).length - idx) * 18, 90) + 'ms';
    });
    totalEl.appendChild(document.createTextNode(' ' + plural(total, unit)));
    html('span', 'hm-period', summary, ' за ' + data.period);

    var scroller = html('div', 'hm-scroller', root);
    var canvas = html('div', 'hm-canvas', scroller);
    canvas.style.setProperty('--weeks', weeks);
    var monthsRow = html('div', 'hm-months', canvas);
    monthsRow.setAttribute('aria-hidden', 'true');
    months.forEach(function (m) { html('span', 'hm-month', monthsRow, m.label).style.setProperty('--col', m.col); });
    var weekdays = html('div', 'hm-weekdays', canvas);
    weekdays.setAttribute('aria-hidden', 'true');
    for (var r = 0; r < 7; r++) {
      var wd = (r + weekStartsOn) % 7;
      html('span', 'hm-weekday', weekdays, wd % 2 === 1 ? fmtWeekday.format(new Date((3 + wd) * DAY)) : '');
    }
    var plot = html('div', 'hm-plot', canvas);
    var grid = html('div', 'hm-grid', plot);
    grid.setAttribute('role', 'grid');
    grid.setAttribute('aria-label', root.dataset.label || 'Сдачи по дням');
    grid.setAttribute('aria-readonly', 'true');
    grid.dataset.reveal = 'hidden';

    var WAVE = 420, maxDiagonal = Math.max(1, weeks - 1 + 6), step = Math.min(12, WAVE / maxDiagonal);
    var tabDay = length - 1;
    for (r = 0; r < 7; r++) {
      var row = html('div', 'hm-row', grid);
      row.setAttribute('role', 'row');
      for (var col = 0; col < weeks; col++) {
        var index = col * 7 + r - lead;
        var cell = html('span', 'hm-cell', row);
        cell.style.setProperty('--wave', Math.round((col + r) * step) + 'ms');
        if (index < 0 || index >= length) { cell.dataset.empty = ''; cell.setAttribute('aria-hidden', 'true'); continue; }
        var n = counts[index], date = new Date(start + index * DAY);
        cell.setAttribute('role', 'gridcell');
        cell.dataset.index = index;
        cell.dataset.level = levels[index];
        cell.tabIndex = index === tabDay ? 0 : -1;
        cell.setAttribute('aria-label', (n ? n + ' ' + plural(n, unit) : 'Нет сдач') + ', ' + fmtLong.format(date));
      }
    }

    // Легенда: наведение подсвечивает уровень на сетке, нажатие закрепляет
    var legend = html('div', 'hm-legend', root);
    var caption = html('span', 'hm-caption', legend);
    caption.setAttribute('aria-live', 'polite');
    var scale = html('span', 'hm-scale', legend);
    html('span', 'hm-legend-text', scale, 'Меньше').setAttribute('aria-hidden', 'true');
    var swatches = html('div', 'hm-swatches', scale);
    swatches.setAttribute('role', 'group');
    swatches.setAttribute('aria-label', 'Подсветить дни по уровню');
    html('span', 'hm-legend-text', scale, 'Больше').setAttribute('aria-hidden', 'true');
    var a = bounds[0], b = bounds[1], c = bounds[2];
    var span = function (lo, hi) { return lo === hi ? lo + (lo === 1 ? ' сдачей' : ' сдачами') : lo + '–' + hi + ' сдачами'; };
    var ranges = ['без сдач', span(1, a), span(a + 1, b), span(b + 1, c), (c + 1) + '+ сдачами'];
    var pinned = null, preview = null, previewTimer = 0;
    function applyHighlight() {
      var h = preview != null ? preview : pinned;
      if (h == null) { delete grid.dataset.highlight; caption.textContent = ''; return; }
      grid.dataset.highlight = h;
      var dn = perLevel[h];
      caption.textContent = dn + ' ' + plural(dn, ['день', 'дня', 'дней']) + (h === 0 ? ' без сдач' : ' с ' + ranges[h]);
      caption.classList.remove('rise'); void caption.offsetWidth; caption.classList.add('rise');
    }
    [0, 1, 2, 3, 4].forEach(function (level) {
      var sw = html('button', 'hm-swatch', swatches);
      sw.type = 'button';
      sw.dataset.level = level;
      sw.tabIndex = level === 0 ? 0 : -1;
      sw.setAttribute('aria-pressed', 'false');
      sw.setAttribute('aria-label', 'Подсветить дни ' + (level === 0 ? 'без сдач' : 'с ' + ranges[level]));
      sw.addEventListener('click', function () {
        pinned = pinned === level ? null : level;
        swatches.querySelectorAll('.hm-swatch').forEach(function (x) { x.setAttribute('aria-pressed', String(+x.dataset.level === pinned)); });
        applyHighlight();
      });
      function on() { clearTimeout(previewTimer); preview = level; applyHighlight(); }
      function off() { clearTimeout(previewTimer); previewTimer = setTimeout(function () { preview = null; applyHighlight(); }, 90); }
      sw.addEventListener('pointerenter', on);
      sw.addEventListener('pointerleave', off);
      sw.addEventListener('focus', on);
      sw.addEventListener('blur', off);
    });
    swatches.addEventListener('keydown', function (e) {
      var cur = +document.activeElement.dataset.level || 0;
      var moves = { ArrowLeft: cur - 1, ArrowRight: cur + 1, Home: 0, End: 4 };
      if (!(e.key in moves)) return;
      e.preventDefault();
      var next = swatches.querySelector('[data-level="' + clamp(moves[e.key], 0, 4) + '"]');
      swatches.querySelectorAll('.hm-swatch').forEach(function (x) { x.tabIndex = -1; });
      next.tabIndex = 0; next.focus();
    });

    // Подсказка: одна на всю сетку, при открытии встаёт на место, дальше скользит между клетками
    var tip = html('div', 'hm-tip', root);
    tip.setAttribute('aria-hidden', 'true');
    var bubble = html('div', 'hm-bubble', tip);
    var tipBody = html('span', 'hm-tip-body', bubble);
    var open = false, lastValue = null, hideTimer = 0;
    function showTip(cell) {
      clearTimeout(hideTimer);
      var idx = +cell.dataset.index, value = counts[idx], date = new Date(start + idx * DAY);
      var dir = open && lastValue != null ? Math.sign(value - lastValue) : null;
      var lines = html('span', 'hm-tip-lines');
      html('span', 'hm-tip-primary', lines, value ? value + ' ' + plural(value, unit) : 'Нет сдач');
      html('span', 'hm-tip-secondary', lines, fmtShort.format(date));
      if (dir !== null && !reduce) lines.classList.add(dir > 0 ? 'from-up' : dir < 0 ? 'from-down' : 'from-fade');
      tipBody.textContent = '';
      tipBody.appendChild(lines);
      var box = root.getBoundingClientRect(), rc = cell.getBoundingClientRect();
      var half = tipBody.offsetWidth / 2 + 13;
      var x = clamp(rc.left - box.left + rc.width / 2, half + 2, box.width - half - 2), y = rc.top - box.top;
      tip.classList.toggle('glide', open && !reduce);
      tip.style.transform = 'translate(' + x + 'px,' + y + 'px)';
      lastValue = value;
      open = true;
      bubble.classList.add('open');
    }
    function hideSoon(delay) {
      clearTimeout(hideTimer);
      hideTimer = setTimeout(function () { open = false; lastValue = null; bubble.classList.remove('open'); }, delay);
    }
    function cellOf(node) {
      var cell = node && node.closest ? node.closest('[data-index]') : null;
      return cell && grid.contains(cell) ? cell : null;
    }
    grid.addEventListener('pointerover', function (e) { var cell = cellOf(e.target); if (cell) showTip(cell); });
    grid.addEventListener('pointerleave', function (e) {
      var focused = cellOf(document.activeElement);
      if (focused && focused.matches(':focus-visible')) showTip(focused);
      else hideSoon(e.pointerType === 'touch' ? 2400 : 110);
    });
    grid.addEventListener('focusin', function (e) {
      var cell = cellOf(e.target);
      if (!cell) return;
      grid.querySelectorAll('[data-index]').forEach(function (x) { x.tabIndex = -1; });
      cell.tabIndex = 0;
      showTip(cell);
    });
    grid.addEventListener('focusout', function (e) { if (!grid.contains(e.relatedTarget)) hideSoon(0); });
    function openDay(idx) {
      var d = new Date(start + idx * DAY);
      if (root.dataset.calendar) window.location = root.dataset.calendar + '?m=' + d.getUTCFullYear() + '-' + (d.getUTCMonth() + 1);
    }
    grid.addEventListener('click', function (e) { var cell = cellOf(e.target); if (cell) openDay(+cell.dataset.index); });
    grid.addEventListener('keydown', function (e) {
      var cell = cellOf(e.target);
      if (!cell) return;
      var idx = +cell.dataset.index;
      var moves = { ArrowUp: idx - 1, ArrowDown: idx + 1, ArrowLeft: idx - 7, ArrowRight: idx + 7, Home: 0, End: length - 1 };
      if (e.key in moves) {
        e.preventDefault();
        var next = grid.querySelector('[data-index="' + clamp(moves[e.key], 0, length - 1) + '"]');
        if (next) next.focus();
      } else if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault(); openDay(idx);
      } else if (e.key === 'Escape' && open) {
        e.preventDefault(); hideSoon(0);
      }
    });
    scroller.addEventListener('scroll', function () { if (open) hideSoon(0); }, { passive: true });

    // На узком экране сразу видны последние недели, как на GitHub
    scroller.scrollLeft = scroller.scrollWidth;

    // Клетки появляются волной по диагонали, когда карта попадает в окно
    whenVisible(plot, 0.35, function () {
      if (reduce) { grid.dataset.reveal = 'done'; return; }
      requestAnimationFrame(function () {
        grid.dataset.reveal = 'revealing';
        setTimeout(function () { grid.dataset.reveal = 'done'; }, WAVE + 700);
      });
    });
  }

  /* ---------------- Bar Chart Interactive ---------------- */

  function niceStep(maxValue, count) {
    var raw = Math.max(1, maxValue) / count, pow = Math.pow(10, Math.floor(Math.log10(raw))), f = raw / pow;
    return Math.max(1, (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * pow); // сдачи только целые
  }

  function barChart(root, data) {
    var series = {
      ontime: { label: 'Вовремя', color: 'var(--violet)' },
      late: { label: 'С опозданием', color: 'var(--coral)' }
    };
    var days = data.days.map(function (d) { return { date: new Date(toUtc(d.date)), ontime: d.ontime, late: d.late }; });
    var active = 'ontime';
    var chartBox = root.querySelector('.bars-chart');
    var legendDot = root.querySelector('.bars-legend i');
    var legendText = root.querySelector('.bars-legend span');
    var tabs = root.querySelectorAll('[data-key]');
    var height = 280, m = { top: 8, right: 4, bottom: 26, left: 34 };
    var fmtTip = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
    var fmtAxis = new Intl.DateTimeFormat('ru', { day: 'numeric', month: 'short', timeZone: 'UTC' });
    var s, rects = [], gridG, band = 0, width = 0, focused = -1;

    var tip = html('div', 'bars-tip', chartBox);
    tip.setAttribute('aria-hidden', 'true');

    function yScale() {
      var max = days.reduce(function (a, d) { return Math.max(a, d[active]); }, 0);
      var stepY = niceStep(max, 4);
      return { step: stepY, top: Math.max(stepY, Math.ceil(max / stepY) * stepY) };
    }
    function yOf(v, sc) { return m.top + (height - m.top - m.bottom) * (1 - v / sc.top); }

    function drawAxes(sc) {
      gridG.textContent = '';
      for (var v = 0; v <= sc.top + 1e-9; v += sc.step) {
        var y = yOf(v, sc);
        svg('line', { x1: m.left, x2: width - m.right, y1: y, y2: y, class: v === 0 ? 'bars-base' : 'bars-grid' }, gridG);
        svg('text', { x: m.left - 8, y: y + 4, 'text-anchor': 'end', class: 'bars-tick' }, gridG).textContent = v;
      }
    }

    function build(animateIn) {
      chartBox.querySelectorAll('svg').forEach(function (n) { n.remove(); });
      width = chartBox.clientWidth;
      band = (width - m.left - m.right) / days.length;
      s = svg('svg', { width: width, height: height, viewBox: '0 0 ' + width + ' ' + height, role: 'img' });
      s.setAttribute('aria-label', 'Столбики: сдачи по дням, ' + series[active].label.toLowerCase());
      chartBox.insertBefore(s, tip);
      gridG = svg('g', {}, s);
      var xg = svg('g', {}, s);
      var lastX = -Infinity;
      days.forEach(function (d, i) {
        if (i === 0 || d.date.getUTCDate() === 1) {
          var x = m.left + i * band;
          if (x - lastX > 54) { svg('text', { x: x, y: height - 6, class: 'bars-tick' }, xg).textContent = fmtAxis.format(d.date).replace('.', ''); lastX = x; }
        }
      });
      var barsG = svg('g', {}, s);
      var w = Math.max(1, band - Math.min(3, band * 0.3));
      var sc = yScale();
      drawAxes(sc);
      var base = yOf(0, sc);
      rects = days.map(function (_, i) {
        var rect = svg('rect', { x: m.left + i * band + (band - w) / 2, width: w, rx: Math.min(2, w / 2), class: 'bars-bar' }, barsG);
        rect.style.fill = series[active].color;
        rect.style.y = base + 'px';
        rect.style.height = '0px';
        return rect;
      });
      if (!animateIn || reduce) rects.forEach(function (r) { r.style.transition = 'none'; });
      place(sc);
      if (!animateIn || reduce) requestAnimationFrame(function () { rects.forEach(function (r) { r.style.transition = ''; }); });
      s.addEventListener('pointermove', onMove);
      s.addEventListener('pointerleave', onLeave);
    }

    function place(sc) {
      var base = yOf(0, sc);
      requestAnimationFrame(function () {
        rects.forEach(function (rect, i) {
          var y = yOf(days[i][active], sc);
          rect.style.fill = series[active].color;
          rect.style.y = y + 'px';
          rect.style.height = Math.max(0, base - y) + 'px';
        });
      });
    }

    function onMove(e) {
      var box = s.getBoundingClientRect();
      var i = Math.floor((e.clientX - box.left - m.left) / band);
      if (i < 0 || i >= days.length) { onLeave(); return; }
      focus(i);
    }
    function onLeave() {
      focused = -1;
      s.classList.remove('focusing');
      rects.forEach(function (r) { r.classList.remove('on'); });
      tip.classList.remove('open');
    }
    function focus(i) {
      var wasOpen = focused !== -1;
      if (focused !== -1) rects[focused].classList.remove('on');
      focused = i;
      s.classList.add('focusing');
      rects[i].classList.add('on');
      var d = days[i];
      tip.innerHTML = '';
      html('div', 'bars-tip-title', tip, fmtTip.format(d.date));
      var row = html('div', 'bars-tip-row', tip);
      html('i', '', row).style.background = series[active].color;
      html('span', '', row, series[active].label);
      html('b', '', row, d[active]);
      var x = m.left + i * band + band / 2, sc = yScale();
      var y = Math.min(yOf(d[active], sc), height - m.bottom) - 10;
      x = clamp(x, tip.offsetWidth / 2 + 4, width - tip.offsetWidth / 2 - 4);
      tip.classList.toggle('glide', wasOpen && !reduce);
      tip.style.transform = 'translate(' + x + 'px,' + y + 'px)';
      tip.classList.add('open');
    }

    tabs.forEach(function (tab) {
      tab.addEventListener('click', function () {
        if (tab.dataset.key === active) return;
        active = tab.dataset.key;
        tabs.forEach(function (t) { t.dataset.active = String(t === tab); t.setAttribute('aria-selected', String(t === tab)); });
        legendDot.style.background = series[active].color;
        legendText.textContent = series[active].label + ', сдачи';
        s.setAttribute('aria-label', 'Столбики: сдачи по дням, ' + series[active].label.toLowerCase());
        var sc = yScale();
        drawAxes(sc);
        place(sc);
        if (focused !== -1) focus(focused);
      });
    });

    var lastW = 0;
    if ('ResizeObserver' in window) {
      new ResizeObserver(function () {
        if (Math.abs(chartBox.clientWidth - lastW) < 2) return;
        var first = lastW === 0;
        lastW = chartBox.clientWidth;
        if (!first) build(false);
      }).observe(chartBox);
    }
    whenVisible(chartBox, 0.2, function () { lastW = chartBox.clientWidth; build(true); });
  }

  /* ---------------- запуск ---------------- */

  document.querySelectorAll('[data-radial]').forEach(radialProgress);
  document.querySelectorAll('[data-heatmap]').forEach(function (node) {
    var data = readJSON(node.dataset.heatmap);
    if (data && data.days.length) activityHeatmap(node, data);
  });
  document.querySelectorAll('[data-bars]').forEach(function (node) {
    var data = readJSON(node.dataset.bars);
    if (data && data.days.length) barChart(node, data);
  });
})();
