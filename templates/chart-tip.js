/* 정적 SVG 차트 툴팁: 커서·터치·키보드(←/→)로 가장 가까운 시점의 값과 날짜를 보여 준다.
   데이터는 svg[data-tips]에 코드가 넣은 포맷된 값뿐이며, JS가 없으면 숨김 표(.ru-sr)와 끝점 라벨이 같은 정보를 준다. */
(function () {
  function setup(svg) {
    var tips; try { tips = JSON.parse(svg.getAttribute('data-tips')); } catch (e) { return; }
    if (!tips || !tips.length) return;
    var fig = svg.closest('figure'), line = svg.querySelector('.tip-line'), idx = -1;
    var box = document.createElement('div');
    box.className = 'ru-tip'; box.setAttribute('role', 'status'); box.setAttribute('aria-live', 'polite'); box.hidden = true;
    fig.style.position = 'relative'; fig.appendChild(box);
    function toView(clientX) {
      var m = svg.getScreenCTM(); if (!m) return null;
      var pt = svg.createSVGPoint(); pt.x = clientX; pt.y = 0; return pt.matrixTransform(m.inverse()).x;
    }
    function nearest(x) {
      var best = 0, bd = Infinity;
      for (var i = 0; i < tips.length; i++) { var d = Math.abs(tips[i].x - x); if (d < bd) { bd = d; best = i; } }
      return best;
    }
    function show(i) {
      idx = i; var t = tips[i];
      box.textContent = '';
      var h = document.createElement('strong'); h.textContent = t.t; box.appendChild(h);
      t.r.forEach(function (row) {
        var p = document.createElement('span'); p.className = 'ru-tip-row';
        var k = document.createElement('span'); k.textContent = row[0];
        var v = document.createElement('b'); v.textContent = row[1];
        p.appendChild(k); p.appendChild(v); box.appendChild(p);
      });
      box.hidden = false;
      if (line) { line.setAttribute('x1', t.x); line.setAttribute('x2', t.x); line.setAttribute('visibility', 'visible'); }
      var sr = svg.getBoundingClientRect(), fr = fig.getBoundingClientRect();
      var vb = svg.viewBox.baseVal, px = sr.left - fr.left + (t.x - vb.x) / vb.width * sr.width;
      var left = px + 12; if (left + box.offsetWidth > fig.clientWidth) left = px - box.offsetWidth - 12;
      box.style.left = Math.max(0, left) + 'px';
      box.style.top = (sr.top - fr.top + 8) + 'px';
    }
    function hide() { box.hidden = true; idx = -1; if (line) line.setAttribute('visibility', 'hidden'); }
    svg.addEventListener('pointermove', function (e) { var x = toView(e.clientX); if (x != null) show(nearest(x)); });
    svg.addEventListener('pointerdown', function (e) { var x = toView(e.clientX); if (x != null) show(nearest(x)); });
    svg.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse') hide(); });
    svg.addEventListener('focus', function () { show(idx < 0 ? tips.length - 1 : idx); });
    svg.addEventListener('blur', hide);
    svg.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
        e.preventDefault();
        show(Math.min(tips.length - 1, Math.max(0, (idx < 0 ? tips.length - 1 : idx) + (e.key === 'ArrowRight' ? 1 : -1))));
      } else if (e.key === 'Escape') { hide(); }
    });
    document.addEventListener('pointerdown', function (e) { if (!fig.contains(e.target)) hide(); });
  }
  function init() { document.querySelectorAll('svg.ru-tipchart[data-tips]').forEach(setup); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
