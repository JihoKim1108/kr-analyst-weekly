/* research-ui v2 — ui.js
   Load in <head> without defer: the theme is applied before first paint, the rest runs on
   DOMContentLoaded. Everything degrades: without JS the page is fully readable (dark theme,
   open table of contents, footnote lists at paragraph ends, plain links). The theme follows the OS
   unless the reader picks light or dark. */
(function () {
  "use strict";
  var root = document.documentElement;
  var KEY = "ru-theme";
  var ORDER = ["system", "light", "dark"];
  var LABEL = { dark: "다크", light: "라이트", system: "자동" };

  function store(k, v) { try { if (v === undefined) return window.localStorage.getItem(k); window.localStorage.setItem(k, v); } catch (e) { return null; } return null; }

  // ── theme (before paint) ───────────────────────────────
  var saved = store(KEY);
  if (ORDER.indexOf(saved) >= 0) root.setAttribute("data-theme", saved);
  else if (ORDER.indexOf(root.getAttribute("data-theme")) < 0) root.setAttribute("data-theme", "system");
  root.classList.add("js");

  function syncThemeButtons() {
    var t = root.getAttribute("data-theme");
    var btns = document.querySelectorAll("[data-theme-toggle]");
    for (var i = 0; i < btns.length; i++) {
      var lab = btns[i].querySelector(".ru-theme-label");
      if (lab) lab.textContent = LABEL[t] || t; else btns[i].textContent = LABEL[t] || t;
      btns[i].setAttribute("aria-label", "화면 테마 바꾸기 (지금 " + (LABEL[t] || t) + ", 누르면 " + LABEL[ORDER[(ORDER.indexOf(t) + 1) % 3]] + ")");
    }
  }
  function cycleTheme() {
    var t = root.getAttribute("data-theme");
    var next = ORDER[(ORDER.indexOf(t) + 1) % ORDER.length];
    root.setAttribute("data-theme", next);
    store(KEY, next);
    syncThemeButtons();
  }

  // ── footnote popovers ──────────────────────────────────
  var openPop = null;
  function closePop(restoreFocus) {
    if (!openPop) return;
    openPop.pop.hidden = true;
    openPop.btn.setAttribute("aria-expanded", "false");
    if (restoreFocus) openPop.btn.focus();
    openPop = null;
  }
  function showPop(btn) {
    var pop = document.getElementById(btn.getAttribute("aria-controls"));
    if (!pop) return;
    if (openPop && openPop.btn === btn) return;
    closePop(false);
    pop.hidden = false;
    btn.setAttribute("aria-expanded", "true");
    openPop = { btn: btn, pop: pop, pinned: false };
    // keep inside the viewport
    pop.style.left = "0px";
    var r = pop.getBoundingClientRect();
    var over = r.right - (window.innerWidth - 8);
    if (over > 0) pop.style.left = (-over) + "px";
    r = pop.getBoundingClientRect();
    if (r.left < 8) pop.style.left = (parseFloat(pop.style.left) + (8 - r.left)) + "px";
  }
  function initFootnotes() {
    var btns = document.querySelectorAll(".ru-fn-btn");
    for (var i = 0; i < btns.length; i++) {
      (function (btn) {
        btn.addEventListener("click", function (e) {
          e.stopPropagation();
          // a click pins the popover; a second click on a pinned one closes it
          if (openPop && openPop.btn === btn && openPop.pinned) { closePop(false); return; }
          showPop(btn);
          if (openPop) openPop.pinned = true;
        });
        btn.addEventListener("mouseenter", function () { if (window.matchMedia("(hover: hover)").matches) showPop(btn); });
        btn.parentNode.addEventListener("mouseleave", function () { if (window.matchMedia("(hover: hover)").matches && openPop && openPop.btn === btn && !openPop.pinned) closePop(false); });
      })(btns[i]);
    }
    document.addEventListener("click", function (e) { if (openPop && !openPop.pop.contains(e.target)) closePop(false); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && openPop) closePop(true); });
  }

  // ── table of contents: collapse on mobile, highlight current section ─
  function initToc() {
    var toc = document.querySelector(".ru-toc");
    if (!toc) return;
    var wide = window.matchMedia("(min-width: 1040px)");
    function apply() { if (wide.matches) toc.setAttribute("open", ""); }
    apply();
    if (!wide.matches) toc.removeAttribute("open");
    if (wide.addEventListener) wide.addEventListener("change", apply);
    toc.addEventListener("click", function (e) {
      if (e.target.tagName === "A" && !wide.matches) toc.removeAttribute("open");
    });
    if (wide.matches) {
      var summary = toc.querySelector("summary");
      if (summary) summary.addEventListener("click", function (e) { if (wide.matches) e.preventDefault(); });
    }
    var links = toc.querySelectorAll("a[href^='#']");
    if (!("IntersectionObserver" in window) || !links.length) return;
    var byId = {};
    for (var i = 0; i < links.length; i++) byId[links[i].getAttribute("href").slice(1)] = links[i];
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        var a = byId[en.target.id];
        if (!a) return;
        for (var j = 0; j < links.length; j++) links[j].removeAttribute("aria-current");
        a.setAttribute("aria-current", "true");
      });
    }, { rootMargin: "-20% 0px -70% 0px" });
    Object.keys(byId).forEach(function (id) { var el = document.getElementById(id); if (el) io.observe(el); });
  }

  // ── in-page section nav: highlight the section in view ─
  function initSubnav() {
    var nav = document.querySelector(".ru-subnav");
    if (!nav || !("IntersectionObserver" in window)) return;
    var links = nav.querySelectorAll("a[href^='#']");
    var ol = nav.querySelector("ol");
    if (ol) {
      var more = function () { if (ol.scrollWidth - ol.clientWidth - ol.scrollLeft > 8) ol.setAttribute("data-more", ""); else ol.removeAttribute("data-more"); };
      more(); ol.addEventListener("scroll", more, { passive: true }); window.addEventListener("resize", more);
    }
    var byId = {};
    for (var i = 0; i < links.length; i++) byId[links[i].getAttribute("href").slice(1)] = links[i];
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) {
        if (!en.isIntersecting) return;
        var a = byId[en.target.id];
        if (!a) return;
        for (var j = 0; j < links.length; j++) links[j].removeAttribute("aria-current");
        a.setAttribute("aria-current", "true");
        var list = a.closest("ol");
        if (list && list.scrollWidth > list.clientWidth) list.scrollLeft = a.offsetLeft - list.clientWidth / 2 + a.offsetWidth / 2;
      });
    }, { rootMargin: "-30% 0px -60% 0px" });
    Object.keys(byId).forEach(function (id) { var el = document.getElementById(id); if (el) io.observe(el); });
  }

  // ── 이동 바: 지금 탭을 보이게 하고, 목차 버튼에 읽고 있는 곳의 이름을 적는다 ─
  function initBar() {
    var bar = document.querySelector(".ru-bar");
    if (!bar) return;
    var tabs = bar.querySelector(".ru-tabs"), jump = bar.querySelector(".ru-jump");
    if (tabs) {
      var more = function () { if (tabs.scrollWidth - tabs.clientWidth - tabs.scrollLeft > 8) tabs.setAttribute("data-more", ""); else tabs.removeAttribute("data-more"); };
      var cur = tabs.querySelector("[aria-current]");
      if (cur && tabs.scrollWidth > tabs.clientWidth) tabs.scrollLeft = cur.offsetLeft - tabs.offsetLeft - (tabs.clientWidth - cur.offsetWidth) / 2;
      more(); tabs.addEventListener("scroll", more, { passive: true }); window.addEventListener("resize", more);
    }
    if (!jump) return;
    var now = jump.querySelector(".ru-jump-now"), sum = jump.querySelector("summary");
    var items = Array.prototype.map.call(jump.querySelectorAll("a[href^='#']"), function (a) { return { a: a, el: document.getElementById(a.getAttribute("href").slice(1)) }; })
      .filter(function (x) { return x.el; });
    var last = null, wait = false;
    function mark() {
      wait = false;
      var line = bar.getBoundingClientRect().bottom + 40, hit = null;
      items.forEach(function (x) { if (x.el.getClientRects().length && x.el.getBoundingClientRect().top <= line) hit = x; });
      if (hit && window.innerHeight + window.scrollY >= root.scrollHeight - 4) hit = items[items.length - 1];
      if (hit === last && now.textContent) return;
      last = hit;
      items.forEach(function (x) { if (x === hit) x.a.setAttribute("aria-current", "true"); else x.a.removeAttribute("aria-current"); });
      now.textContent = hit ? hit.a.textContent : "목차";
      sum.setAttribute("aria-label", hit ? "목차, 지금 " + hit.a.textContent : "목차");
    }
    mark();
    window.addEventListener("scroll", function () { if (!wait) { wait = true; window.requestAnimationFrame(mark); } }, { passive: true });
    window.addEventListener("resize", mark);
    jump.addEventListener("click", function (e) { if (e.target.closest && e.target.closest("ol a")) jump.removeAttribute("open"); });
    document.addEventListener("click", function (e) { if (jump.open && !jump.contains(e.target)) jump.removeAttribute("open"); });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && jump.open) { jump.removeAttribute("open"); sum.focus(); } });
  }

  // ── header: hairline once the page scrolls ─────────────
  function initHeader() {
    var hd = document.querySelector(".ru-site");
    if (!hd) return;
    function on() { if (window.scrollY > 4) hd.setAttribute("data-scrolled", ""); else hd.removeAttribute("data-scrolled"); }
    on();
    window.addEventListener("scroll", on, { passive: true });
  }

  // ── long tables: show the first n rows and a "show all" button ─
  function moreRows(table, n, label, exact) {
    if (!table || !table.tBodies.length) return;
    var all = Array.prototype.slice.call(table.tBodies[0].rows), mid = all.filter(function (r) { return r.classList.contains("ru-mid"); });
    var opt = exact && !!table.querySelector("td.ru-opt");     // 휴대폰에서 뺀 열이 있으면 행이 적어도 펼치기 단추를 둔다
    var rows = mid.length && exact ? mid : all.slice(n);
    if (all.length <= n + (exact ? 0 : 2) && !mid.length) rows = [];
    if (!rows.length && !opt) return;
    function set(open) {
      rows.forEach(function (r) { if (open) r.removeAttribute("data-more-hidden"); else r.setAttribute("data-more-hidden", ""); });
      if (open) table.setAttribute("data-all", ""); else table.removeAttribute("data-all");
    }
    set(false);
    var wrap = table.closest(".ru-table-wrap") || table;
    var box = document.createElement("div");
    box.className = "ru-more";
    var btn = document.createElement("button");
    btn.type = "button"; btn.className = "ru-btn";
    var text = (rows.length ? (label || "전체 보기") + " (" + all.length + ")" : "모든 항목 보기");
    btn.textContent = text;
    btn.setAttribute("aria-expanded", "false");
    btn.addEventListener("click", function () {
      var open = btn.getAttribute("aria-expanded") === "true";
      set(!open);
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      btn.textContent = open ? text : "접기";
      if (open) wrap.scrollIntoView({ block: "nearest" });
    });
    box.appendChild(btn);
    wrap.parentNode.insertBefore(box, wrap.nextSibling);
  }

  // 휴대폰에서만 위 n행을 보인다. <table data-phone-rows="5" data-more-label="…">
  function phoneRows(table, n, label) {
    if (table && window.matchMedia("(max-width: 640px)").matches) moreRows(table, n || 5, label, true);
  }
  function initPhoneRows() {
    var t = document.querySelectorAll("table[data-phone-rows]");
    for (var i = 0; i < t.length; i++) phoneRows(t[i], parseInt(t[i].getAttribute("data-phone-rows"), 10), t[i].getAttribute("data-more-label"));
  }

  // ── <details data-open-wide>: 넓은 화면에서는 펼쳐 둔다 ─
  function openWide(scope) {
    if (!window.matchMedia("(min-width: 900px)").matches) return;
    var d = (scope || document).querySelectorAll("details[data-open-wide]");
    for (var i = 0; i < d.length; i++) d[i].open = true;
  }

  // ── 접힌 내용으로 가는 링크: 감싼 details를 먼저 연다 ───
  function openTarget() {
    var id = decodeURIComponent((window.location.hash || "").slice(1));
    var el = id && document.getElementById(id);
    if (!el) return;
    var opened = false;
    for (var d = el.tagName === "DETAILS" ? el : el.parentElement; d; d = d.parentElement) if (d.tagName === "DETAILS" && !d.open) { d.open = true; opened = true; }
    var row = el.closest && el.closest("tr[data-more-hidden]");
    if (row) { row.removeAttribute("data-more-hidden"); opened = true; }
    if (opened) el.scrollIntoView();
  }

  // ── 인쇄: 접힌 내용을 모두 펼치고, 끝나면 되돌린다 ──────
  function initPrint() {
    var shut = [];
    window.addEventListener("beforeprint", function () {
      shut = Array.prototype.filter.call(document.querySelectorAll("details"), function (d) { return !d.open; });
      shut.forEach(function (d) { d.open = true; });
    });
    window.addEventListener("afterprint", function () { shut.forEach(function (d) { d.open = false; }); shut = []; });
  }

  // ── copy summary & share link ──────────────────────────
  function status(btn, msg) {
    var s = document.getElementById(btn.getAttribute("data-status") || "") || btn.parentNode.querySelector(".ru-status");
    if (s) { s.textContent = msg; window.setTimeout(function () { s.textContent = ""; }, 3000); }
  }
  function copyText(text, btn, okMsg) {
    function fallback() {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      var ok = false; try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      status(btn, ok ? okMsg : "복사하지 못했습니다. 직접 선택해 복사하세요.");
    }
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(function () { status(btn, okMsg); }, fallback);
    } else { fallback(); }
  }
  function initActions() {
    var c = document.querySelectorAll("[data-copy-target]");
    for (var i = 0; i < c.length; i++) {
      c[i].addEventListener("click", function () {
        var src = document.getElementById(this.getAttribute("data-copy-target"));
        if (src) copyText((src.value || src.textContent || "").trim(), this, "요약을 복사했습니다.");
      });
    }
    var s = document.querySelectorAll("[data-share]");
    for (var k = 0; k < s.length; k++) {
      s[k].addEventListener("click", function () {
        var btn = this, url = btn.getAttribute("data-share") || window.location.href.split("#")[0];
        var mobile = window.matchMedia("(pointer: coarse)").matches;
        if (navigator.share && mobile) {
          navigator.share({ title: document.title, url: url }).catch(function () { /* user closed */ });
        } else { copyText(url, btn, "링크를 복사했습니다."); }
      });
    }
  }

  // ── hub: latest-run cards with an error state ──────────
  function initLatest() {
    var cards = document.querySelectorAll("[data-latest-src]");
    for (var i = 0; i < cards.length; i++) {
      (function (card) {
        var title = card.querySelector(".ru-latest-title");
        var meta = card.querySelector(".ru-latest-meta");
        var sum = card.querySelector(".ru-latest-summary");
        var link = card.querySelector(".ru-latest-link");
        card.setAttribute("data-state", "loading");
        var done = false;
        function fail(reason) {
          if (done) return; done = true;
          card.setAttribute("data-state", "error");
          title.textContent = "최신 회차 정보를 불러오지 못했습니다";
          if (meta) meta.textContent = reason;
          if (sum) sum.textContent = "아래 링크로 보고서를 직접 열 수 있습니다.";
        }
        var timer = window.setTimeout(function () { fail("응답 지연(8초)"); }, 8000);
        if (!window.fetch) { window.clearTimeout(timer); fail("브라우저가 불러오기를 지원하지 않음"); return; }
        window.fetch(card.getAttribute("data-latest-src"), { cache: "no-cache" }).then(function (r) {
          if (!r.ok) throw new Error("HTTP " + r.status);
          return r.json();
        }).then(function (d) {
          if (done) return; done = true; window.clearTimeout(timer);
          if (!d || !d.title || !d.url) throw new Error("형식 오류");
          title.textContent = d.title;
          if (meta) meta.textContent = [d.label, d.date].filter(Boolean).join(" · ");
          if (sum) sum.textContent = d.summary || "";
          if (link) link.setAttribute("href", d.url);
          card.setAttribute("data-state", "ok");
        }).catch(function (e) { window.clearTimeout(timer); done = false; fail("불러오기 실패: " + (e && e.message ? e.message : "네트워크 오류")); });
      })(cards[i]);
    }
  }

  function init() {
    var tb = document.querySelectorAll("[data-theme-toggle]");
    for (var i = 0; i < tb.length; i++) tb[i].addEventListener("click", cycleTheme);
    syncThemeButtons();
    initFootnotes();
    initToc();
    initActions();
    initLatest();
    initSubnav();
    initBar();
    initHeader();
    initPhoneRows();
    openWide();
    initPrint();
    openTarget();
    window.addEventListener("hashchange", openTarget);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  window.ResearchUI = { cycleTheme: cycleTheme, closePop: closePop, moreRows: moreRows, phoneRows: phoneRows, openWide: openWide };
})();
