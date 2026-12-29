"""Jinja2 → 정적 HTML(research-ui v2 공통 디자인 시스템, RV-15·16). 사이트에는 가공된 분석 결과만 게시한다(KRX 원시값 없음)."""
from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

import markdown as mdlib
from jinja2 import Environment, FileSystemLoader

from . import brief
from . import calendar as kcal
from . import charts, hold, indicators, shell_dom
from . import thesis as th_mod
from .factsheet import NEW_SINCE_LAST, NO_NEW, Fact, FactSheet

ROOT = Path(__file__).resolve().parents[2]
UI_REL = "vendor/research-ui/v2/"
SITE_URL = "https://jihokim1108.github.io/kr-analyst-weekly/"
SECTION_TITLES = {"review": "지난주 판단 점검", "macro": "매크로", "sector": "섹터 로테이션", "risk": "다음 주 체크리스트"}
ID_GROUP_RE = re.compile(r"(?:\s*\[(?:[MSDTFE]\d{2})\])+")
ID_RE = re.compile(r"\[([MSDTFE]\d{2})\]")
BLOCK_RE = re.compile(r"<(p|li)>((?:(?!<(?:p|li)>).)*?)</\1>", re.S)
STANCE_CLS = {"우호": "stance-up", "중립": "stance-neutral", "비우호": "stance-down"}
# 본문 순서(RV-12와 같은 원칙: 결론 → 근거 → 일정 → 부록). DOM 순서 테스트가 이 목록을 쓴다.
ORDER_IDS = ["report-head", "sec-review", "sec-macro", "sec-flows", "sec-sector", "sec-deep", "sec-calendar",
             "sec-risk", "sec-limits", "sec-archive"]


def shown_basis(f) -> str:
    """이미 발행한 회차에는 지난 회차의 '직전 회차 이후 갱신'이 그대로 복사돼 있다. 새 값이 아니면 바로잡아 보인다."""
    return NO_NEW if f.release_basis == NEW_SINCE_LAST and not f.released_this_week else f.release_basis


def sections_to_md(sections: dict[str, str]) -> str:
    return "\n\n".join(f"<!-- section:{k} -->\n{v.strip()}" for k, v in sections.items()) + "\n"


def md_to_sections(text: str) -> dict[str, str]:
    parts = re.split(r"<!-- section:([\w:]+) -->\n", text)
    return {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def fmt(f: Fact | None, key: str | None = None, sign: bool = False, unit: bool = True) -> str:
    """단일 포맷 함수: 단위·소수 자릿수·천 단위 구분·부호(−)."""
    if f is None:
        return "—"
    v = f.value if key is None else f.context.get(key)
    if v is None:
        return "결측" if key is None else "—"
    if isinstance(v, str):
        return v
    s = f"{abs(v):,.{f.digits}f}"
    neg = v < 0 and float(s.replace(",", "")) != 0
    s = ("+" if v > 0 and sign and float(s.replace(",", "")) != 0 else "−" if neg else "") + s
    return s + (f.unit if unit and f.unit not in ("", "개") else ("개" if unit and f.unit == "개" else ""))


def num(v: float | None, d: int = 1, unit: str = "", sign: bool = False) -> str:
    if v is None:
        return "—"
    s = f"{abs(v):,.{d}f}"
    zero = float(s.replace(",", "")) == 0
    return ("−" if v < 0 and not zero else ("+" if sign and v > 0 and not zero else "")) + s + unit


def ida(word: str) -> str:
    """서술격 조사: 받침이 있으면 '이다', 없으면 '다'(숫자는 읽는 소리 기준)."""
    ch = word.rstrip()[-1:] if word.strip() else ""
    if "가" <= ch <= "힣":
        return "이다" if (ord(ch) - 0xAC00) % 28 else "다"
    if ch.isdigit():
        return "이다" if ch in "013678" else "다"
    return "다"


def chg_cls(v: float | None) -> str:
    return "flat" if v is None or round(v, 1) == 0 else ("up" if v > 0 else "down")


class Footnotes:
    """[M08][M09] 같은 근거 표시 → 문단 끝 '근거 N개' 버튼 1개 + 팝오버(번호·지표명·값·출처).
    JS가 없거나 인쇄할 때는 문단 끝의 근거 목록(ru-fn-list)이 보인다. Fact ID는 데이터·검증에 그대로 남는다."""

    def __init__(self, fs: FactSheet):
        self.g = {f.id: f for f in fs.facts}
        self.n = 0

    def text(self, fid: str) -> str:
        f = self.g.get(fid)
        if f is None:
            return f'<span class="ru-fn-id">{fid}</span>근거 없음'
        when = f"기준 {f.as_of}" if f.as_of else "기준 —"
        return (f'<span class="ru-fn-id">{fid}</span>{html.escape(f.label)} {html.escape(fmt(f))}'
                f' · {html.escape(when)} · {html.escape(f.source)}')

    def item(self, fid: str) -> str:
        """문단 끝 근거 목록(블록 위치)의 항목."""
        return f"<li>{self.text(fid)}</li>"

    def marker(self, ids: list[str]) -> str:
        self.n += 1
        pid = f"fn-{self.n}"
        # 팝오버는 문단 안에 들어가므로 블록 요소(ol·li) 대신 span만 쓴다(research-ui v2 README)
        items = "".join(f'<span class="ru-fn-item">{self.text(i)}</span>' for i in ids)
        return (f'<span class="ru-fn"><button type="button" class="ru-fn-btn" aria-expanded="false" aria-controls="{pid}" '
                f'data-count="{len(ids)}">근거 {len(ids)}개</button><span class="ru-fn-pop" id="{pid}" role="tooltip" hidden>'
                f'{items}</span></span>')

    def _block(self, inner: str) -> tuple[str, list[str]]:
        seen: list[str] = []

        def sub(m: re.Match) -> str:
            ids = list(dict.fromkeys(ID_RE.findall(m.group(0))))
            seen.extend(i for i in ids if i not in seen)
            return ""

        body = ID_GROUP_RE.sub(sub, inner)
        return (body.rstrip() + " " + self.marker(seen) if seen else body), seen

    def html(self, md: str) -> str:
        """마크다운 → HTML. 문단·목록 항목마다 각주를 묶고 끝에 근거 목록을 붙인다."""
        h = mdlib.markdown(md, extensions=["sane_lists"])

        def blk(m: re.Match) -> str:
            tag, inner = m.group(1), m.group(2)
            body, ids = self._block(inner)
            lst = f'<ol class="ru-fn-list" aria-label="근거 목록">{"".join(self.item(i) for i in ids)}</ol>' if ids else ""
            return f"<{tag}>{body}</{tag}>{lst}" if tag == "p" else f"<{tag}>{body}{lst}</{tag}>"

        h = BLOCK_RE.sub(blk, h)
        return re.sub(r"\[(관찰|해석|전망|주식 함의)\]\s*", r'<span class="kind">\1</span>', h)

    def inline(self, text: str) -> str:
        """한 줄(요약 항목·결론): <p> 없이, 근거 목록은 끝에."""
        h = self.html(text)
        return re.sub(r"^<p>(.*?)</p>", r"\1", h, count=1, flags=re.S)

    def single(self, fid: str) -> str:
        return self.marker([fid]) if fid in self.g else "—"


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
    rules = [x.split(":", 1)[1].strip() for x in lines if x.startswith("조건:")]   # 코드가 thesis 구조로 만든 문장
    return {"title": title, "bullets": bullets, "concl": concl, "rules": rules}


def plain(md: str) -> str:
    """요약 복사·latest.json용 평문: 근거 ID·라벨 제거."""
    t = ID_RE.sub("", md)
    t = re.sub(r"\[(관찰|해석|전망|주식 함의)\]\s*", "", t)
    return re.sub(r"\s{2,}", " ", t.replace("**", "")).strip()


def deep_parts(md: str) -> dict:
    head, body = split_heading(md, "심층")
    m = re.search(r"^시각:\s*(우호|중립|비우호)\s*$", body, re.M)
    stance = m.group(1) if m else ""      # 의견을 쓰지 않는 회차(2027-W01부터)는 빈칸
    body = re.sub(r"^시각:.*$", "", body, flags=re.M)
    return {"title": head, "stance": stance, "body": body}


def reach_text(j: dict | None, d: int, f) -> str:
    """조건표의 '다음 발표' 칸: 최근 24개월 변동으로 볼 때 닿을 수 있는지."""
    if j is None:
        return ""
    if j["state"] == "met":
        return "이미 충족"
    if j["state"] == "unknown":
        return "변동폭 자료 없음"
    u = "%p" if f.unit == "%" else f.unit
    per = {"주": "한 주", "월": "한 달", "분기": "한 분기"}[j["step"]]
    if j["next"]:
        return f"가능({per} 최대 {num(j['max1'], d, u)} 움직임)"
    return f"한 번으로는 어려움({per} 최대 {num(j['max1'], d, u)}, 3개월 최대 {num(j['max3m'], d, u)})"


def calendar_vm(fs: FactSheet, meta: dict) -> tuple[list[dict], bool, str]:
    """(일정, 다음 주요 일정인가, 창의 시작일). 발행일 기준 창이 없던 예전 회차가 빈칸이면 발행일로 다시 고른다."""
    cal = fs.extras.get("calendar") or {}
    if cal.get("upcoming"):
        return cal["upcoming"], False, cal.get("publish_date", "")
    pub = cal.get("publish_date") or str(meta.get("generated", ""))[:10] or fs.data_date
    if cal.get("publish_date"):
        return cal.get("next", []), True, pub
    from datetime import date as _d
    src = kcal.load()
    ev = kcal.upcoming(_d.fromisoformat(pub), src)
    return (ev, False, pub) if ev else (kcal.following(_d.fromisoformat(pub), src), True, pub)


def deep_charts(name: str, ex: dict, fs: FactSheet) -> list[str]:
    out = []
    pb = ex.get("pbr_band")
    d3 = fs.get("D03")
    if pb and pb.get("values"):
        pos = (d3.context.get("band_pos") if d3 else None) or "위치 산출 불가"
        title = f"{name} 섹터 PBR은 {pb['labels'][0][:4]}년 이후 분기말 분포의 {pos}에 있다"
        out.append(charts.line_chart(
            "chart-pbr-band", title,
            "단위 배, 분기말 값(이번 분기는 기준일 값) · 음영 = 25~75% 구간 · 회색 점선 = 중앙값",
            f"자료: KRX 시가총액 ÷ DART 분기말 자본총계(코드 계산), 기준일 {fs.data_date}",
            [{"series": [charts.ser(f"{name} 섹터 PBR", "PBR", "배", 1, pb["labels"], pb["values"])],
              "baseline": charts.flat("중앙값", "중앙", "배", 1, pb["labels"], pb["p50"]),
              "band": (pb["p25"], pb["p75"])}]))
    br, d16 = ex.get("pbr_bridge"), fs.get("D16")
    if br and d16 is not None and d16.kind != "missing":
        c = d16.context
        way = "내려왔다" if br["to"] < br["from"] else "올라왔다"
        title = (f"{name} 섹터 PBR은 {br['from_q']} 말 {num(br['from'], 1, '배')}에서 {num(br['to'], 1, '배')}로 {way}. "
                 f"시가총액은 {num(c['cap_chg_pct'], 1, '%', sign=True)}, 자본총계는 {num(c['equity_chg_pct'], 1, '%', sign=True)} 변했다")
        out.append(charts.bridge_chart(
            "chart-pbr-bridge", title, "단위 배 · 로그 비율로 나눠 두 몫을 더하면 전체 변화와 같다",
            f"자료: KRX 시가총액 ÷ DART 분기말 자본총계(코드 계산), 기준일 {fs.data_date}", "배", 1,
            [(f"{br['from_q']} 말", br["from"], True), ("시가총액 몫", br["cap"], False), ("자본총계 몫", br["equity"], False), ("현재", br["to"], True)]))
    op = ex.get("opm")
    d7 = fs.get("D07")
    if op and op.get("values") and d7 is not None and d7.kind != "missing":
        pr = d7.context.get("pct_rank")
        rank = ("최고치다" if pr is not None and pr >= 1 else
                f"백분위 {num(pr * 100 if pr is not None else None, 0)}{ida(num(pr * 100 if pr is not None else None, 0))}")
        title = f"{name} 섹터 영업이익률은 {d7.as_of} {fmt(d7)}로 {op['labels'][0][:4]}년 이후 {rank}"
        out.append(charts.line_chart(
            "chart-opm", title, "단위 %, 분기 · 회색 점선 = 전체 기간 중앙값",
            f"자료: DART 분기 재무(연결 우선) 합산, 코드 계산, 기준 {d7.as_of}",
            [{"series": [charts.ser(f"{name} 섹터 영업이익률", "이익률", "%", 1, op["labels"], op["values"])],
              "baseline": charts.flat("중앙값", "중앙", "%", 1, op["labels"], op["median"])}]))
    exc, rs = ex.get("chart") or {}, ex.get("rs") or {}
    if exc.get("export_yoy") and rs.get("values"):
        last = exc["export_yoy"][-1]
        title = f"메모리 수출은 {exc['labels'][-1]} 전년 대비 {num(last, 1, '%', sign=True)}, 아래는 같은 기간 섹터 상대강도다"
        out.append(charts.line_chart(
            "chart-export-rs", title, "위: 메모리(HS 854232) 수출 전년동월비(%) · 아래: 바스켓 상대강도(코스피 대비, 첫 달 = 100)",
            f"자료: 관세청(확정치, 익월 중순 갱신), KRX 시가총액 가공, 기준일 {fs.data_date}",
            [{"series": [charts.ser("메모리 수출 전년동월비", "수출", "%", 1, exc["labels"], exc["export_yoy"])],
              "baseline": charts.flat("기준 0%", "기준", "%", 0, exc["labels"], 0.0)},
             {"series": [charts.ser(f"{name} 상대강도", "상대강도", "", 1, rs["labels"], rs["values"])],
              "baseline": charts.flat("기준 100", "기준", "", 0, rs["labels"], 100.0)}]))
    return [c for c in out if c]


def flows_vm(fs: FactSheet) -> dict:
    rows = []
    for f in fs.facts:
        if not f.id.startswith("F"):
            continue
        rows.append({"fid": f.id, "name": f.label.replace(" 주식 순매수(월간)", ""), "as_of": f.as_of or "—",
                     "now": fmt(f, sign=True), "cls": chg_cls(f.value if isinstance(f.value, (int, float)) else None),
                     "prev": fmt(f, "prev", sign=True), "s3": fmt(f, "sum_3m", sign=True), "s12": fmt(f, "sum_12m", sign=True),
                     "missing": f.kind == "missing"})
    chart = ""
    fl = {r["fid"]: r for r in fs.extras.get("flows", [])}
    if "F01" in fl and fs.get("F01") is not None and fs.get("F01").kind != "missing":
        r, f1 = fl["F01"], fs.get("F01")
        s12 = f1.context.get("sum_12m")
        title = (f"외국인은 {f1.as_of}에 {num(abs(f1.value), 1, '조원')} {f1.context.get('direction')}했고, "
                 f"12개월 누적은 {num(s12, 1, '조원', sign=True)}{ida(num(s12, 1, '조원', sign=True))}")
        chart = charts.bar_chart("chart-flows", title, "단위 조원, 월간 순매수(빨강 = 순매수, 파랑 = 순매도), 최근 12개월",
                                 f"자료: 한국거래소(ECOS 901Y055 재수록) 가공, 기준 {f1.as_of}", "외국인 순매수", "조원", 1,
                                 list(zip(r["labels"], r["values"])))
    return {"rows": rows, "chart": chart, "has": any(not r["missing"] for r in rows)}


HEAT_STEPS = {"1w": (3, 6), "1m": (6, 12), "3m": (10, 20), "ytd": (20, 40)}   # 2·3단계로 올라가는 초과수익 %p
HEAT_COLS = (("1w", "1주"), ("1m", "1개월"), ("3m", "3개월"), ("ytd", "연초 이후"))


def heat_level(excess: float | None, steps: tuple[float, float]) -> str:
    """코스피 대비 초과수익 → 히트맵 칸 단계(up1~3 빨강 앞섬, dn1~3 파랑 뒤짐).
    표시값(소수 1자리)이 0인 칸만 flat이고, 0이 아니면 최소 1단계 색을 칠한다."""
    if excess is None or round(excess, 1) == 0:
        return "flat"
    lvl = 1 + sum(abs(excess) >= t for t in steps)
    return ("up" if excess > 0 else "dn") + str(lvl)


def heat_rows(fs: FactSheet) -> list[dict]:
    """섹터 로테이션 히트맵: 칸 색 = 같은 기간 코스피 대비 초과수익, 칸 글자 = 기간 수익률과 초과수익(%p).
    코스피 행을 맨 위에 두고, 업종은 1주 초과수익이 큰 순서로 정렬한다."""
    rows = fs.extras.get("heatmap", [])
    if not rows:
        return []
    bench, sectors = rows[0], rows[1:]

    def ex(r: dict, k: str) -> float | None:
        return None if r.get(k) is None or bench.get(k) is None else r[k] - bench[k]

    sectors = sorted(sectors, key=lambda r: (ex(r, "1w") is None, -(ex(r, "1w") or 0)))
    out = []
    for r in [bench] + sectors:
        is_b = r is bench
        cells = []
        for k, lab in HEAT_COLS:
            e = None if is_b else ex(r, k)
            cells.append({"key": k, "v": num(r.get(k), 1, "%", sign=True), "lab": lab,
                          "ex": None if is_b else num(e, 1, "%p", sign=True),
                          "lvl": "bench" if is_b else heat_level(e, HEAT_STEPS[k]),
                          "rlvl": heat_level(r.get(k), HEAT_STEPS[k])})   # 기간 수익률 보기의 칸 색
        z = r.get("z")
        zl = "flat" if z is None else heat_level(z, (1.0, 2.0))
        out.append({"name": r["name"], "fid": r["fid"], "cells": cells, "z": num(z, 1, sign=True), "zlvl": zl,
                    "bench": is_b, "mid": 5 < len(out) <= len(sectors) - 5})   # 휴대폰: 위 5개·아래 5개 먼저
    return out


def kpis(fs: FactSheet) -> list[dict]:
    g = {f.id: f for f in fs.facts}
    out = []
    for fid, lab, key, kunit in (("S01", "코스피 주간", "1m", "1개월"), ("M02", "국고채 3년", "chg_bp", "주간"),
                                 ("M05", "원/달러", "chg_pct", "주간"), ("M08", "소비자물가(전년비)", "prev", "직전"),
                                 ("F01", "외국인 순매수(월간)", "sum_12m", "12개월 누적")):
        f = g.get(fid)
        if not f or f.kind == "missing":
            continue
        c = f.context.get(key)
        if key == "chg_bp":
            sub, cls = f"{kunit} {num(c, 0, 'bp', sign=True)}", chg_cls(c)
        elif key == "chg_pct":
            sub, cls = f"{kunit} {num(c, 1, '%', sign=True)}", chg_cls(c)
        elif key == "1m":
            sub, cls = f"{kunit} {num(c, 1, '%', sign=True)}", chg_cls(c)
        elif key == "sum_12m":
            sub, cls = f"{kunit} {num(c, 1, '조원', sign=True)}", chg_cls(c)
        else:
            sub, cls = f"{kunit} {num(c, 1, '%')}", ""
        src = f"{f.source} · 기준 {f.as_of}" + (" · 이번 주 발표" if f.released_this_week and f.kind in ("macro", "flow") else "")
        value = fmt(f, sign=fid in ("S01", "F01"))
        out.append({"label": lab, "value": value, "sub": sub, "cls": cls, "src": src, "fid": fid})
    return out


def limits(fs: FactSheet, meta: dict) -> list[str]:
    out = ["투자자별 수급은 한국거래소가 작성해 ECOS에 다시 싣는 **월간** 자료만 쓴다. KRX OPEN API에는 투자자별 매매 API가 없어 주간·업종·종목(반도체 바스켓) 수급은 싣지 않는다."]
    cal = fs.extras.get("calendar") or {}
    for w in cal.get("warnings", []):
        out.append(w.replace(" — ", ". ").rstrip(".") + ".")
    out.append("시장 예상치(컨센서스)는 무료 공식 출처가 없어 일정 표에 넣지 않는다. 산업통상부 수출입동향·관세청 확정치는 공식 발표 일정표를 찾지 못했고, 국가데이터처의 2027년 보도계획은 아직 공개되지 않아(2026-12-24 확인) 일정 표에 없다.")
    out.append("단가 대용치(수출 금액 ÷ 중량)는 제품 구성 변화에도 움직이며 실제 판가가 아니다.")
    missing = {k: v for k, v in fs.sources.items() if v != "ok"}
    if missing:
        out.append("이번 회차 수집 상태: " + "; ".join(f"{k} — {v}" for k, v in missing.items()) + ".")
    return out


def _env() -> Environment:
    env = Environment(loader=FileSystemLoader(ROOT / "templates"), autoescape=True)
    return env


def partial(name: str, **kw: str) -> str:
    s = (ROOT / "vendor/research-ui/v2/partials" / name).read_text(encoding="utf-8").rstrip("\n")
    for k, v in kw.items():
        s = s.replace("{{" + k + "}}", v)
    if "{{" in s:
        raise ValueError(f"unfilled template token in {name}")
    return s


# 본문 숫자 정리(LLM 서술 포함): 하이픈 마이너스 → U+2212, 소수점 있는 4자리 이상 금액 → 천 단위 쉼표.
_MINUS_RE = re.compile(r"(?<![\w\-\u2212./:])-(?=\d)")
_THOUSANDS_RE = re.compile(r"(?<![\d.,])(\d{4,})(\.\d+)(?=\s*(?:원|조|억|만|달러|엔|위안|bp|%|배|p))")


def tidy_text(page: str) -> str:
    out, skip = [], False
    for part in re.split(r"(<[^>]+>)", page):
        if part.startswith("<"):
            m = re.match(r"</?([a-zA-Z0-9]+)", part)
            if m and m.group(1).lower() in ("script", "style"):
                skip = not part.startswith("</")
            out.append(part)
        elif skip:
            out.append(part)
        else:
            out.append(tidy_plain(part))
    return "".join(out)


def tidy_plain(text: str) -> str:
    """보이는 글(요약 복사용 일반 텍스트 포함)의 숫자 표기 정리."""
    text = _MINUS_RE.sub("\u2212", text)
    return _THOUSANDS_RE.sub(lambda m: f"{int(m.group(1)):,}{m.group(2)}", text)


HUB = "https://jihokim1108.github.io"
US_URL = HUB + "/us-market-council/"
# 투자 분석(한국 시장)과 포트폴리오는 이동 바가 다르다
MARKET_TABS = (("report", "index.html", "주간 보고서"), ("explore", "explore.html", "경제지표"), ("history", "history.html", "지난 보고서"))
PORTFOLIO_TABS = (("pf", HUB + "/portfolio/", "내 비중"), ("performance", "performance.html", "성과와 검증"), ("decisions", "decisions.html", "지난 비중"))


def bar(kind: str, items: list[tuple[str, str]], base: str = "", has: tuple[str, ...] = ("report", "explore", "history")) -> str:
    """공통 이동 바(research-ui .ru-bar): 왼쪽 시장과 페이지 탭, 오른쪽 이 페이지의 목차."""
    pf = kind in ("performance", "decisions")
    tabs = PORTFOLIO_TABS if pf else [t for t in MARKET_TABS if t[0] in has]
    li = "".join(f'<li><a href="{url if url.startswith("http") else base + url}"{CUR if k == kind else ""}>{lab}</a></li>' for k, url, lab in tabs)
    ol = "".join(f'<li><a href="#{i}">{html.escape(lab)}</a></li>' for i, lab in items)
    jump = f'<details class="ru-jump"><summary><span class="ru-jump-now">목차</span></summary><ol>{ol}</ol></details>' if len(items) > 1 else ""
    market = "" if pf else f'<div class="ru-market" role="group" aria-label="시장"><a href="{base}index.html" aria-current="true">한국</a><a href="{US_URL}">미국</a></div>'
    return f'<nav class="ru-bar" aria-label="{"포트폴리오" if pf else "투자 분석"}"><div class="ru-bar-in ru-wrap">{market}<ul class="ru-tabs">{li}</ul>{jump}</div></nav>'


def header(kind: str = "report") -> str:
    pf = kind in ("performance", "decisions")
    return partial("site-header.html", CUR_HOME="", CUR_PF=CUR if pf else "", CUR_INV="" if pf else CUR, CUR_APT="")


CUR = ' aria-current="page"'


def build_page(week_dir: Path, xp: str | None, cfg: dict, archive: list[dict], latest: bool,
               base: str = "", page_url: str = "", superseded: dict | None = None, held: dict | None = None,
               has: tuple[str, ...] = ("report", "explore", "history")) -> str:
    fs = FactSheet.load(week_dir / "factsheet.json")
    secs = md_to_sections((week_dir / "report.md").read_text(encoding="utf-8"))
    vr = json.loads((week_dir / "verify.json").read_text(encoding="utf-8"))
    meta = json.loads((week_dir / "meta.json").read_text(encoding="utf-8"))
    thesis = th_mod.flat(th_mod.load(week_dir / "thesis.json"))
    fn = Footnotes(fs)
    summ = summary_parts(secs.get("summary", ""))

    def fold(md: str) -> tuple[str, list[dict]]:
        lead, rest = brief.split_lead(md)
        return fn.html(lead), [{"title": t, "html": fn.html(b)} for t, b in rest]

    groups = th_mod.load(week_dir / "thesis.json")
    concl_html = fn.inline(summ["concl"]) if summ["concl"] else ""
    # 조건은 결론에서 떼어 목록으로 보인다. 예전 회차는 구조(thesis)에서 같은 문장을 만들고, 결론 원문은 접어서 남긴다.
    rules = summ["rules"] or th_mod.rule_lines(groups, fs)
    rules_html = [fn.inline(x) for x in rules]
    key_points = [fn.inline(b) for b in summ["bullets"]]
    review = [{"claim": f.label.split(": ", 1)[-1], "cond": f.context.get("condition", ""), "now": fmt(f),
               "res": f.context.get("triggered") or f.context.get("status", ""), "data": f.context.get("data", ""),
               "fn": fn.single(f.id)} for f in fs.facts if f.id.startswith("T")]
    review_html = fn.html(split_heading(secs.get("review", ""), SECTION_TITLES["review"])[1])
    macro_head, macro_body = split_heading(secs.get("macro", ""), SECTION_TITLES["macro"])
    macro_lead, macro_folds = fold(macro_body)
    macro = [{"label": f.label, "now": fmt(f), "prev": fmt(f, "prev_week" if "prev_week" in f.context else "prev"),
              "basis": ("주간 비교" if "prev_week" in f.context else (f.as_of or "—")),
              "rel": (("결정 " if f.release_basis == "결정일" else "발표 ") + f.released_at) if f.released_at and "prev_week" not in f.context
              else ("" if "prev_week" in f.context else shown_basis(f)),
              "new": f.released_this_week and "prev_week" not in f.context, "fn": fn.single(f.id),
              "missing": f.kind == "missing"} for f in fs.facts if f.id.startswith("M")]
    flows = flows_vm(fs)
    for r in flows["rows"]:
        r["fn"] = fn.single(r["fid"])
    sector_head, sector_body = split_heading(secs.get("sector", ""), SECTION_TITLES["sector"])
    sector_lead, sector_folds = fold(sector_body)
    heat = heat_rows(fs)
    for h in heat:
        h["fn"] = fn.single(h["fid"])
    deeps = []
    deep_md = [(k, v) for k, v in secs.items() if k.startswith("deep")]
    for i, (k, v) in enumerate(deep_md):
        ex = fs.extras.get("deep", [{}])[i] if i < len(fs.extras.get("deep", [])) else {}
        dp = deep_parts(v)
        lead, folds = fold(dp["body"])
        stocks = [{**s, "pbr": num(s.get("pbr"), 1, "배"), "per": num(s.get("per"), 1, "배"), "opm": num(s.get("opm"), 1, "%"),
                   "op_yoy": num(s.get("op_yoy"), 1, "%", sign=True), "fn": fn.single(s["fid"])} for s in ex.get("stocks", [])]
        deeps.append({"key": k.split(":")[-1], "title": dp["title"], "stance": dp["stance"],
                      "stance_cls": STANCE_CLS.get(dp["stance"], "stance-none"), "lead": lead, "folds": folds,
                      "stocks": stocks, "charts": deep_charts(ex.get("name", "섹터"), ex, fs)})
    checks = brief.check_rows(fs, thesis, fmt, num, reach_text)
    for c in checks:
        c["fn"] = fn.marker(c["fids"]) if c["fids"] else "—"
    sector_name = re.sub(r"^심층:\s*", "", deeps[0]["title"]) if deeps else ""
    stance = deeps[0]["stance"] if deeps else ""
    if not stance:
        checks, rules_html = [], []
    split = bool(rules) and not summ["rules"] and stance
    answer = f"{sector_name} 시각은 {stance}{ida(stance)}." if split else concl_html
    prev = brief.previous(week_dir)
    cal = fs.extras.get("calendar") or {}
    cal_rows = []
    events, cal_next, cal_from = calendar_vm(fs, meta)
    for e in events:
        prior = ", ".join(f"{p['label']} {p['display']}({p['as_of']})" for p in e.get("prior", [])) if e.get("prior") else ""
        if not prior:
            ps = []
            for fid in e.get("related_anchor_ids") or []:
                f = fs.get(fid)
                if f is not None and f.kind != "missing":
                    ps.append(f"{f.label} {fmt(f)}({f.as_of})")
            prior = ", ".join(ps)
        cal_rows.append({"when": e["when_ko"], "event": e["event_ko"], "scope": e.get("scope", ""), "prior": prior or "—",
                         "src": e["source_url"], "note": e.get("note_ko", "")})
    _, risk_body = split_heading(secs.get("risk", ""), SECTION_TITLES["risk"])
    risk_html = fn.html(risk_body)
    summary_text = tidy_plain("\n".join([summ["title"]] + [f"- {plain(b)}" for b in summ["bullets"]] +
                             ([f"결론: {plain(summ['concl'])}"] if summ["concl"] else []) +
                             [f"조건: {plain(x)}" for x in summ["rules"]] + [page_url or SITE_URL]))
    sources = ("<ul><li>한국거래소 KRX OPEN API(업종지수·종목 시가총액, 가공값만 게시)</li><li>한국은행 ECOS(금리·환율·물가·경기, "
               "투자자별 주식거래는 한국거래소 작성 자료의 ECOS 재수록본)</li><li>관세청 수출입 무역통계(공공데이터포털)</li>"
               "<li>금융감독원 DART(분기 재무)</li><li>일정: 한국은행 금융통화위원회·국가데이터처 보도계획·미국 연준·BLS 공식 일정표</li></ul>"
               "<p>원천 데이터는 게시하지 않는다.</p>")
    gen = (f"<p>데이터 기준 {html.escape(fs.data_date)} · 생성 {html.escape(meta['generated'])} · 작성 {html.escape(meta['writer'])} · "
           f"비평 {html.escape(meta['critic'])}</p><p>검증(코드): 숫자 대조 {vr['numbers_ok']}/{vr['numbers_checked']} · "
           f"시점 대조 · 문체 검사 · 재작성 후에도 남은 문장은 Fact 기반 문장으로 대체</p>")
    return tidy_text(brief.gloss(_env().get_template("report.html.j2").render(
        fs=fs, meta=meta, summ=summ, key_points=key_points, answer_html=answer, concl_full=concl_html if split else "", rules_html=rules_html,
        stance=stance, stance_cls=STANCE_CLS.get(stance, "stance-none"), sector_name=sector_name, head_facts=brief.headline_facts(fs, num),
        changes=brief.changes(fs, week_dir, stance, sector_name, num), prev_week=prev.name if prev else "",
        checks=checks, has_reach=any(c["reach"] for c in checks), risk_titles=[x for x in map(plain, brief.list_titles(risk_body)) if not any(x == c["label"] for c in checks)],
        heat_opt=("1m", "ytd"), held=held, review=review, has_dec="performance" in has, has_explore="explore" in has, xp=xp, has_history="history" in has,
        bar=bar("report" if latest else "history", report_items(stance, sector_name, "history" in has, bool(xp)), base, has),
        review_html=review_html, macro=macro, macro_head=macro_head, macro_lead=macro_lead, macro_folds=macro_folds, flows=flows,
        sector_head=sector_head, sector_lead=sector_lead, sector_folds=sector_folds, heat=heat, heat_cols=HEAT_COLS, deeps=deeps, cal_rows=cal_rows, cal=cal,
        cal_next=cal_next, cal_from=cal_from,
        risk_html=risk_html, limits=[fn.html(x).replace("<p>", "").replace("</p>", "") for x in limits(fs, meta)],
        cfg=cfg, archive=archive, latest=latest,
        base=base, page_url=page_url, summary_text=summary_text, correction=meta.get("correction"), superseded=superseded,
        ru_head=partial("head.html", ASSET=base + UI_REL),
        ru_header=header(),
        ru_footer=partial("site-footer.html", SOURCES=sources, DISCLAIMER=f"<p>{html.escape(cfg['disclaimer'])}</p>", GENERATED=gen),
        order_ids=ORDER_IDS,
    )))


def report_items(stance: str, sector: str, has_history: bool, chart: bool = False) -> list[tuple[str, str]]:
    return [("report-head", "이번 주 요약")] + ([("sec-chart", "주가와 수출")] if chart else []) + ([("sec-review", "조건 점검")] if stance else []) + [
        ("sec-macro", "금리·환율·물가"), ("sec-flows", "투자자별 매매"), ("sec-sector", "업종"), ("sec-deep", sector or "심층"),
        ("sec-calendar", "다음 주 일정"), ("sec-risk", "체크리스트"), ("sec-limits", "자료의 한계")] + ([] if has_history else [("sec-archive", "지난 보고서")])


def _list_page(kind: str, title: str, desc: str, cfg: dict, has: tuple[str, ...], **kw) -> str:
    return tidy_text(_env().get_template("history.html.j2").render(
        kind=kind, title=title, desc=desc, page_url=f"{SITE_URL}{kind}.html", bar=bar(kind, [], "", has), ru_head=partial("head.html", ASSET=UI_REL),
        ru_header=header(kind), ru_footer=partial("site-footer.html", SOURCES="<p>각 회차의 출처는 그 회차 페이지에 있습니다.</p>",
                                                  DISCLAIMER=f"<p>{html.escape(cfg['disclaimer'])}</p>", GENERATED="<p>매주 토요일에 갱신합니다.</p>"), **kw))


def history_page(archive: list[dict], cfg: dict, has: tuple[str, ...]) -> str:
    return _list_page("history", "지난 보고서", "한국 주간 보고서 목록", cfg, has, archive=archive)


def decisions_page(decisions: list[dict], current: dict, cfg: dict, has: tuple[str, ...]) -> str:
    from . import decide

    seg = lambda t: [{"id": a, "v": t[a], "t": num(t[a], 0 if float(t[a]).is_integer() else 1, "%")} for a in decide.NAMES]  # noqa: E731
    row = lambda d, t: {"date": d, "seg": seg(t), "text": ", ".join(f"{decide.NAMES[s['id']]} {s['t']}" for s in seg(t))}  # noqa: E731
    return _list_page("decisions", "지난 비중", "달마다 정한 비중 기록", cfg, has, names=list(decide.NAMES.items()),
                      decisions=[row(d["date"], d["target"]) for d in decisions], past=[row(h["month"], h["target"]) for h in reversed(current.get("history", []))])


def explorer_page(xp: str, cfg: dict, has: tuple[str, ...] = ("report", "explore", "history")) -> str:
    """경제지표 비교 화면. 차트는 미국 페이지와 같은 research-ui explorer.js가 그린다."""
    return tidy_text(_env().get_template("explore.html.j2").render(
        xp=xp, bar=bar("explore", [("xp", "비교 차트"), ("sec-all", "전체 지표")], "", has), ru_head=partial("head.html", ASSET=UI_REL), ru_header=header(),
        ru_footer=partial("site-footer.html", SOURCES="<p>한국은행 ECOS, 관세청 수출입 무역통계, FRED(미국 금리). 경기 수축기는 통계청 기준순환일입니다.</p>",
                          DISCLAIMER=f"<p>{html.escape(cfg['disclaimer'])}</p>", GENERATED="<p>보고서를 발행할 때 함께 갱신합니다.</p>")))


MOVED = {"report.html": ("index.html", "주간 보고서")}      # 2026-12-30 메뉴를 바꾸기 전 주소


def moved_page(to: str, label: str) -> str:
    return (f'<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8"><title>{label}</title><link rel="canonical" href="{SITE_URL}{to}">'
            f'<meta http-equiv="refresh" content="0; url={to}"><script>location.replace("{to}"+location.hash)</script></head><body><p><a href="{to}">{label}</a></p></body></html>')


def check_explorer(page: str) -> list[str]:
    out = [f"missing #{i}" for i in ("site-header", "xp", "xp-data", "sec-all", "site-footer") if f'id="{i}"' not in page]
    if "{{" in page or "Traceback" in page:
        out.append("internal text on page")
    if shell_dom.skeleton(page) != shell_skeleton():
        out.append("site header/footer structure differs from the shared research-ui partials (RV-16)")
    return out


def latest_json(week_dir: Path, held: dict | None = None) -> dict:
    meta = json.loads((week_dir / "meta.json").read_text(encoding="utf-8"))
    s = summary_parts(md_to_sections((week_dir / "report.md").read_text(encoding="utf-8")).get("summary", ""))
    mock = meta.get("mock_data") or meta.get("mock_llm")
    title = html.unescape(s["title"]) + (" — 테스트 데이터(mock), 공개용 아님" if mock else "")
    return {"title": title, "date": meta["data_date"], "label": f"한국 주간 전략 · {week_dir.name}",
            "summary": plain(s["concl"]) if s["concl"] else "", "url": SITE_URL,
            **brief.latest_facts(week_dir, FactSheet.load(week_dir / "factsheet.json"), num),
            "published": meta["generated"][:10], "corrected": bool(meta.get("correction")),
            **({"hold": {"week": held["week"], "reason": held["reason"], "at": held["at"]}} if held else {})}


def _archive_entry(p: Path, superseded_of: str | None = None) -> dict:
    m = json.loads((p / "meta.json").read_text(encoding="utf-8"))
    s = summary_parts(md_to_sections((p / "report.md").read_text(encoding="utf-8")).get("summary", ""))
    return {"week": p.name if not superseded_of else superseded_of, "slug": p.name, "title": html.unescape(s["title"]),
            "date": m["data_date"], "corrected": bool(m.get("correction")), "superseded": bool(superseded_of)}


def build_site(reports_dir: Path, site: Path, explorer: dict | None, cfg: dict) -> None:
    from . import decide, decision_page

    site.mkdir(parents=True, exist_ok=True)
    (site / "w").mkdir(exist_ok=True)
    explorer = explorer or indicators.saved()          # 새로 받지 않았으면 저장해 둔 값
    weeks = sorted((p for p in reports_dir.glob("*-W*") if (p / "report.md").exists()), reverse=True)
    # 정정 전 버전: reports/_superseded/<주>-v<n>/ (정정 재발행 때 원본을 옮겨 둔 것)
    old = sorted((p for p in (reports_dir / "_superseded").glob("*-W*-v*") if (p / "report.md").exists()), reverse=True) \
        if (reports_dir / "_superseded").exists() else []
    held = hold.active(reports_dir, weeks[0].name if weeks else None)
    archive = []
    for p in weeks:
        archive.append(_archive_entry(p))
        for o in old:
            if o.name.rsplit("-v", 1)[0] == p.name:
                archive.append(_archive_entry(o, superseded_of=f"{p.name} 정정 전({o.name.rsplit('-v', 1)[1]}판)"))
    dec = decide.read(reports_dir)
    has = ("report",) + (("explore",) if explorer else ()) + ("history",) + (("performance",) if dec else ())
    xp = indicators.dump(indicators.payload(explorer, (dec or {}).get("month"))) if explorer else None
    for i, p in enumerate(weeks):
        sub = build_page(p, None, cfg, archive, latest=False, base="../", page_url=f"{SITE_URL}w/{p.name}.html", has=has)
        (site / "w" / f"{p.name}.html").write_text(sub, encoding="utf-8")
        if i == 0:
            page = build_page(p, xp, cfg, archive, latest=True, base="", page_url=SITE_URL, held=held, has=has)
            (site / "index.html").write_text(page, encoding="utf-8")
            for name, (to, label) in MOVED.items():
                (site / name).write_text(moved_page(to, label), encoding="utf-8")
            if dec:
                (site / "performance.html").write_text(decision_page.performance(dec, has), encoding="utf-8")
                (site / "decision.json").write_text(json.dumps(decision_page.public(dec, p, held), ensure_ascii=False), encoding="utf-8")
                log = sorted((reports_dir / "decisions").glob("*.json"), reverse=True)
                (site / "decisions.html").write_text(decisions_page([json.loads(x.read_text(encoding="utf-8")) for x in log], dec, cfg, has), encoding="utf-8")
            if xp:
                (site / "explore.html").write_text(explorer_page(xp, cfg, has), encoding="utf-8")
            (site / "latest.json").write_text(json.dumps(latest_json(p, held), ensure_ascii=False, indent=1), encoding="utf-8")
    for o in old:
        current = o.name.rsplit("-v", 1)[0]
        sup = {"current": f"../w/{current}.html", "week": current}
        page = build_page(o, None, cfg, archive, latest=False, base="../", page_url=f"{SITE_URL}w/{o.name}.html", superseded=sup, has=has)
        (site / "w" / f"{o.name}.html").write_text(page, encoding="utf-8")
    (site / "history.html").write_text(history_page(archive, cfg, has), encoding="utf-8")
    dst = site / UI_REL
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(ROOT / "vendor/research-ui/v2", dst, ignore=shutil.ignore_patterns("README.md", "partials"))
    (site / "static").mkdir(exist_ok=True)
    shutil.copy(ROOT / "templates/site.css", site / "static/site.css")
    shutil.copy(ROOT / "templates/chart-tip.js", site / "static/chart-tip.js")
    shutil.copy(ROOT / "templates/heat-toggle.js", site / "static/heat-toggle.js")
    (site / ".nojekyll").write_text("", encoding="utf-8")


REQUIRED_IDS = ["site-header", "report-head", "sec-macro", "sec-flows", "sec-sector", "sec-deep",
                "sec-calendar", "sec-risk", "sec-limits", "site-footer"]


def check_page(page: str) -> list[str]:
    """필수 섹션 존재·순서, 본문 내 연속 근거 ID 0건, 미검증 표시 0건."""
    problems = [f"missing #{i}" for i in REQUIRED_IDS if f'id="{i}"' not in page]
    pos = [page.find(f'id="{i}"') for i in ORDER_IDS if f'id="{i}"' in page]
    if pos != sorted(pos):
        problems.append("section order differs from ORDER_IDS")
    body = re.sub(r'<span class="ru-fn-pop".*?</span></span></span>|<ol class="ru-fn-list".*?</ol>|<script.*?</script>', "", page, flags=re.S)
    if re.search(r"\[[MSDTFE]\d{2}\]", body) or re.search(r"(?:[MSDTFE]\d{2}\s*){2,}", re.sub(r"<[^>]+>", " ", body)):
        problems.append("raw evidence IDs in body text")
    if re.search(r"<p\b[^>]*>(?:(?!</p>).)*?<(?:ol|ul|li|div|table|section|h[1-6])\b", page, flags=re.S):
        problems.append("block element inside a paragraph (parser would split it)")
    if "미검증" in page:
        problems.append("unverified mark on page")
    vis = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)\b.*?</\1>|<div class=\"ru-sr\">.*?</div>", " ", page, flags=re.S)))
    if re.search(r"(?<![\w\-])-\d", vis):
        problems.append("ASCII hyphen used as minus sign in visible text")
    if shell_dom.skeleton(page) != shell_skeleton():
        problems.append("site header/footer structure differs from the shared research-ui partials (RV-16)")
    if 'id="superseded"' not in page:
        from .verify import INTERNAL_RE
        if m := INTERNAL_RE.search(vis):
            problems.append(f"internal text on page: {m.group(0)}")
    if 'id="superseded"' not in page:          # 정정 전 보존본은 원문 그대로 두므로 문체 검사 대상이 아니다
        problems += style_page_problems(page)
    return problems


def style_page_problems(page: str) -> list[str]:
    """렌더 결과 단어 빈도(RV-14): 섹션마다 '가설' 1회, 불확실성 고지 문장 1개까지."""
    from .verify import HEDGE_RE, HYPO_RE, sentences
    body = re.sub(r'<(script|style)\b.*?</\1>|<span class="ru-fn-pop".*?</span></span></span>'
                  r'|<ol class="ru-fn-list".*?</ol>|<div class="ru-sr">.*?</div>', " ", page, flags=re.S)
    out = []
    for m in re.finditer(r'<section[^>]*id="(sec-[a-z-]+)"(.*?)</section>', body, re.S):
        text = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))
        hypo = len(HYPO_RE.findall(text))
        hedge = sum(1 for s in sentences(text) if HEDGE_RE.search(s))
        if hypo > 1 or hedge > 1:
            out.append(f"#{m.group(1)}: '가설' {hypo}회, 불확실성 고지 {hedge}문장 (섹션당 1회, RV-14)")
    return out


def shell_skeleton() -> list:
    """Header/footer skeleton of the vendored partials (identical to the hub's by hash check)."""
    return shell_dom.skeleton(shell_dom.fill_partials(partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV="", CUR_APT=""),
                                                      partial("site-footer.html", SOURCES="<p>x</p>",
                                                              DISCLAIMER="<p>x</p>", GENERATED="<p>x</p>")))
