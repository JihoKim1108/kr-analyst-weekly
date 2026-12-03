"""Jinja2 → 정적 HTML. 사이트에는 가공된 분석 결과만 게시한다(KRX 원시값 없음)."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

import markdown as mdlib
from jinja2 import Environment, FileSystemLoader

from .factsheet import Fact, FactSheet

ROOT = Path(__file__).resolve().parents[2]
SECTION_TITLES = {"review": "지난주 판단 점검", "macro": "매크로", "sector": "섹터 로테이션", "risk": "다음 주 체크리스트"}


def sections_to_md(sections: dict[str, str]) -> str:
    return "\n\n".join(f"<!-- section:{k} -->\n{v.strip()}" for k, v in sections.items()) + "\n"


def md_to_sections(text: str) -> dict[str, str]:
    parts = re.split(r"<!-- section:([\w:]+) -->\n", text)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def fmt(f: Fact | None, key: str | None = None, sign: bool = False, unit: bool = True) -> str:
    if f is None:
        return "—"
    v = f.value if key is None else f.context.get(key)
    if v is None:
        return "결측" if key is None else "—"
    if isinstance(v, str):
        return v
    s = f"{abs(v):,.{f.digits}f}"
    s = ("+" if v > 0 and sign else "−" if v < 0 else "") + s
    return s + (f.unit if unit and f.unit not in ("", "개") else "")


def inline(text: str) -> str:
    """마크다운 → HTML, [M07] → 각주, [관찰] → 라벨."""
    h = mdlib.markdown(text, extensions=["sane_lists"])
    h = re.sub(r"\[([MSDT]\d{2})\]", r'<sup class="f" data-f="\1">\1</sup>', h)
    return re.sub(r"\[(관찰|해석|전망|주식 함의)\]\s*", r'<span class="kind">\1</span>', h)


def split_heading(md: str, default: str) -> tuple[str, str]:
    lines = md.strip().splitlines()
    if lines and lines[0].startswith("## "):
        return lines[0][3:].strip(), "\n".join(lines[1:]).strip()
    return default, md


def summary_parts(md: str) -> dict:
    lines = [x for x in md.strip().splitlines() if x.strip()]
    title = next((x[2:].strip() for x in lines if x.startswith("# ")), "주간 전략")
    bullets = [x[2:].strip() for x in lines if x.startswith("- ")]
    concl = next((x.split(":", 1)[1].strip() for x in lines if x.startswith("결론")), "")
    return {"title": title, "bullets": [inline(b)[3:-4] for b in bullets], "concl": inline(concl)[3:-4] if concl else ""}


def deep_parts(md: str) -> dict:
    head, body = split_heading(md, "심층")
    m = re.search(r"^시각:\s*(우호|중립|비우호)\s*$", body, re.M)
    stance = m.group(1) if m else "중립"
    body = re.sub(r"^시각:.*$", "", body, flags=re.M)
    return {"title": head, "stance": stance, "html": inline(body)}


def build_page(week_dir: Path, explorer: dict | None, cfg: dict, archive: list[dict], latest: bool) -> str:
    fs = FactSheet.load(week_dir / "factsheet.json")
    secs = md_to_sections((week_dir / "report.md").read_text(encoding="utf-8"))
    vr = json.loads((week_dir / "verify.json").read_text(encoding="utf-8"))
    meta = json.loads((week_dir / "meta.json").read_text(encoding="utf-8"))
    thesis = json.loads((week_dir / "thesis.json").read_text(encoding="utf-8"))
    g = {f.id: f for f in fs.facts}
    tips = {f.id: [f.label, fmt(f), f.as_of or "—", f.source] for f in fs.facts}
    for f in fs.facts:  # context도 툴팁에 짧게
        ctx = ", ".join(f"{k} {v}" for k, v in f.context.items() if v is not None and k not in ("error",))
        if ctx:
            tips[f.id][1] += f" · {ctx[:120]}"
    kpi = []
    for fid, lab, sub in (("S01", "코스피 주간", ("1m", "1개월")), ("M02", "국고채 3년", ("chg_bp", "주간")),
                          ("M05", "원/달러", ("chg_pct", "주간")), ("M08", "소비자물가", ("prev", "전월")),
                          ("M14", "메모리 수출", None)):
        f = g.get(fid)
        if not f:
            continue
        v = f.value if isinstance(f.value, (int, float)) else 0
        cls = "up" if fid in ("S01", "M14") and v > 0 else "dn" if fid in ("S01", "M14") and v < 0 else ""
        s = ""
        if sub and f.context.get(sub[0]) is not None:
            c = f.context[sub[0]]
            unit = "bp" if sub[0] == "chg_bp" else "%" if (f.unit == "%" or sub[0] == "chg_pct") else ""
            sign = "" if sub[0] == "prev" else ("+" if c > 0 else "−" if c < 0 else "")
            s = f"{sub[1]} {sign}{abs(c):g}{unit}"
        elif fid == "M14":
            s = f"전년동월비 · {f.as_of or ''}"
        if fid == "M08" and f.as_of:
            lab += f" ({f.as_of}{' · 신규' if f.released_this_week else ''})"
        kpi.append({"label": lab, "value": fmt(f, sign=fid in ("S01", "M14")), "cls": cls, "sub": s, "fid": fid})
    review = [{"claim": f.label.split(": ", 1)[-1], "cond": f.context.get("condition", ""), "now": fmt(f),
               "res": f.context.get("triggered") or f.context.get("status", ""), "data": f.context.get("data", ""), "fid": f.id}
              for f in fs.facts if f.id.startswith("T")]
    macro = [{"label": f.label, "now": fmt(f), "prev": fmt(f, "prev_week" if "prev_week" in f.context else "prev"),
              "basis": ("주간" if "prev_week" in f.context else (f.as_of or "—") + (" · 신규" if f.released_this_week else "")),
              "fid": f.id} for f in fs.facts if f.id.startswith("M")]
    deep_md = [(k, v) for k, v in secs.items() if k.startswith("deep")]
    deeps = []
    for i, (k, v) in enumerate(deep_md):
        ex = fs.extras.get("deep", [{}])[i] if i < len(fs.extras.get("deep", [])) else {}
        fal = []
        for t in thesis:
            f = fs.by_label(t["falsify"]["fact_label"])
            margin = None if f is None or not isinstance(f.value, (int, float)) else abs(f.value - t["falsify"]["threshold"])
            fal.append({"cond": f"{t['falsify']['fact_label']} {t['falsify']['op']} {t['falsify']['threshold']:g}",
                        "now": fmt(f), "margin": "—" if margin is None else f"{margin:,.{f.digits}f}"})
        deeps.append({"key": k.split(":")[-1], **deep_parts(v), "stocks": ex.get("stocks", []), "falsify": fal,
                      "chart": {"ex": ex.get("chart"), "rs": ex.get("rs")}})
    others = {}
    for k in ("review", "macro", "sector", "risk"):
        head, body = split_heading(secs.get(k, ""), SECTION_TITLES[k])
        others[k] = {"title": head, "html": inline(body)}
    badge = (f"검증 {'통과' if vr['ok'] else '경고'} · 숫자 대조 {vr['numbers_ok']}/{vr['numbers_checked']}"
             + (f" · 비평 반영 {vr.get('critic_applied', 0)}건" if vr.get("critic_applied") else ""))
    warn = {k: v["issues"] for k, v in vr["sections"].items() if not v["ok"]}
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
    return env.get_template("report.html.j2").render(
        fs=fs, meta=meta, summ=summary_parts(secs.get("summary", "")), kpis=kpi, review=review, macro=macro,
        sec=others, deeps=deeps, heat=fs.extras.get("heatmap", []), badge=badge, vr=vr, warn=warn,
        tips=json.dumps(tips, ensure_ascii=False), explorer=json.dumps(explorer, ensure_ascii=False) if explorer else None,
        css=(ROOT / "templates/style.css").read_text(encoding="utf-8"), cfg=cfg, archive=archive, latest=latest,
        lead_chart=json.dumps(deeps[0]["chart"] if deeps else {}, ensure_ascii=False),
        src_missing={k: v for k, v in fs.sources.items() if v != "ok"},
    )


def build_site(reports_dir: Path, site: Path, explorer: dict | None, cfg: dict) -> None:
    site.mkdir(parents=True, exist_ok=True)
    (site / "w").mkdir(exist_ok=True)
    data = site / "data" / "macro_series.json"
    if explorer is not None:
        data.parent.mkdir(exist_ok=True)
        data.write_text(json.dumps(explorer, ensure_ascii=False), encoding="utf-8")
    elif data.exists():
        explorer = json.loads(data.read_text(encoding="utf-8"))
    weeks = sorted((p for p in reports_dir.glob("*-W*") if (p / "report.md").exists()), reverse=True)
    archive = []
    for p in weeks:
        m = json.loads((p / "meta.json").read_text(encoding="utf-8"))
        s = summary_parts(md_to_sections((p / "report.md").read_text(encoding="utf-8")).get("summary", ""))
        v = json.loads((p / "verify.json").read_text(encoding="utf-8"))
        archive.append({"week": p.name, "title": html.unescape(s["title"]), "date": m["data_date"], "ok": v["ok"]})
    for i, p in enumerate(weeks):
        page = build_page(p, explorer if i == 0 else None, cfg, archive, latest=i == 0)
        (site / "w" / f"{p.name}.html").write_text(page.replace('href="./', 'href="../'), encoding="utf-8")
        if i == 0:
            (site / "index.html").write_text(page, encoding="utf-8")
    (site / ".nojekyll").write_text("", encoding="utf-8")
