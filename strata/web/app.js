/* Strata front end: draws the analysis from data.json as a landscape. No libraries. */
(function () {
  'use strict';

  var PALETTE = ['#ffb454', '#ff6b6b', '#bc8cff', '#58a6ff', '#3fb950', '#39c5cf', '#f778ba', '#e3b341', '#79c0ff', '#ff9e64', '#9ece6a', '#c3a6ff'];
  var OTHER_COLOR = '#5b6678';
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var PAD = { l: 26, r: 26, t: 34, b: 34 };
  var PLAY_MS = 9000;

  var $ = function (s) { return document.querySelector(s); };
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function fmt(n) { return Math.round(n).toLocaleString('en-US'); }
  function niceDate(iso) { var p = iso.split('-'); return MONTHS[+p[1] - 1] + ' ' + (+p[2]); }
  function niceDateY(iso) { return niceDate(iso) + ', ' + iso.slice(0, 4); }

  var DATA = null, mode = 'all', metric = 'size', scene = null;
  var hover = null, selected = null, selFault = null;
  var reveal = 1, playing = false, playStart = 0, raf = 0;
  var cv = $('#cv'), ctx = cv.getContext('2d'), W = 0, H = 0, dpr = 1;

  // ---------- scene ----------
  function smooth(arr, w) {
    var out = [], h = Math.floor(w / 2);
    for (var i = 0; i < arr.length; i++) {
      var s = 0, c = 0;
      for (var j = i - h; j <= i + h; j++) if (j >= 0 && j < arr.length) { s += arr[j]; c++; }
      out.push(s / c);
    }
    return out;
  }
  function colorFor(name, i) { return name === 'other' ? OTHER_COLOR : PALETTE[i % PALETTE.length]; }

  function buildScene() {
    var days, layers, faults = [], title;
    if (mode === 'all' && DATA.portfolio) {
      var P = DATA.portfolio; days = P.days; title = 'All repositories';
      var idx = {}; days.forEach(function (d, i) { idx[d] = i; });
      layers = P.repos.map(function (r, i) {
        var v = metric === 'size' ? r.size : smooth(r.activity, 3);
        r.faults.forEach(function (f) { faults.push({ idx: idx[f.date], date: f.date, repo: r.name, sha: f.sha, subject: f.subject, adds: f.adds, dels: f.dels }); });
        return { key: r.name, name: r.name, color: colorFor(r.name, i), values: v, repo: r };
      });
    } else {
      var R = DATA.repos.filter(function (r) { return r.name === mode; })[0] || DATA.repos[0];
      days = R.days; title = R.name;
      var ix = {}; days.forEach(function (d, i) { ix[d] = i; });
      layers = R.layers.map(function (l, i) {
        return { key: l.name, name: l.name, color: colorFor(l.name, i), values: metric === 'size' ? l.size : smooth(l.activity, 3), layer: l };
      });
      R.faults.forEach(function (f) { faults.push({ idx: ix[f.date], date: f.date, repo: R.name, sha: f.sha, subject: f.subject, adds: f.adds, dels: f.dels }); });
    }
    var n = days.length, totals = [], max = 0;
    for (var i = 0; i < n; i++) {
      var t = 0; layers.forEach(function (l) { t += l.values[i] || 0; });
      totals.push(t); if (t > max) max = t;
    }
    var source = mode === 'all' && DATA.portfolio ? DATA.portfolio : currentRepo();
    return { days: days, layers: layers, faults: faults, totals: totals, max: max || 1, n: n, title: title, bytes: source.sizeUnit === 'bytes' };
  }

  // ---------- geometry ----------
  function xAt(i) { return PAD.l + (scene.n === 1 ? 0.5 : i / (scene.n - 1)) * (W - PAD.l - PAD.r); }
  function computeStack() {
    var n = scene.n, scale = (H - PAD.t - PAD.b) / scene.max, cy = PAD.t + (H - PAD.t - PAD.b) / 2;
    scene.scale = scale;
    scene.tops = scene.layers.map(function () { return new Array(n); });
    scene.bots = scene.layers.map(function () { return new Array(n); });
    for (var i = 0; i < n; i++) {
      var y = cy - scene.totals[i] * scale / 2;
      for (var k = 0; k < scene.layers.length; k++) {
        var h = (scene.layers[k].values[i] || 0) * scale;
        scene.tops[k][i] = y; scene.bots[k][i] = y + h; y += h;
      }
    }
  }
  function pathLayer(k) {
    var n = scene.n, t = scene.tops[k], b = scene.bots[k], i;
    ctx.beginPath(); ctx.moveTo(xAt(0), t[0]);
    for (i = 1; i < n; i++) { var mx = (xAt(i - 1) + xAt(i)) / 2, my = (t[i - 1] + t[i]) / 2; ctx.quadraticCurveTo(xAt(i - 1), t[i - 1], mx, my); }
    ctx.lineTo(xAt(n - 1), t[n - 1]); ctx.lineTo(xAt(n - 1), b[n - 1]);
    for (i = n - 2; i >= 0; i--) { var mx2 = (xAt(i + 1) + xAt(i)) / 2, my2 = (b[i + 1] + b[i]) / 2; ctx.quadraticCurveTo(xAt(i + 1), b[i + 1], mx2, my2); }
    ctx.lineTo(xAt(0), b[0]); ctx.closePath();
  }

  // ---------- drawing ----------
  function resize() {
    var r = $('#stage').getBoundingClientRect(); dpr = window.devicePixelRatio || 1;
    W = r.width; H = r.height; cv.width = Math.max(1, Math.round(W * dpr)); cv.height = Math.max(1, Math.round(H * dpr));
    if (scene && scene.n > 1) computeStack();
    draw();
  }
  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    if (!scene || scene.n < 2) { $('#empty').hidden = false; return; }
    $('#empty').hidden = true;
    var n = scene.n, focus = selected || (hover && hover.layer), i;
    // axis
    ctx.font = '11px ui-monospace,Menlo,Consolas,monospace'; ctx.fillStyle = '#6b7788'; ctx.textAlign = 'center';
    var ticks = [];
    if (n > 800) { // long history: one tick per January 1st (first day of each year), thinned to about 9 labels
      var firstIdx = [], seen = {};
      for (i = 0; i < n; i++) { var yr = scene.days[i].slice(0, 4); if (!seen[yr]) { seen[yr] = 1; firstIdx.push([i, yr]); } }
      var every = Math.max(1, Math.ceil(firstIdx.length / 9));
      for (i = 0; i < firstIdx.length; i += every) ticks.push([firstIdx[i][0], firstIdx[i][1]]);
    } else {
      var step = Math.max(1, Math.ceil(n / 9));
      for (i = 0; i < n; i += step) ticks.push([i, niceDate(scene.days[i])]);
    }
    ticks.forEach(function (t) {
      ctx.fillText(t[1], xAt(t[0]), H - 12);
      ctx.strokeStyle = 'rgba(120,135,160,0.12)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(xAt(t[0]), PAD.t - 6); ctx.lineTo(xAt(t[0]), H - PAD.b + 6); ctx.stroke();
    });
    // clip to revealed part
    var rx = PAD.l + reveal * (W - PAD.l - PAD.r);
    ctx.save(); ctx.beginPath(); ctx.rect(0, 0, reveal >= 1 ? W : rx, H); ctx.clip();
    for (var k = scene.layers.length - 1; k >= 0; k--) {
      var L = scene.layers[k], dim = focus && focus !== L;
      pathLayer(k);
      var g = ctx.createLinearGradient(0, PAD.t, 0, H - PAD.b);
      ctx.globalAlpha = dim ? 0.22 : 0.92; g.addColorStop(0, L.color); g.addColorStop(1, shade(L.color, -0.35));
      ctx.fillStyle = g; ctx.fill();
      ctx.globalAlpha = dim ? 0.2 : 0.55; ctx.strokeStyle = shade(L.color, 0.35); ctx.lineWidth = 1; ctx.stroke(); ctx.globalAlpha = 1;
    }
    // fault lines
    scene.faults.forEach(function (f) {
      if (f.idx === undefined) return; var x = xAt(f.idx); if (x > rx && reveal < 1) return;
      var on = selFault === f || (hover && hover.fault === f);
      ctx.strokeStyle = on ? '#ff6b6b' : 'rgba(255,107,107,0.55)'; ctx.lineWidth = on ? 2 : 1; ctx.setLineDash([5, 4]);
      ctx.beginPath(); ctx.moveTo(x, PAD.t - 2); ctx.lineTo(x, H - PAD.b + 4); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = '#ff6b6b'; ctx.beginPath(); ctx.moveTo(x, PAD.t - 14); ctx.lineTo(x + 6, PAD.t - 7); ctx.lineTo(x, PAD.t); ctx.lineTo(x - 6, PAD.t - 7); ctx.closePath(); ctx.fill();
    });
    ctx.restore();
    // scan line while playing
    if (reveal < 1) {
      var sg = ctx.createLinearGradient(rx - 40, 0, rx, 0); sg.addColorStop(0, 'rgba(255,180,84,0)'); sg.addColorStop(1, 'rgba(255,180,84,0.35)');
      ctx.fillStyle = sg; ctx.fillRect(rx - 40, PAD.t - 6, 40, H - PAD.t - PAD.b + 12);
      ctx.strokeStyle = '#ffb454'; ctx.lineWidth = 2; ctx.beginPath(); ctx.moveTo(rx, PAD.t - 6); ctx.lineTo(rx, H - PAD.b + 6); ctx.stroke();
    }
    // hover cursor
    if (hover && hover.i !== undefined && reveal >= 1) {
      var hx = xAt(hover.i); ctx.strokeStyle = 'rgba(232,237,244,0.35)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(hx, PAD.t - 6); ctx.lineTo(hx, H - PAD.b + 6); ctx.stroke();
    }
  }
  function shade(hex, amt) {
    var n = parseInt(hex.slice(1), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    function f(c) { return Math.max(0, Math.min(255, Math.round(amt < 0 ? c * (1 + amt) : c + (255 - c) * amt))); }
    return 'rgb(' + f(r) + ',' + f(g) + ',' + f(b) + ')';
  }

  // ---------- interaction ----------
  function pick(mx, my) {
    if (!scene || scene.n < 2) return null;
    var best = null;
    scene.faults.forEach(function (f) {
      if (f.idx === undefined) return;
      var d = Math.abs(xAt(f.idx) - mx);
      if (d < 9 && my < PAD.t + 14 + (H - PAD.t - PAD.b) && (!best || d < best.d)) best = { f: f, d: d };
    });
    var i = Math.round((mx - PAD.l) / (W - PAD.l - PAD.r) * (scene.n - 1)); i = Math.max(0, Math.min(scene.n - 1, i));
    if (best && (my < PAD.t + 6 || Math.abs(xAt(best.f.idx) - mx) < 5)) return { fault: best.f, i: i };
    for (var k = 0; k < scene.layers.length; k++) if (my >= scene.tops[k][i] && my <= scene.bots[k][i] && scene.bots[k][i] - scene.tops[k][i] > 0.4) return { layer: scene.layers[k], i: i };
    return { i: i };
  }
  var tip = $('#tip');
  function sizeText(v) {
    if (!scene.bytes) return fmt(v) + ' net lines';
    if (v < 1024) return fmt(v) + ' B';
    return v < 1048576 ? (v / 1024).toFixed(1) + ' KB' : (v / 1048576).toFixed(1) + ' MB';
  }
  function showTip(h, mx, my) {
    tip.textContent = '';
    if (!h || (!h.layer && !h.fault)) { tip.hidden = true; return; }
    if (h.fault) {
      var f = h.fault; tip.appendChild(el('b', null, 'Rewrite')); tip.appendChild(el('div', 'f', f.repo + ' · ' + niceDateY(f.date)));
      tip.appendChild(el('div', null, '+' + fmt(f.adds) + ' / -' + fmt(f.dels) + ' lines in one commit'));
      tip.appendChild(el('div', null, f.sha + '  ' + f.subject));
    } else {
      var L = h.layer, v = L.values[h.i];
      tip.appendChild(el('b', null, L.name)); tip.appendChild(el('div', null, niceDateY(scene.days[h.i])));
      tip.appendChild(el('div', null, metric === 'size' ? sizeText(v) : fmt(v) + ' lines changed (3-day average)'));
    }
    tip.hidden = false;
    var tw = tip.offsetWidth, th = tip.offsetHeight;
    tip.style.left = Math.min(W - tw - 6, Math.max(6, mx + 14)) + 'px'; tip.style.top = Math.min(H - th - 6, Math.max(6, my + 14)) + 'px';
  }
  cv.addEventListener('mousemove', function (e) {
    var r = cv.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
    hover = pick(mx, my); showTip(hover, mx, my); cv.style.cursor = hover && (hover.layer || hover.fault) ? 'pointer' : 'crosshair'; draw();
  });
  cv.addEventListener('mouseleave', function () { hover = null; tip.hidden = true; draw(); });
  cv.addEventListener('click', function (e) {
    var r = cv.getBoundingClientRect(), h = pick(e.clientX - r.left, e.clientY - r.top);
    if (h && h.fault) { selFault = h.fault; selected = null; }
    else if (h && h.layer) { selected = (selected === h.layer ? null : h.layer); selFault = null; }
    else { selected = null; selFault = null; }
    renderPanel(); draw();
  });

  // ---------- panels ----------
  function row(label, value) { var d = el('div', 'row'); d.appendChild(el('span', null, label)); d.appendChild(el('span', null, value)); return d; }
  function commitItem(c) {
    var d = el('div', 'item'); d.appendChild(el('i', null, c.date + '  ' + c.sha + '  '));
    d.appendChild(document.createTextNode(c.subject + '  ')); d.appendChild(el('span', 'add', '+' + fmt(c.adds))); d.appendChild(document.createTextNode(' ')); d.appendChild(el('span', 'del', '-' + fmt(c.dels)));
    return d;
  }
  function currentRepo() { return DATA.repos.filter(function (r) { return r.name === mode; })[0]; }
  function renderPanel() {
    var p = $('#panel'); p.textContent = '';
    if (selFault) {
      var f = selFault; p.appendChild(el('h3', null, 'Rewrite')); p.appendChild(el('div', 'pname', f.repo));
      p.appendChild(row('Date', niceDateY(f.date))); p.appendChild(row('Added', fmt(f.adds))); p.appendChild(row('Removed', fmt(f.dels)));
      p.appendChild(el('h3', null, 'Commit')); p.appendChild(el('div', 'item', f.sha + '  ' + f.subject));
      p.appendChild(el('p', 'hint', 'A commit that both added and removed at least ' + DATA.params.faultMin + ' lines: code that was replaced, not just grown.'));
      return;
    }
    if (selected && selected.repo) { // portfolio layer = a repository
      var r = DATA.repos.filter(function (x) { return x.name === selected.name; })[0], s = r.summary;
      p.appendChild(el('h3', null, 'Repository')); p.appendChild(el('div', 'pname', r.name));
      p.appendChild(row('Commits', fmt(s.commits))); p.appendChild(row('Active days', s.activeDays + ' of ' + s.spanDays));
      p.appendChild(row('Lines added', fmt(s.adds))); p.appendChild(row('Lines removed', fmt(s.dels)));
      p.appendChild(row('Rewrites', String(r.faults.length)));
      var go = el('span', 'link', 'Open this repository'); go.addEventListener('click', function () { setMode(r.name); });
      p.appendChild(el('h3', null, 'Inside it')); p.appendChild(el('div', 'hint', 'Main layers: ' + r.layers.slice(0, 4).map(function (l) { return l.name; }).join(', '))); p.appendChild(document.createElement('br')); p.appendChild(go);
      return;
    }
    if (selected && selected.layer) {
      var L = selected.layer, tot = L.adds + L.dels;
      p.appendChild(el('h3', null, 'Layer')); p.appendChild(el('div', 'pname', L.name + (L.name === '(root)' ? '' : '/')));
      p.appendChild(row('Lines added', fmt(L.adds))); p.appendChild(row('Lines removed', fmt(L.dels))); p.appendChild(row('Churn', fmt(tot)));
      p.appendChild(el('h3', null, 'Most changed files')); L.files.forEach(function (f) {
        var d = el('div', 'item', f.path + '  '); d.appendChild(el('span', 'add', '+' + fmt(f.adds))); d.appendChild(document.createTextNode(' ')); d.appendChild(el('span', 'del', '-' + fmt(f.dels))); p.appendChild(d);
      });
      p.appendChild(el('h3', null, 'Commits that shaped it')); L.commits.forEach(function (c) { p.appendChild(commitItem(c)); });
      return;
    }
    // overview
    if (mode === 'all' && DATA.portfolio) {
      p.appendChild(el('h3', null, 'Repositories'));
      DATA.repos.slice().sort(function (a, b) { return b.summary.commits - a.summary.commits; }).forEach(function (r) {
        var d = el('div', 'row'); var a = el('span', 'link', r.name); a.addEventListener('click', function () { setMode(r.name); }); d.appendChild(a); d.appendChild(el('span', null, r.summary.commits + ' commits')); p.appendChild(d);
      });
      p.appendChild(el('p', 'hint', 'Click a band to inspect a repository. Click a red marker for a rewrite. Press play to watch it all get built.'));
    } else {
      var R = currentRepo(), s2 = R.summary;
      p.appendChild(el('h3', null, 'Repository')); p.appendChild(el('div', 'pname', R.name));
      p.appendChild(row('First commit', niceDateY(s2.first))); p.appendChild(row('Latest commit', niceDateY(s2.last)));
      p.appendChild(el('h3', null, 'Biggest single commit')); p.appendChild(el('div', 'item', s2.biggestCommit.sha + '  ' + s2.biggestCommit.subject + '  (' + fmt(s2.biggestCommit.lines) + ' lines)'));
      p.appendChild(el('p', 'hint', 'Click a band to see its files and the commits that shaped it. Red markers are rewrites.'));
    }
  }

  function renderFacts() {
    var f = $('#facts'); f.textContent = '';
    function add(v, l) { var d = el('div', 'fact'); d.appendChild(el('b', null, v)); d.appendChild(el('span', null, l)); f.appendChild(d); }
    if (mode === 'all' && DATA.portfolio) {
      var s = DATA.portfolio.summary; var rw = 0; DATA.repos.forEach(function (r) { rw += r.faults.length; });
      add(fmt(s.repos), 'repositories'); add(fmt(s.commits), 'commits'); add(fmt(s.adds), 'lines written'); add(fmt(s.dels), 'lines replaced or removed');
      add(fmt(s.activeDays) + ' / ' + fmt(s.spanDays), 'days with commits'); add(String(rw), 'rewrites'); add(fmt(s.busiestDay.commits), 'commits on the busiest day (' + niceDateY(s.busiestDay.date) + ')');
    } else {
      var R = currentRepo(), q = R.summary;
      add(fmt(q.commits), 'commits'); add(fmt(q.activeDays) + ' / ' + fmt(q.spanDays), 'days with commits'); add(fmt(q.adds), 'lines written'); add(fmt(q.dels), 'lines replaced or removed'); add(fmt(q.net), 'net lines'); add(String(R.faults.length), 'rewrites'); add(String(R.layers.length), 'layers');
    }
  }
  function renderLegend() {
    var lg = $('#legend'); lg.textContent = '';
    scene.layers.forEach(function (L) {
      var s = el('span'); var i = el('i'); i.style.background = L.color; s.appendChild(i); s.appendChild(document.createTextNode(L.name));
      s.addEventListener('click', function () { selected = (selected === L ? null : L); selFault = null; renderPanel(); draw(); });
      lg.appendChild(s);
    });
    $('#metric').options[0].textContent = scene.bytes ? 'Size (bytes on disk)' : 'Size (net lines)';
    $('#fine').textContent = 'Each band is a ' + (mode === 'all' ? 'repository' : 'top-level folder') + '. ' + (scene.bytes ? 'Size is the bytes of the files at the end of each day on the checked-out branch.' : 'Size is the running total of lines added minus lines removed (an estimate of how big the part grew, not a count of the code that exists today).') + ' Activity is lines added plus removed. A rewrite is one commit that added and removed at least ' + DATA.params.faultMin + ' lines. Lockfiles, images and other generated files are ignored.';
  }

  // ---------- state ----------
  function rebuild() {
    scene = buildScene(); selected = null; selFault = null; hover = null; tip.hidden = true;
    if (scene.n > 1) computeStack();
    renderFacts(); renderLegend(); renderPanel(); draw();
  }
  function setMode(m) { mode = m; $('#mode').value = m; stop(true); rebuild(); }

  // ---------- time-lapse ----------
  function stop(full) { playing = false; cancelAnimationFrame(raf); if (full) reveal = 1; $('#play').textContent = '▶ Play the time-lapse'; $('#play').className = ''; $('#clock').textContent = ''; draw(); }
  function tick(ts) {
    if (!playing) return;
    reveal = Math.min(1, (ts - playStart) / PLAY_MS);
    var i = Math.min(scene.n - 1, Math.floor(reveal * (scene.n - 1)));
    $('#clock').textContent = niceDateY(scene.days[i]);
    draw();
    if (reveal >= 1) { stop(true); $('#play').textContent = '↻ Replay'; return; }
    raf = requestAnimationFrame(tick);
  }
  $('#play').addEventListener('click', function () {
    if (!scene || scene.n < 2) return;
    if (playing) { stop(true); return; }
    selected = null; selFault = null; renderPanel();
    playing = true; reveal = 0; playStart = performance.now(); $('#play').textContent = '❚❚ Pause'; $('#play').className = 'playing';
    raf = requestAnimationFrame(tick);
  });
  $('#mode').addEventListener('change', function (e) { setMode(e.target.value); });
  $('#metric').addEventListener('change', function (e) { metric = e.target.value; stop(true); rebuild(); });
  window.addEventListener('resize', resize);
  if (window.ResizeObserver) new ResizeObserver(resize).observe($('#stage'));

  // ---------- boot ----------
  fetch('data.json', { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('data.json ' + r.status); return r.json(); }).then(function (d) {
    DATA = d;
    if (!d.repos || !d.repos.length) throw new Error('no repositories in data.json');
    var sel = $('#mode');
    if (d.repos.length > 1) { var o = el('option', null, 'All repositories (' + d.repos.length + ')'); o.value = 'all'; sel.appendChild(o); mode = 'all'; } else mode = d.repos[0].name;
    d.repos.forEach(function (r) { var o2 = el('option', null, r.name); o2.value = r.name; sel.appendChild(o2); });
    sel.value = mode;
    if (d.note) { $('#note').textContent = d.note; $('#note').hidden = false; }
    $('#meta').textContent = 'generated ' + d.generated.slice(0, 10) + ' from ' + d.repos.length + ' ' + (d.repos.length === 1 ? 'repository' : 'repositories');
    resize(); rebuild();
  }).catch(function (e) {
    $('#empty').hidden = false; $('#empty').textContent = 'Could not load the analysis: ' + e.message;
  });
})();
