/* research-ui v2.3 — 경제지표 비교 차트. 한국·미국이 같은 파일을 쓴다.
   자료: <script type="application/json" id="xp-data">. 화면: #xp(비교 화면) 또는 [data-xp="묶음 id"](보고서 안의 작은 차트).
   단위가 다른 지표는 축을 겹치지 않고 위아래 칸으로 나눠 같은 날짜에 맞춘다. */
(function () {
  "use strict";
  var DAY = 86400000, src = document.getElementById("xp-data");
  if (!src) return;
  var E = JSON.parse(src.textContent), BY = {}, MINUS = "−";
  function axisOf(name, n) {
    var g = E.grids[name], out = [], i;
    for (i = 0; i < n; i++) out.push(g.week ? Date.parse(g.week) + i * 7 * DAY : Date.UTC(+g.month.slice(0, 4), +g.month.slice(5, 7) + i, 0));
    return out;
  }
  E.series.forEach(function (s) {
    var t = axisOf(s.x, s.v.length), p = [];
    s.v.forEach(function (v, i) { if (v != null) p.push([t[i], v]); });
    s.p = p; BY[s.id] = s;
  });
  var has = function (id) { return BY[id] && BY[id].p.length > 1; };
  var esc = function (x) { return String(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;"); };
  function num(v, d, sign) {
    var a = Math.abs(v).toLocaleString("ko-KR", { minimumFractionDigits: d, maximumFractionDigits: d }), z = !/[1-9]/.test(a);
    return (v < 0 && !z ? MINUS : sign && v > 0 && !z ? "+" : "") + a;
  }
  function unit(u) { return !u ? "" : /^[%]/.test(u) || u === "배" || u === "원" ? u : " " + u; }
  function val(s, v) { return v == null ? "—" : (s.u === "달러" ? "$" + num(v, s.d) : num(v, s.d) + unit(s.u)); }
  function when(s, t) { var d = new Date(t); return d.getUTCFullYear() + "." + String(d.getUTCMonth() + 1).padStart(2, "0") + (s && s.x === "w" ? "." + String(d.getUTCDate()).padStart(2, "0") : ""); }
  /* t 이전의 마지막 값. 너무 오래된 값은 쓰지 않는다. */
  function at(s, t, slack) {
    var p = s.p, lo = 0, hi = p.length - 1, k = -1;
    while (lo <= hi) { var m = (lo + hi) >> 1; if (p[m][0] <= t) { k = m; lo = m + 1; } else hi = m - 1; }
    return k < 0 || (slack && t - p[k][0] > slack * DAY) ? null : p[k];
  }
  /* t에 가장 가까운 값(45일 안) */
  function near(s, t) { var b = null; s.p.forEach(function (q) { if (!b || Math.abs(q[0] - t) < Math.abs(b[0] - t)) b = q; }); return b && Math.abs(b[0] - t) <= 45 * DAY ? b : null; }
  function back(t, months) { var d = new Date(t); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() - months, Math.min(d.getUTCDate(), 28)) + (d.getUTCDate() > 28 ? 3 * DAY : 0); }
  function stats(s) {
    var L = s.p[s.p.length - 1], t10 = back(L[0], 120), w = s.p.filter(function (q) { return q[0] >= t10; }).map(function (q) { return q[1]; });
    var chg = function (m) {
      var b = near(s, back(L[0], m)); if (!b) return null;
      return s.k === "pct" ? { v: (L[1] / b[1] - 1) * 100, u: "%", d: 1 } : { v: L[1] - b[1], u: s.u === "%" ? "%p" : s.u, d: s.d };
    };
    var lo = Math.min.apply(null, w), hi = Math.max.apply(null, w), below = w.filter(function (x) { return x <= L[1]; }).length / w.length * 100;
    return { last: L, m3: chg(3), y1: chg(12), lo: lo, hi: hi, pos: hi > lo ? (L[1] - lo) / (hi - lo) * 100 : 50, pct: below, days: (L[0] - s.p[0][0]) / DAY, years: Math.max(1, Math.round((L[0] - s.p.find(function (q) { return q[0] >= t10; })[0]) / DAY / 365)) };
  }
  function chgText(c) { return c == null ? "—" : num(c.v, c.d, true) + unit(c.u); }
  function rank(st) { if (st.days < 900) return "—"; var up = st.pct >= 50, r = Math.max(1, Math.round(up ? 100 - st.pct : st.pct)); return st.years + "년 중 " + (up ? "상위 " : "하위 ") + r + "%"; }
  function step(range, n) { var raw = range / n, p = Math.pow(10, Math.floor(Math.log10(raw))), m = raw / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p; }

  /* ── 차트 하나 ── */
  function Chart(box, opts) {
    var svg = box.querySelector("svg"), cur = null, G = null, panels = [], years = opts.years, self = {};
    var end = Math.max.apply(null, E.series.filter(function (s) { return s.p.length; }).map(function (s) { return s.p[s.p.length - 1][0]; }));
    function draw() {
      var W = svg.clientWidth; if (!W || !panels.length) return;
      var sm = W < 560, ids = [].concat.apply([], panels.map(function (p) { return p.ids; }));
      var t1 = Math.max.apply(null, ids.map(function (i) { var p = BY[i].p; return p[p.length - 1][0]; }));
      var first = Math.min.apply(null, ids.map(function (i) { return BY[i].p[0][0]; })), t0 = years ? Math.max(first, back(t1, years * 12)) : first;
      var R = sm ? 54 : 66, L = 0, head = sm ? 44 : 30, gap = 18, ph = opts.h || (panels.length > 2 ? 150 : panels.length > 1 ? 196 : 320), y = 0, o = "", tags = "";
      var X = function (t) { return L + (t - t0) / (t1 - t0) * (W - L - R); }, H = panels.length * (head + ph + gap) + 14;
      svg.setAttribute("viewBox", "0 0 " + W + " " + H); svg.style.height = H + "px";
      var c = 0, shaded = false;
      panels.forEach(function (p, k) {
        var top = y + head, bot = top + ph, all = [];
        p.ids.forEach(function (id) { BY[id].p.forEach(function (q) { if (q[0] >= t0 && q[0] <= t1) all.push(q[1]); }); });
        if (!all.length) all = [0, 1];
        if (p.ref != null) all.push(p.ref);
        var lo = Math.min.apply(null, all), hi = Math.max.apply(null, all); if (hi === lo) { hi += 1; lo -= 1; }
        var st = step(hi - lo, sm ? 4 : 6), pad = (hi - lo) * .05; lo = Math.floor((lo - pad) / st) * st; hi = Math.ceil((hi + pad) / st) * st;
        var ax = [], Y = function (v) { return top + ph * (1 - (v - lo) / (hi - lo)); }, dg = st >= 1 && st % 1 === 0 ? 0 : st >= .1 && Math.abs(st * 10 % 1) < 1e-9 ? 1 : 2;
        (E.recess || []).forEach(function (r) { var a = Math.max(Date.parse(r[0]), t0), b = Math.min(Date.parse(r[1]), t1); if (b > a) shaded = true, o += '<rect class="xp-rec" x="' + X(a).toFixed(1) + '" y="' + top + '" width="' + (X(b) - X(a)).toFixed(1) + '" height="' + ph + '"/>'; });
        for (var v = lo; v <= hi + st / 1e6; v += st) { var z = Math.abs(v) < st / 1e6; o += '<line class="' + (z ? "xp-zero" : "xp-grid") + '" x1="0" x2="' + (W - R) + '" y1="' + Y(v).toFixed(1) + '" y2="' + Y(v).toFixed(1) + '"/>'; ax.push([Y(v), num(z ? 0 : v, dg)]); }
        if (p.ref != null) o += '<line class="xp-ref" x1="0" x2="' + (W - R) + '" y1="' + Y(p.ref).toFixed(1) + '" y2="' + Y(p.ref).toFixed(1) + '"/><text x="4" y="' + (Y(p.ref) - 5).toFixed(1) + '">' + esc(p.ref_label || "") + "</text>";
        var lx = 0, ly = y + 15, hd = '<text class="xp-pt" x="0" y="' + ly + '">' + esc(p.title) + "</text>"; lx = sm ? 0 : textW(p.title) + 28; if (sm) ly += 18;
        var ends = [];
        p.ids.forEach(function (id) {
          var s = BY[id], cl = "xp-c" + (++c), d = "", prev = null, lim = s.f === "분기" ? 130 : s.x === "w" ? 40 : 70;
          s.p.forEach(function (q) { if (q[0] < t0 || q[0] > t1) return; d += (prev == null || q[0] - prev > lim * DAY ? "M" : "L") + X(q[0]).toFixed(1) + "," + Y(q[1]).toFixed(1); prev = q[0]; });
          o += '<path class="xp-line ' + cl + '" d="' + d + '"/>';
          var q = cur == null ? s.p[s.p.length - 1] : at(s, cur, lim), label = s.n + " ", vt = q ? val(s, q[1]) : "—";
          if (q && q[0] >= t0) o += '<circle class="xp-dot ' + cl + '" cx="' + X(q[0]).toFixed(1) + '" cy="' + Y(q[1]).toFixed(1) + '" r="4"/>';
          hd += '<g class="' + cl + '"><rect class="xp-key" x="' + lx + '" y="' + (ly - 5) + '" width="12" height="3" rx="1.5"/><text x="' + (lx + 17) + '" y="' + ly + '">' + esc(label) + '<tspan class="xp-v">' + esc(vt) + "</tspan></text></g>";
          lx += 17 + textW(label + vt) + 18;
          ends.push({ y: Y(s.p[s.p.length - 1][1]), cl: cl, t: num(s.p[s.p.length - 1][1], s.d) });
        });
        if (cur == null) { ends.sort(function (a, b) { return a.y - b.y; }); ends.forEach(function (e, i) { if (i) e.y = Math.max(e.y, ends[i - 1].y + 21); tags += '<g class="' + e.cl + '"><rect class="xp-tag" x="' + (W - R + 3) + '" y="' + (e.y - 10).toFixed(1) + '" width="' + (R - 3) + '" height="20" rx="4"/><rect class="xp-key" x="' + (W - R + 3) + '" y="' + (e.y - 10).toFixed(1) + '" width="3" height="20"/><text class="xp-v" x="' + (W - R + 11) + '" y="' + (e.y + 4).toFixed(1) + '">' + e.t + "</text></g>"; }); }
        ax.forEach(function (a) { if (cur != null || !ends.some(function (e) { return Math.abs(e.y - a[0]) < 15; })) o += '<text x="' + (W - R + 8) + '" y="' + (a[0] + 4).toFixed(1) + '">' + a[1] + "</text>"; });
        o += hd; y = bot + gap;
      });
      var span = (t1 - t0) / DAY / 365, d0 = new Date(t0), yr = d0.getUTCFullYear(), a, x, by = span > 14 ? (sm ? 5 : 2) : span > 7 ? (sm ? 3 : 1) : 1;
      if (span > 2.2) { for (a = yr + 1; Date.UTC(a, 0, 1) <= t1; a++) if (a % by === 0) { x = X(Date.UTC(a, 0, 1)); if (x > 14 && x < W - R + 10) o += '<text x="' + x.toFixed(1) + '" y="' + (H - 6) + '" text-anchor="middle">' + a + "</text>"; } }
      else for (a = 0; a < 40; a++) { var m = Date.UTC(yr, a, 1), mm = new Date(m); if (m > t1) break; if (m < t0 || mm.getUTCMonth() % 3) continue; x = X(m); if (x > 20 && x < W - R + 10) o += '<text x="' + x.toFixed(1) + '" y="' + (H - 6) + '" text-anchor="middle">' + String(mm.getUTCFullYear()).slice(2) + "." + String(mm.getUTCMonth() + 1).padStart(2, "0") + "</text>"; }
      if (cur != null) { x = X(cur); o += '<line class="xp-cur" x1="' + x.toFixed(1) + '" x2="' + x.toFixed(1) + '" y1="' + head + '" y2="' + (H - 22) + '"/><g><rect class="xp-date" x="' + Math.max(0, Math.min(W - 84, x - 42)).toFixed(1) + '" y="' + (H - 19) + '" width="84" height="19" rx="4"/><text class="xp-dt" text-anchor="middle" x="' + Math.max(42, Math.min(W - 42, x)).toFixed(1) + '" y="' + (H - 5) + '">' + when({ x: "w" }, cur) + "</text></g>"; }
      svg.innerHTML = o + tags; if (opts.cap) opts.cap.hidden = !shaded; G = { X: X, t0: t0, t1: t1, w: W - R };
    }
    var ctx = document.createElement("canvas").getContext("2d");
    function textW(s) { ctx.font = "600 13px Pretendard, sans-serif"; return ctx.measureText(s).width; }
    function move(e) { if (!G) return; var r = svg.getBoundingClientRect(), k = Math.max(0, Math.min(1, (e.clientX - r.left) / G.w)); cur = snap(G.t0 + k * (G.t1 - G.t0)); draw(); }
    /* 세로선은 실제로 값이 있는 날짜에만 선다 */
    function snap(t) { var p = BY[panels[0].ids[0]].p, i = 0; while (i < p.length - 1 && Math.abs(p[i + 1][0] - t) <= Math.abs(p[i][0] - t)) i++; return Math.max(G.t0, Math.min(G.t1, p[i][0])); }
    svg.addEventListener("pointermove", move); svg.addEventListener("pointerdown", move);
    svg.addEventListener("pointerleave", function () { cur = null; draw(); });
    svg.setAttribute("tabindex", "0");
    svg.addEventListener("keydown", function (e) { if (!G || !/^Arrow(Left|Right)$/.test(e.key)) return; e.preventDefault(); cur = Math.max(G.t0, Math.min(G.t1, (cur == null ? G.t1 : cur) + (e.key === "ArrowLeft" ? -1 : 1) * (G.t1 - G.t0) / 60)); draw(); });
    svg.addEventListener("blur", function () { cur = null; draw(); });
    self.show = function (ps, yy, label) { panels = ps; years = yy; cur = null; svg.setAttribute("aria-label", label + ". 좌우 화살표로 날짜를 옮긴다"); draw(); };
    if (window.ResizeObserver) new ResizeObserver(draw).observe(box); else window.addEventListener("resize", draw);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(draw);
    return self;
  }
  function panelsOf(set) { return set.panels.map(function (p) { return { title: p.title, ids: p.ids.filter(has), ref: p.ref, ref_label: p.ref_label }; }).filter(function (p) { return p.ids.length; }); }
  function setOf(id) { return E.sets.filter(function (s) { return s.id === id; })[0]; }

  /* ── 보고서 안의 작은 차트 ── */
  Array.prototype.forEach.call(document.querySelectorAll("[data-xp]"), function (f) {
    var s = setOf(f.getAttribute("data-xp")), ps = s ? panelsOf(s) : [];
    if (!ps.length) { f.hidden = true; return; }
    Chart(f, { h: +f.getAttribute("data-h") || 150 }).show(ps, +f.getAttribute("data-years") || 3, s.name);
  });

  /* ── 비교 화면 ── */
  var root = document.getElementById("xp");
  if (!root) return;
  var $ = function (q) { return root.querySelector(q); }, sets = E.sets.filter(function (s) { return panelsOf(s).length; }), chart = Chart($(".xp-fig"), { cap: $(".xp-cap") });
  var ask = (new URLSearchParams(location.search).get("s") || "").split(",").filter(has).slice(0, 3), want = new URLSearchParams(location.search).get("set");
  var st = { set: ask.length ? null : (setOf(want) || sets[0]).id, pick: ask, years: 5 };
  function current() {
    if (st.set) return panelsOf(setOf(st.set));
    var out = [];
    st.pick.forEach(function (id) { var s = BY[id], p = out.filter(function (q) { return q.u === s.u + s.k; })[0]; if (p) p.ids.push(id); else out.push({ u: s.u + s.k, title: s.u || "지수", ids: [id] }); });
    return out;
  }
  $(".xp-sets").innerHTML = sets.map(function (s) { return '<button type="button" data-set="' + s.id + '">' + esc(s.name) + "</button>"; }).join("");
  $(".xp-range").innerHTML = [[1, "1년"], [3, "3년"], [5, "5년"], [10, "10년"], [0, "전체"]].map(function (r) { return '<button type="button" data-y="' + r[0] + '">' + r[1] + "</button>"; }).join("");
  function posBar(x) { return '<span class="xp-pos" aria-hidden="true"><i style="left:' + x.pos.toFixed(0) + '%"></i></span>'; }
  function row(id, k) { var s = BY[id], x = stats(s); return '<tr><th scope="row"><i class="xp-sw xp-c' + k + '"></i>' + esc(s.n) + "<small>" + when(s, x.last[0]) + " · " + esc(s.src) + '</small></th><td class="num"><b>' + val(s, x.last[1]) + '</b></td><td class="num">' + chgText(x.m3) + '</td><td class="num">' + chgText(x.y1) + '</td><td class="xp-pc">' + posBar(x) + "<small>" + rank(x) + "</small></td></tr>"; }
  function spark(s) { var L = s.p[s.p.length - 1][0], t0 = back(L, 60), p = s.p.filter(function (q) { return q[0] >= t0; }), v = p.map(function (q) { return q[1]; }), lo = Math.min.apply(null, v), hi = Math.max.apply(null, v); return '<svg viewBox="0 0 100 24" preserveAspectRatio="none" aria-hidden="true"><polyline vector-effect="non-scaling-stroke" points="' + p.map(function (q) { return ((q[0] - t0) / (L - t0) * 100).toFixed(1) + "," + (22 - (q[1] - lo) / ((hi - lo) || 1) * 20).toFixed(1); }).join(" ") + '"/></svg>'; }
  var all = document.getElementById("xp-all");
  if (all) all.innerHTML = '<thead><tr><th scope="col">지표</th><th scope="col" class="num">최신</th><th scope="col" class="num xp-o">3개월 변화</th><th scope="col" class="num">1년 변화</th><th scope="col" class="xp-o">10년 중 위치</th><th scope="col" class="xp-o">5년 흐름</th></tr></thead>' + E.groups.map(function (g, k) {
    var rs = E.series.filter(function (s) { return s.g === k && has(s.id); });
    return rs.length ? '<tbody><tr class="xp-gr"><th colspan="6" scope="colgroup">' + esc(g) + "</th></tr>" + rs.map(function (s) { var x = stats(s); return '<tr><th scope="row"><button type="button" data-id="' + s.id + '" aria-pressed="false">' + esc(s.n) + "</button><small>" + when(s, x.last[0]) + '</small></th><td class="num"><b>' + val(s, x.last[1]) + '</b></td><td class="num xp-o">' + chgText(x.m3) + '</td><td class="num">' + chgText(x.y1) + '</td><td class="xp-pc xp-o">' + posBar(x) + '</td><td class="xp-sp xp-o">' + spark(s) + "</td></tr>"; }).join("") + "</tbody>" : "";
  }).join("");
  function up() {
    var ps = current(), s = st.set && setOf(st.set), k = 0, name = s ? s.name : st.pick.map(function (i) { return BY[i].n; }).join(", ");
    $(".xp-name").textContent = name; $(".xp-why").textContent = s ? s.why : "아래 표에서 지표를 누르면 넣거나 뺄 수 있습니다. 세 개까지 됩니다.";
    root.querySelectorAll("[data-set]").forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-set") === st.set); });
    root.querySelectorAll("[data-y]").forEach(function (b) { b.setAttribute("aria-pressed", +b.getAttribute("data-y") === st.years); });
    if (all) all.querySelectorAll("[data-id]").forEach(function (b) { b.setAttribute("aria-pressed", ps.some(function (p) { return p.ids.indexOf(b.getAttribute("data-id")) >= 0; })); });
    $(".xp-stat tbody").innerHTML = ps.map(function (p) { return p.ids.map(function (id) { return row(id, ++k); }).join(""); }).join("");
    chart.show(ps, st.years, name);
    try { history.replaceState(null, "", (st.set ? (st.set === sets[0].id ? location.pathname : "?set=" + st.set) : "?s=" + st.pick.join(",")) + location.hash); } catch (e) { /* 미리보기 */ }
  }
  root.addEventListener("click", function (e) { var b = e.target.closest("button"); if (!b) return; if (b.hasAttribute("data-set")) { st.set = b.getAttribute("data-set"); st.pick = []; } else if (b.hasAttribute("data-y")) st.years = +b.getAttribute("data-y"); up(); });
  if (all) all.addEventListener("click", function (e) {
    var b = e.target.closest("[data-id]"); if (!b) return;
    var id = b.getAttribute("data-id"), k = st.pick.indexOf(id), from = st.set; st.set = null;
    if (from) st.pick = [id]; else if (k >= 0) { if (st.pick.length > 1) st.pick.splice(k, 1); } else { if (st.pick.length > 2) st.pick.shift(); st.pick.push(id); }
    up(); if (from) root.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  });
  up();
})();
