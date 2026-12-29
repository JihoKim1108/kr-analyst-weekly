"""첫 화면(결론·직전 대비 변화·핵심 숫자), 조건 점검 표, 접기, 용어 풀이. 모두 코드가 Fact와 판단 구조에서 만든다."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

from . import reach
from . import thesis as th_mod
from .factsheet import FactSheet

WORDS = {">": "초과", "<": "미만", ">=": "이상", "<=": "이하"}


def previous(week_dir: Path) -> Path | None:
    """직전 회차 폴더. 정정 전 보존본(_superseded)에서도 같은 기준으로 찾는다."""
    base = week_dir.parent.parent if week_dir.parent.name == "_superseded" else week_dir.parent
    old = sorted(p for p in base.glob("*-W*") if p.name < week_dir.name[:8] and (p / "thesis.json").exists())
    return old[-1] if old else None


def stance_of(week_dir: Path | None) -> str:
    g = th_mod.load(week_dir / "thesis.json") if week_dir else []
    return g[0]["stance"] if g else ""


def changes(fs: FactSheet, week_dir: Path, stance: str, name: str, num) -> list[dict]:
    """직전 회차와 달라진 점. 첫 줄은 언제나 시각이고, 나머지는 값이 있을 때만."""
    out, prev = [], previous(week_dir)
    was = stance_of(prev)
    if was and stance:
        out.append({"label": f"{name} 시각", "text": f"{was} → {stance}" if was != stance else f"{stance} 그대로", "cls": ""})
    ts = [f for f in fs.facts if f.id.startswith("T")]
    if ts:
        met = [f for f in ts if f.context.get("triggered") == "충족"]
        out.append({"label": "지난주 조건", "text": f"{len(ts)}개 가운데 {len(met)}개 충족", "cls": ""})
    for fid, lab, d, unit, key in (("M05", "원/달러", 1, "원", "chg_pct"), ("M03", "국고채 10년", 2, "%", "chg_bp")):
        f = fs.get(fid)
        if f is None or f.kind == "missing" or f.context.get("prev_week") is None or f.context.get(key) is None:
            continue
        c = f.context[key]
        cls = "up" if c > 0 else "down" if c < 0 else "flat"
        out.append({"label": lab, "text": f"{num(f.context['prev_week'], d, unit)} → {num(f.value, d, unit)}",
                    "chg": num(c, 0, "bp", sign=True) if key == "chg_bp" else num(c, 1, "%", sign=True), "cls": cls})
    return out


def headline_facts(fs: FactSheet, num) -> list[dict]:
    f = fs.get("S01")
    if f is None or f.kind == "missing":
        return []
    vals = [("코스피 1주", f.value), ("코스피 3개월", f.context.get("3m"))]
    return [{"label": k, "value": num(v, 1, "%", sign=True), "cls": "up" if v > 0 else "down" if v < 0 else "flat"}
            for k, v in vals if v is not None]


def check_rows(fs: FactSheet, conds: list[dict], fmt, num, reach_text) -> list[dict]:
    """점검·심층·체크리스트에 흩어져 있던 조건을 한 표로. 이번 주 조건마다 지난주 점검 결과를 붙이고,
    이번 주에 빠진 지난주 조건은 뒤에 따로 남긴다."""
    ts, used, rows = [f for f in fs.facts if f.id.startswith("T")], set(), []

    def same(t, c) -> bool:
        x = t.context
        return x.get("threshold") is not None and str(x.get("condition", "")).startswith(f"{c['fact_label']} {c['op']} ") \
            and float(x["threshold"]) == float(c["threshold"])

    for t in conds:
        c, f = t["falsify"], fs.by_label(t["falsify"]["fact_label"])
        d, unit = (f.digits, f.unit) if f is not None else (1, "")
        last = next((x for x in ts if x.id not in used and same(x, c)), None)
        if last:
            used.add(last.id)
        ok = f is not None and isinstance(f.value, (int, float))
        rows.append({"label": c["fact_label"], "cond": f"{num(c['threshold'], 0 if c['threshold'] == int(c['threshold']) else d, unit)} {WORDS[c['op']]}", "now": fmt(f),
                     "gap": num(abs(f.value - c["threshold"]), d, "%p" if unit == "%" else unit) if ok else "—",
                     "last": (last.context.get("triggered") or last.context.get("status", "")) if last else "이번 주에 새로 정함",
                     "data": last.context.get("data", "") if last else "",
                     "to": th_mod.target(t["stance"], t["direction"]) if t.get("direction") else None,
                     "reach": reach_text(reach.judge(c, fs), d, f) if f is not None else "", "keep": t.get("keep_reason", ""),
                     "fids": [x for x in (last.id if last else None, f.id if f is not None else None) if x]})
    for x in ts:
        if x.id not in used:
            rows.append({"label": x.context.get("condition", x.label), "cond": "", "now": fmt(x), "gap": "—",
                         "last": x.context.get("triggered") or x.context.get("status", ""), "data": x.context.get("data", ""),
                         "to": None, "reach": "", "keep": "지난주 조건이며 이번 주에는 쓰지 않는다.", "fids": [x.id]})
    return rows


def split_lead(md: str) -> tuple[str, list[tuple[str, str]]]:
    """본문을 (먼저 보일 글, 접을 묶음[(제목, 글)])로 나눈다. 먼저 보이는 글은 [주식 함의] 문단이고,
    없으면 첫 문단이다. 나머지는 원문 순서 그대로 소제목마다 접는다."""
    parts = re.split(r"^### +(.+)$", md.strip(), flags=re.M)
    blocks = [("자세한 설명", parts[0])] + list(zip(parts[1::2], parts[2::2]))
    paras = [(t, [p for p in re.split(r"\n\s*\n", b.strip()) if p.strip()]) for t, b in blocks]
    lead = [p for _, ps in paras for p in ps if p.startswith("[주식 함의]")]
    if not lead:
        first = next((p for _, ps in paras for p in ps), None)
        lead = [first] if first else []
    rest = [(t, "\n\n".join(p for p in ps if p not in lead)) for t, ps in paras]
    return "\n\n".join(lead), [(t.strip(), b) for t, b in rest if b.strip()]


def list_titles(md: str) -> list[str]:
    return [m.strip().rstrip(":") for m in re.findall(r"^\s*\d+\.\s+\*\*(.+?)\*\*", md, re.M)]


# 처음 나올 때 한 번만 붙이는 짧은 풀이. 본문은 그대로 두고 뒤에 작은 글씨로 덧붙인다.
GLOSS = [("반증 조건", "판단이 틀렸다고 볼 조건"), ("z-score", "평소 범위에서 벗어난 정도"), ("PBR", "주가 ÷ 장부상 순자산"),
         ("PER", "주가 ÷ 주당순이익"), ("스티프닝", "장기 금리가 단기보다 더 오르는 것"), ("단가 대용치", "수출 금액 ÷ 중량"),
         ("상대수익률", "코스피와의 수익률 차이"), ("바스켓", "대표 종목 묶음"), ("백분위", "과거 값 가운데 순위, 1이 가장 높음"),
         ("순환변동치", "추세를 뺀 경기 흐름, 기준 100"), ("장단기 스프레드", "10년 금리 − 3년 금리")]
_VOID = {"br", "img", "input", "hr", "meta", "link", "path", "line", "circle", "rect", "polyline", "polygon"}
_SKIP = {"script", "style", "svg", "button", "a", "h1", "h2", "h3", "h4", "summary", "head", "header", "footer", "nav", "th"}


def gloss(page: str, terms: list[tuple[str, str]] = GLOSS) -> str:
    left, out, stack = dict(terms), [], []
    for part in re.split(r"(<[^>]+>)", page):
        if part.startswith("<"):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)", part)
            if m:
                tag = m.group(2).lower()
                if m.group(1):
                    while stack and stack.pop()[0] != tag:
                        pass
                elif tag not in _VOID and not part.endswith("/>"):
                    stack.append((tag, tag in _SKIP or "ru-fn" in part or "ru-sr" in part))
        elif left and part.strip() and any(t in ("p", "li", "td") for t, _ in stack) and not any(s for _, s in stack):
            for w in [w for w in left if w in part]:
                part = part.replace(w, f'{w}<span class="ru-gloss">({html.escape(left.pop(w))})</span>', 1)
        out.append(part)
    return "".join(out)


def explorer_chart(explorer: dict | None, charts, num) -> str:
    """본문에 남기는 대표 차트 하나: 반도체 수출 증가율, 최근 5년."""
    s = next((x for x in (explorer or {}).get("series", []) if x["id"] == "semi" and x.get("v")), None)
    if s is None:
        return ""
    y, m = map(int, explorer["start"].split("-"))
    labels = [f"{y + (m - 1 + i) // 12}-{(m - 1 + i) % 12 + 1:02d}" for i in range(len(s["v"]))]
    pts = [(a, b) for a, b in zip(labels, s["v"]) if b is not None][-60:]
    if len(pts) < 2:
        return ""
    ls, vs = [p[0] for p in pts], [p[1] for p in pts]
    return charts.line_chart("chart-explore", f"{s['n']}, {ls[-1]} {num(vs[-1], 1, '%', sign=True)}", "단위 %, 전년동월비, 최근 5년",
                             f"자료: {s['s']}, 기준 {ls[-1]}",
                             [{"series": [charts.ser(s["n"], "증가율", "%", 1, ls, vs)], "baseline": charts.flat("기준 0%", "기준", "%", 0, ls, 0.0)}])


def latest_facts(week_dir: Path, fs: FactSheet, num) -> dict:
    """홈 카드: 핵심 숫자 2개와 직전 대비 변화 1개."""
    mark = {"up": "▲ ", "down": "▼ ", "flat": ""}
    st = stance_of(week_dir)
    ch = changes(fs, week_dir, st, "반도체", num) if st else []
    return {"facts": [{"label": f["label"], "value": mark[f["cls"]] + f["value"]} for f in headline_facts(fs, num)],
            "change": f"{ch[0]['label']} {ch[0]['text']}" if ch and "시각" in ch[0]["label"] else None}


def explorer_payload(explorer: dict) -> str:
    return json.dumps(explorer, ensure_ascii=False)
