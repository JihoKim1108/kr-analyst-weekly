"""정적 인라인 SVG 차트(research-ui v1 차트 규칙, RV-11·B5).

패널마다 계열 최대 2개 + 회색 기준선 1개, 범례 대신 끝점 직접 라벨, 가로 격자 3~4개,
제목 = 메시지 문장, 부제 = 단위·기간, 아래에 자료·기준일 줄, <title>/<desc>와 화면낭독기용 숨김 표.
색은 CSS 클래스로만 지정해 테마를 따른다. 그리는 값은 모두 코드가 계산한 가공값이다(KRX 원천값 없음)."""
from __future__ import annotations

import html
import json
import math
from datetime import date

W = 640
PAD_L, PAD_R, PAD_T, PAD_B = 48, 120, 12, 22
PANEL_H = 170


def fmt_value(v: float, unit: str, d: int) -> str:
    s = f"{abs(v):,.{d}f}"
    sign = "−" if v < 0 and round(abs(v), d) != 0 else ""
    return f"{sign}{s}{unit}"


def to_date(label: str) -> date:
    """'2026Q3' → 분기 말월 1일, '2026-10' → 그 달 1일, 'YYYY-MM-DD' → 그 날."""
    if "Q" in label:
        y, q = label.split("Q")
        return date(int(y), int(q) * 3, 1)
    if len(label) == 7:
        return date(int(label[:4]), int(label[5:7]), 1)
    return date.fromisoformat(label[:10])


def nice_ticks(lo: float, hi: float, n: int = 4) -> list[float]:
    if hi == lo:
        hi, lo = hi + 1, lo - 1
    raw = (hi - lo) / (n - 1)
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    t, ticks = math.floor(lo / step) * step, []
    while t <= hi + step * 0.5 and len(ticks) < 6:
        ticks.append(round(t, 10))
        t += step
    while len(ticks) > 4:
        ticks = ticks[::2] if len(ticks) > 5 else ticks[1:]
    return ticks


def _tick(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 100 else f"{v:,.0f}"
    return s.replace("-", "−")


def _panel(p: dict, top: float, x_of, out: list[str]) -> None:
    series, base, bandv = p["series"], p.get("baseline"), p.get("band")
    vals = [v for s in series + ([base] if base else []) for _, v in s["points"]] + (list(bandv) if bandv else [])
    lo, hi = min(vals), max(vals)
    ticks = nice_ticks(lo, hi)
    lo, hi = min(lo, ticks[0]), max(hi, ticks[-1])

    def y(v: float) -> float:
        return top + PAD_T + (PANEL_H - PAD_T - PAD_B) * (1 - (v - lo) / ((hi - lo) or 1))

    if bandv:
        out.append(f'<rect class="band" x="{PAD_L}" y="{y(bandv[1]):.1f}" width="{W - PAD_L - PAD_R}" '
                   f'height="{max(y(bandv[0]) - y(bandv[1]), 0):.1f}"/>')
    out.append('<g class="grid">' + "".join(f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>' for t in ticks) + "</g>")
    out.append('<g class="axis">' + "".join(f'<text x="{PAD_L - 6}" y="{y(t) + 4:.1f}" text-anchor="end">{_tick(t)}</text>' for t in ticks) + "</g>")
    labels = []
    for s, cls, dot, lab in ([(base, "base", "dotb", "labb")] if base else []) + \
            [(s, f"s{i + 1}", f"dot{i + 1}", f"lab{i + 1}") for i, s in enumerate(series)]:
        pts = s["points"]
        if not pts:
            continue
        path = " ".join(f"{'M' if k == 0 else 'L'}{x_of(to_date(d)):.1f},{y(v):.1f}" for k, (d, v) in enumerate(pts))
        out.append(f'<path class="{cls}" d="{path}"/>')
        lx, ly = x_of(to_date(pts[-1][0])), y(pts[-1][1])
        out.append(f'<circle class="{dot}" cx="{lx:.1f}" cy="{ly:.1f}" r="3"/>')
        labels.append([ly, lab, f"{s['short']} {fmt_value(pts[-1][1], s['unit'], s['decimals'])}"])
    labels.sort()
    for i in range(1, len(labels)):
        if labels[i][0] - labels[i - 1][0] < 20:
            labels[i][0] = labels[i - 1][0] + 20
    for ly, lab, text in labels:
        out.append(f'<text class="lab {lab}" x="{W - PAD_R + 6}" y="{ly + 4:.1f}">{html.escape(text)}</text>')


def _x_axis(d0: date, d1: date, x_of, y_lab: float) -> str:
    years = (d1 - d0).days / 365.25
    step = 1 if years <= 4 else (2 if years <= 8 else 3 if years <= 15 else 5)
    out, m = ['<g class="axis">'], date(d0.year, 1, 1)
    if years <= 2:  # 2년 이하: 분기 첫 달
        m = date(d0.year, d0.month, 1)
        while m <= d1:
            if m >= d0 and m.month in (1, 4, 7, 10):
                out.append(f'<text x="{x_of(m):.1f}" y="{y_lab}" text-anchor="middle">{m.year % 100:02d}.{m.month:02d}</text>')
            m = date(m.year + (m.month == 12), m.month % 12 + 1, 1)
    else:
        for yr in range(d0.year + 1, d1.year + 1):
            if (yr - d0.year - 1) % step == 0:
                m = date(yr, 1, 1)
                out.append(f'<text x="{x_of(m):.1f}" y="{y_lab}" text-anchor="middle">{yr}</text>')
    out.append("</g>")
    return "".join(out)


def when_ko(label: str) -> str:
    """툴팁용 시점 표기: '2026Q3' → '2026년 3분기', '2026-10' → '2026년 10월', 날짜는 그대로."""
    if "Q" in label:
        y, q = label.split("Q")
        return f"{y}년 {q}분기"
    if len(label) == 7:
        return f"{label[:4]}년 {int(label[5:7])}월"
    return label[:10]


def _wrap(chart_id: str, title: str, sub: str, src: str, h: int, body: str, desc: str, rows: list[str],
          tips: list[dict] | None = None, plot_bottom: float | None = None) -> str:
    """tips: [{"x": 좌표, "t": 시점, "r": [[지표, 값], ...]}] — 커서·키보드·터치로 시점별 값을 보여 주는 데이터."""
    t_id, d_id = f"{chart_id}-t", f"{chart_id}-d"
    tip_attr = guide = ""
    if tips:
        tip_attr = (f' class="ru-tipchart" tabindex="0" data-tips="{html.escape(json.dumps(tips, ensure_ascii=False))}"'
                    f' aria-keyshortcuts="ArrowLeft ArrowRight"')
        guide = f'<line class="tip-line" x1="0" x2="0" y1="{PAD_T}" y2="{plot_bottom or h - PAD_B:.1f}" visibility="hidden"/>'
    return (f'<figure class="ru-chart" id="{chart_id}">'
            f'<p class="ru-chart-title">{html.escape(title)}</p><p class="ru-chart-sub">{html.escape(sub)}</p>'
            f'<svg viewBox="0 0 {W} {h}" role="img" aria-labelledby="{t_id} {d_id}"{tip_attr}>'
            f'<title id="{t_id}">{html.escape(title)}</title><desc id="{d_id}">{html.escape(desc)}</desc>{body}{guide}</svg>'
            f'<div class="ru-sr"><table><caption>{html.escape(title)} 데이터</caption>'
            f'<thead><tr><th>지표</th><th>시점</th><th>값</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="ru-chart-src">{html.escape(src)}</p></figure>')


def line_chart(chart_id: str, title: str, sub: str, src: str, panels: list[dict]) -> str:
    """panels: [{"series": [...], "baseline": {...}|None, "band": (lo, hi)|None}].
    series: {label, short, unit, decimals, points: [(시점 라벨, 값)]}."""
    allp = [to_date(d) for p in panels for s in p["series"] + ([p["baseline"]] if p.get("baseline") else []) for d, _ in s["points"]]
    if not allp:
        return ""
    d0, d1 = min(allp), max(allp)
    span = max((d1 - d0).days, 1)

    def x_of(d: date) -> float:
        return PAD_L + (W - PAD_L - PAD_R) * ((d - d0).days / span)

    body: list[str] = []
    for i, p in enumerate(panels):
        _panel(p, i * PANEL_H, x_of, body)
    h = PANEL_H * len(panels) + 18
    body.append(_x_axis(d0, d1, x_of, PANEL_H * len(panels) + 6))
    every = [s for p in panels for s in ([p["baseline"]] if p.get("baseline") else []) + p["series"]]
    desc = "; ".join(f"{s['label']} 마지막 값 {fmt_value(s['points'][-1][1], s['unit'], s['decimals'])}({s['points'][-1][0]})"
                     for s in every if s["points"])
    rows = [f"<tr><td>{html.escape(s['label'])}</td><td>{d}</td><td>{fmt_value(v, s['unit'], s['decimals'])}</td></tr>"
            for s in every for d, v in s["points"]]
    return _wrap(chart_id, title, sub, src, h, "".join(body), desc, rows, line_tips(panels, x_of), PANEL_H * len(panels) - PAD_B)


def line_tips(panels: list[dict], x_of) -> list[dict]:
    """시점마다 그 시점 값이 있는 계열과 기준선(상수)의 값을 모은다."""
    dates = sorted({d for p in panels for s in p["series"] for d, _ in s["points"]}, key=to_date)
    tips = []
    for d in dates:
        r = []
        for p in panels:
            for s in p["series"]:
                v = dict(s["points"]).get(d)
                if v is not None:
                    r.append([s["label"], fmt_value(v, s["unit"], s["decimals"])])
            b = p.get("baseline")
            if b and b["points"]:
                r.append([b["label"], fmt_value(b["points"][0][1], b["unit"], b["decimals"])])
            if p.get("band"):
                lo, hi = p["band"]
                u, dec = (p["series"][0]["unit"], p["series"][0]["decimals"]) if p["series"] else ("", 1)
                r.append(["밴드(25~75%)", f"{fmt_value(lo, u, dec)} ~ {fmt_value(hi, u, dec)}"])
        tips.append({"x": round(x_of(to_date(d)), 1), "t": when_ko(d), "r": r})
    return tips


def bar_chart(chart_id: str, title: str, sub: str, src: str, label: str, unit: str, decimals: int,
              points: list[tuple[str, float]]) -> str:
    """월별 막대(양수 = 빨강 bar-up, 음수 = 파랑 bar-down, 한국식). 끝 막대에 값 라벨."""
    if not points:
        return ""
    vals = [v for _, v in points] + [0.0]
    ticks = nice_ticks(min(vals), max(vals))
    lo, hi = min(min(vals), ticks[0]), max(max(vals), ticks[-1])

    def y(v: float) -> float:
        return PAD_T + (PANEL_H - PAD_T - PAD_B) * (1 - (v - lo) / ((hi - lo) or 1))

    n, plot_w = len(points), W - PAD_L - PAD_R
    bw = plot_w / n
    body = ['<g class="grid">' + "".join(f'<line x1="{PAD_L}" x2="{W - PAD_R}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>' for t in ticks) + "</g>",
            '<g class="axis">' + "".join(f'<text x="{PAD_L - 6}" y="{y(t) + 4:.1f}" text-anchor="end">{_tick(t)}</text>' for t in ticks) + "</g>"]
    for i, (d, v) in enumerate(points):
        x = PAD_L + i * bw + bw * 0.18
        top, bot = y(max(v, 0)), y(min(v, 0))
        body.append(f'<rect class="{"bar-up" if v >= 0 else "bar-down"}" x="{x:.1f}" y="{top:.1f}" width="{bw * 0.64:.1f}" height="{max(bot - top, 1):.1f}"/>')
    body.append(f'<line class="base" x1="{PAD_L}" x2="{W - PAD_R}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>')
    last_d, last_v = points[-1]
    body.append(f'<text class="lab lab1" x="{W - PAD_R + 6}" y="{y(last_v) + 4:.1f}">{fmt_value(last_v, unit, decimals)}</text>')
    body.append('<g class="axis">' + "".join(
        f'<text x="{PAD_L + i * bw + bw / 2:.1f}" y="{PANEL_H + 6}" text-anchor="middle">{d[2:].replace("-", ".")}</text>'
        for i, (d, _) in enumerate(points) if i % 3 == (n - 1) % 3) + "</g>")
    desc = f"{label} 마지막 값 {fmt_value(last_v, unit, decimals)}({last_d})"
    rows = [f"<tr><td>{html.escape(label)}</td><td>{d}</td><td>{fmt_value(v, unit, decimals)}</td></tr>" for d, v in points]
    tips = [{"x": round(PAD_L + i * bw + bw / 2, 1), "t": when_ko(d), "r": [[label, fmt_value(v, unit, decimals)]]}
            for i, (d, v) in enumerate(points)]
    return _wrap(chart_id, title, sub, src, PANEL_H + 18, "".join(body), desc, rows, tips, PANEL_H - PAD_B)


def ser(label: str, short: str, unit: str, decimals: int, labels: list[str], values: list) -> dict:
    return {"label": label, "short": short, "unit": unit, "decimals": decimals,
            "points": [(lab, float(v)) for lab, v in zip(labels, values) if v is not None]}


def flat(label: str, short: str, unit: str, decimals: int, labels: list[str], value: float) -> dict:
    """기준선(중앙값 등): 처음과 끝 두 점."""
    return ser(label, short, unit, decimals, [labels[0], labels[-1]], [value, value]) if labels else ser(label, short, unit, decimals, [], [])


def bridge_chart(chart_id: str, title: str, sub: str, src: str, unit: str, decimals: int, steps: list[tuple[str, float, bool]]) -> str:
    """시작 → 몫들 → 끝을 잇는 막대. steps: (이름, 값, 합계 막대인가). 몫 막대는 앞 막대의 끝에서 이어진다."""
    spans, cur = [], 0.0
    for name, v, total in steps:
        spans.append((name, v, total, 0.0 if total else cur, v if total else cur + v))
        cur = v if total else cur + v
    vals = [x for s in spans for x in s[3:5]] + [0.0]
    ticks = nice_ticks(min(vals), max(vals))
    lo, hi = min(min(vals), ticks[0]), max(max(vals), ticks[-1])

    def y(v: float) -> float:
        return PAD_T + 8 + (PANEL_H - PAD_T - PAD_B - 8) * (1 - (v - lo) / ((hi - lo) or 1))

    right = W - 16
    bw = (right - PAD_L) / len(spans)
    body = ['<g class="grid">' + "".join(f'<line x1="{PAD_L}" x2="{right}" y1="{y(t):.1f}" y2="{y(t):.1f}"/>' for t in ticks) + "</g>",
            '<g class="axis">' + "".join(f'<text x="{PAD_L - 6}" y="{y(t) + 4:.1f}" text-anchor="end">{_tick(t)}</text>' for t in ticks) + "</g>"]
    names, rows, tips = [], [], []
    for i, (name, v, total, a, b) in enumerate(spans):
        x = PAD_L + i * bw + bw * 0.2
        text = ("+" if not total and v > 0 and round(v, decimals) else "") + fmt_value(v, unit, decimals)
        cls = "bar-total" if total else ("bar-up" if v >= 0 else "bar-down")
        body.append(f'<rect class="{cls}" x="{x:.1f}" y="{y(max(a, b)):.1f}" width="{bw * 0.6:.1f}" height="{max(y(min(a, b)) - y(max(a, b)), 1):.1f}"/>')
        body.append(f'<text class="lab lab1" x="{x + bw * 0.3:.1f}" y="{y(max(a, b)) - 5:.1f}" text-anchor="middle">{text}</text>')
        names.append(f'<text x="{x + bw * 0.3:.1f}" y="{PANEL_H + 6}" text-anchor="middle">{html.escape(name)}</text>')
        rows.append(f"<tr><td>{html.escape(name)}</td><td>—</td><td>{text}</td></tr>")
        tips.append({"x": round(x + bw * 0.3, 1), "t": name, "r": [[name, text]]})
    body.append('<g class="axis">' + "".join(names) + "</g>")
    desc = "; ".join(f"{r['t']} {r['r'][0][1]}" for r in tips)
    return _wrap(chart_id, title, sub, src, PANEL_H + 18, "".join(body), desc, rows, tips, PANEL_H - PAD_B)
