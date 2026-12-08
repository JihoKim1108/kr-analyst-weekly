/* 섹터 히트맵 보기 전환(코스피 대비 ↔ 기간 수익률). JS가 없으면 버튼을 숨긴 채 코스피 대비 보기로 남는다. */
(function () {
  "use strict";
  document.querySelectorAll(".kr-heatbox").forEach(function (box) {
    var ctl = box.querySelector(".kr-heat-ctl");
    if (!ctl) return;
    var btns = ctl.querySelectorAll("button[data-mode]");
    function set(mode) {
      box.setAttribute("data-mode", mode);
      btns.forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-mode") === mode)); });
    }
    btns.forEach(function (b) { b.addEventListener("click", function () { set(b.getAttribute("data-mode")); }); });
    ctl.hidden = false;
  });
})();
