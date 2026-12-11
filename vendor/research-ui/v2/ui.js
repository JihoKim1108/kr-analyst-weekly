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

  // ── header: hairline once the page scrolls ─────────────
  function initHeader() {
    var hd = document.querySelector(".ru-site");
    if (!hd) return;
    function on() { if (window.scrollY > 4) hd.setAttribute("data-scrolled", ""); else hd.removeAttribute("data-scrolled"); }
    on();
    window.addEventListener("scroll", on, { passive: true });
  }

  // ── long tables: show the first n rows and a "show all" button ─
  function moreRows(table, n, label) {
    if (!table || !table.tBodies.length) return;
    var rows = table.tBodies[0].rows;
    if (rows.length <= n + 2) return;
    for (var i = n; i < rows.length; i++) rows[i].setAttribute("data-more-hidden", "");
    var wrap = table.closest(".ru-table-wrap") || table;
    var box = document.createElement("div");
    box.className = "ru-more";
    var btn = document.createElement("button");
    btn.type = "button"; btn.className = "ru-btn";
    var all = (label || "전체 보기") + " (" + rows.length + ")";
    btn.textContent = all;
    btn.setAttribute("aria-expanded", "false");
    btn.addEventListener("click", function () {
      var open = btn.getAttribute("aria-expanded") === "true";
      for (var k = n; k < rows.length; k++) { if (open) rows[k].setAttribute("data-more-hidden", ""); else rows[k].removeAttribute("data-more-hidden"); }
      btn.setAttribute("aria-expanded", open ? "false" : "true");
      btn.textContent = open ? all : "접기";
      if (open) wrap.scrollIntoView({ block: "nearest" });
    });
    box.appendChild(btn);
    wrap.parentNode.insertBefore(box, wrap.nextSibling);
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
    initHeader();
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
  window.ResearchUI = { cycleTheme: cycleTheme, closePop: closePop, moreRows: moreRows };
})();
