"""한국 첫 화면. 문장과 숫자는 코드가 만들고, 반대 의견만 AI가 쓴다."""
from __future__ import annotations

import html
import json
import re

from . import charts, decide, longrun, render
from . import decide_backtest as bt_mod
from .factsheet import FactSheet

SITE_URL = render.SITE_URL
REQUIRED = {"index": ["sec-mix", "sec-flip", "sec-chip", "sec-week"], "performance": ["sec-record", "sec-drawdown", "sec-signals", "sec-live"]}
FIRST_MONTH = "2026-11"      # 첫 공개 결정의 근거 월. 그 전 달은 실제 결정이 아니라 계산값이다


def pct(v: float | None, d: int = 1, sign: bool = False) -> str:
    """12.0 → 12%, 7.5 → 7.5%, 없으면 —."""
    if v is None:
        return "—"
    return render.num(v, 0 if d == 0 or float(v).is_integer() else d, "%", sign=sign)


def month_ko(ym: str) -> str:
    return f"{int(ym[:4])}년 {int(ym[5:7])}월"


def headline(d: dict) -> str:
    cut = d["target"]["kr"] < d["base"]["kr"]
    return "한국 주식은 원래 몫의 절반만 담습니다" if cut else "한국 주식을 원래 몫대로 담습니다"


def answer(d: dict) -> str:
    g = d["gap"]["kr"]
    where = f"{month_ko(d['month'])} 말 코스피는 최근 10개월 평균보다 {pct(abs(g), 0)} {'낮습니다' if g < 0 else '높습니다'}."
    return f"{where} 전체 투자금에서 한국 주식 {pct(d['target']['kr'])}, 미국 주식 {pct(d['target']['us'])}가 이번 달 기준입니다."


def steps(d: dict) -> list[dict]:
    r, t, b = d["r12"], d["target"], d["base"]
    lead, other = ("한국", "미국") if r["kr"] > r["us"] else ("미국", "한국")
    lv, lo = (r["kr"], r["us"]) if lead == "한국" else (r["us"], r["kr"])
    out = [{"title": "주식 60, 국고채 25, 금 15에서 시작", "text": "한쪽이 크게 내릴 때 다른 쪽이 버티도록 나눈 비율입니다."},
           {"title": f"주식의 {d['kr_share']}%를 한국에", "text": f"지난 12개월 원화 수익률이 {lead} {pct(lv, 0, True)}, {other} {pct(lo, 0, True)}입니다. "
            f"앞선 쪽에 조금 더 담아 한국 몫은 {pct(b['kr'])}입니다."}]
    weak = [decide.NAMES[a] for a in ("kr", "us", "bond", "gold") if d["gap"][a] < 0]
    if weak:
        out.append({"title": f"{', '.join(weak)}은 절반으로" if weak[-1][-1] in "식금" else f"{', '.join(weak)}는 절반으로",
                    "text": f"가격이 최근 10개월 평균보다 낮은 자산은 몫의 절반을 현금으로 옮깁니다. 그래서 현금이 {pct(t['cash'])}입니다."})
    else:
        out.append({"title": "줄일 자산 없음", "text": "네 자산 모두 최근 10개월 평균보다 높아 현금으로 옮기지 않습니다."})
    return out


def flips(d: dict) -> list[dict]:
    f = d["flip"]
    if f["below"]:
        a = {"title": f"코스피가 지금보다 약 {pct(abs(f['move']), 0)} 오르면", "text": f"10개월 평균을 다시 넘습니다. 그 상태로 달이 끝나면 한국 주식을 {pct(d['base']['kr'])}로 되돌립니다."}
    else:
        a = {"title": f"코스피가 지금보다 약 {pct(abs(f['move']), 0)} 내리면", "text": f"10개월 평균 아래로 내려갑니다. 그 상태로 달이 끝나면 한국 주식을 {pct(d['base']['kr'] / 2)}로 줄입니다."}
    r = d["r12"]
    ahead, behind = ("한국", "미국") if r["kr"] > r["us"] else ("미국", "한국")
    b = {"title": f"12개월 수익률에서 {behind}이 {ahead}을 앞서면", "text": f"지금 차이는 {pct(abs(r['kr'] - r['us']), 0).replace('%', '%p')}입니다. 뒤집히면 주식 중 한국 몫을 {20 if ahead == '한국' else 40}%로 바꿉니다."}
    c = {"title": "판단은 한 달에 한 번", "text": "주중에 크게 움직여도 바꾸지 않습니다. 달이 끝난 뒤 첫 토요일에 다시 계산합니다."}
    return [a, b, c]


def _f(fs: FactSheet, fid: str):
    f = fs.get(fid)
    return None if f is None or f.kind == "missing" or f.value is None else f


def chip(d: dict, fs: FactSheet, has: tuple = ()) -> tuple[list[str], list[dict]]:
    s = d.get("chip_share")
    text = []
    if s:
        text.append(f"코스피 ETF만 사도 {pct(s, 0)}는 삼성전자와 SK하이닉스입니다. 여기에 반도체 종목을 더 사면 한 업종에 걸린 돈이 생각보다 커집니다.")
    text.append("수출 가격, 수출 금액, 주가 흐름을 합친 점수로 반도체를 늘리고 줄이는 방법도 시험했지만, 미리 정한 기준에 못 미쳤습니다. "
                "그래서 반도체 비중을 따로 권하지 않습니다. 대신 한국 주식 전체 몫 안에서 갖고, 내 돈이 얼마나 쏠렸는지 확인하는 데 집중합니다.")
    facts = []
    if s:
        facts.append({"label": "코스피 속 삼성전자·SK하이닉스", "value": pct(s, 0), "note": f"{d.get('chip_share_date')} 시가총액"})
    for fid, lab, note in (("M14", "메모리 수출", "1년 전보다"), ("D07", "반도체 4개사 영업이익률", ""), ("D03", "반도체 4개사 PBR", "")):
        f = _f(fs, fid)
        if f is None:
            continue
        if fid == "D07" and f.context.get("pct_rank") is not None:
            note = "2016년 이후 가장 높음" if f.context["pct_rank"] >= 1 else ""
        if fid == "D03" and f.context.get("band_pos"):
            note = "순자산의 몇 배에 거래되나"
        facts.append({"label": lab, "value": render.fmt(f, sign=fid == "M14"), "note": f"{note} · {f.as_of}".strip(" ·"),
                      "href": "report.html#sec-deep" if fid != "M14" else "explore.html?s=mem,up" if "explore" in has else ""})
    return text, facts


def signals(bt: dict) -> list[dict]:
    e, mix, r1, chip_t = bt["explore"], bt["mix"]["table"], bt["r1"]["table"], bt["chip"]
    p = lambda v: render.num(v * 100, 1, "%")  # noqa: E731
    m = lambda v: render.num(v, 1, "%", sign=True)  # noqa: E731
    f, c, x = e["foreign"]["next_1m"], e["cheap"]["next_12m"], e["chip_price"]["next_1m"]
    return [
        {"name": "코스피가 10개월 평균 아래면 줄이기", "use": "사용", "result": f"최대 손실이 {p(abs(r1['hold']['전체']['mdd']))}에서 {p(abs(r1['rule']['전체']['mdd']))}로 줄었고 수익률도 높았습니다."},
        {"name": "한국과 미국 중 앞선 쪽에 더 담기", "use": "사용", "result": f"연 수익률이 {p(mix['mix']['전체']['cagr'])}에서 {p(mix['tilt']['전체']['cagr'])}로 올랐지만, 최대 손실도 {p(abs(mix['mix']['전체']['mdd']))}에서 {p(abs(mix['tilt']['전체']['mdd']))}로 커졌습니다. 효과가 작습니다."},
        {"name": "반도체 수출과 주가 점수", "use": "안 씀", "result": f"점수가 높은 다음 달에 코스피보다 {m(chip_t['main']['on'])}p, 낮은 다음 달에 {m(chip_t['main']['off'])}p였습니다. 방향은 맞지만 우연일 가능성을 배제하지 못했습니다."},
        {"name": "반도체 수출 가격 상승", "use": "안 씀", "result": f"오르던 때와 내리던 때 모두 다음 달 코스피가 평균 {m(x['on'])}, {m(x['off'])}로 같았습니다." if round(x["on"], 1) == round(x["off"], 1) else f"다음 달 코스피는 오르던 때 {m(x['on'])}, 내리던 때 {m(x['off'])}였습니다."},
        {"name": "외국인이 사면 오른다", "use": "안 씀", "result": f"외국인이 산 다음 달 {m(f['on'])}, 판 다음 달 {m(f['off'])}로 거의 차이가 없었습니다."},
        {"name": "PER이 낮을 때 사기", "use": "안 씀", "result": f"이후 12개월은 {m(c['on'])}로, PER이 높을 때({m(c['off'])})보다 나았지만, 해마다 편차가 커서 확실하다고 보기 어렵습니다."},
    ]


def record(bt: dict) -> list[dict]:
    m = bt["mix"]["table"]
    rows = (("tilt", "이번 달 비중을 정하는 규칙", True), ("all_us", "같은 규칙, 주식은 전부 미국", False), ("kospi", "코스피만 보유", False), ("sp500_krw", "S&P 500만 보유", False),
            ("kr6040", "코스피 60, 국고채 40", False))
    return [{"name": n, "main": mk, "cagr": render.num(m[k]["전체"]["cagr"] * 100, 1, "%"), "mdd": render.num(m[k]["전체"]["mdd"] * 100, 1, "%")} for k, n, mk in rows]


def week_facts(fs: FactSheet, has: tuple = ()) -> list[dict]:
    out = []
    ex = lambda s: f"explore.html?s={s}" if "explore" in has else "report.html#sec-macro"  # noqa: E731
    href = {"S01": "report.html#sec-sector", "M05": ex("usd"), "M03": ex("ktb10"), "F01": "report.html#sec-flows"}
    for fid, lab, key, kd, ku, note in (("S01", "코스피 한 주", "3m", 1, "%", "3개월"), ("M05", "원/달러", "chg_pct", 1, "%", "한 주"),
                                        ("M03", "국고채 10년", "chg_bp", 0, "bp", "한 주"), ("F01", "외국인 순매수", "sum_12m", 1, "조원", "12개월 합계")):
        f = _f(fs, fid)
        if f is not None:
            c = f.context.get(key)
            tail = f" · {f.as_of}" if fid == "F01" else ""
            out.append({"label": lab, "value": render.fmt(f, sign=fid in ("S01", "F01")), "note": (f"{note} {render.num(c, kd, ku, sign=True)}" if c is not None else "") + tail, "href": href[fid]})
    return out


def now_drawdown(d: dict) -> dict:
    """근거 월까지 규칙을 적용했을 때, 지금 최고점보다 얼마나 내려와 있나(전체 비중 기준)."""
    m = bt_mod.monthly_avg(longrun.load(), decide.load_us())
    v = (1 + bt_mod.simulate(m[m.index <= d["month"]], bt_mod.mix_rule(tilt=True), 1, 0.002)).cumprod()
    x = v / v.cummax() - 1
    return {"now": round(float(x.iloc[-1]) * 100, 1), "worst": round(float(x.min()) * 100, 1), "month": x.index[-1]}


def dd_text(d: dict, n: dict) -> str:
    if n["now"] > -5:
        return f"과거에 이 규칙으로 가장 크게 잃은 때는 최고점보다 {pct(abs(n['worst']), 0)} 낮았습니다."
    tail = " 1996년 이후 가장 큰 손실입니다." if n["now"] <= n["worst"] else ""
    return f"이 규칙도 지금 손실 중입니다. {month_ko(n['month'])} 기준으로 최고점보다 {pct(abs(n['now']), 0)} 낮습니다.{tail}"


def _shell(kind: str, items: list, has: tuple, gen: str) -> dict:
    sources = ("<ul><li>한국은행 ECOS(코스피, 금리, 환율, 수출물가)</li><li>한국거래소 KRX OPEN API(한국거래소 통계정보, 가공값만 게시)</li><li>관세청 수출입 무역통계</li>"
               "<li>금융감독원 DART</li><li>미국 주식·금: Shiller 월자료, datasets/gold-prices</li></ul>")
    return {"bar": render.bar(kind, items, "", has), "ru_head": render.partial("head.html", ASSET=render.UI_REL),
            "ru_header": render.partial("site-header.html", CUR_HOME="", CUR_US="", CUR_KR=render.CUR, CUR_APT=""),
            "ru_footer": render.partial("site-footer.html", SOURCES=sources, DISCLAIMER="<p>투자 참고 자료이며 투자 권유가 아닙니다. 투자 결정과 결과의 책임은 투자자 본인에게 있습니다.</p>",
                                        GENERATED=f"<p>{html.escape(gen)}에 계산했습니다. 매주 토요일 자료를 새로 받고, 비중은 한 달에 한 번 바뀝니다.</p>")}


def build(d: dict, week_dir, has: tuple, held: dict | None) -> str:
    fs = FactSheet.load(week_dir / "factsheet.json")
    meta = json.loads((week_dir / "meta.json").read_text(encoding="utf-8"))
    rows = [{"id": a, "name": n, "v": d["target"][a], "now": pct(d["target"][a]), "prev": pct(d["prev_target"][a]),
             "gap": pct(d["gap"].get(a), 1, True)} for a, n in decide.NAMES.items()]
    ct, cf = chip(d, fs, has)
    ev, _, _ = render.calendar_vm(fs, meta)
    objections = [{k: re.sub(r"(\d)\.0%", r"\1%", v) for k, v in o.items()} for o in (d.get("contra") or {}).get("objections", [])]
    items = [("sec-mix", "비중과 이유"), ("sec-flip", "언제 바뀌나"), ("sec-chip", "반도체")] + ([("sec-contra", "틀릴 수 있는 이유")] if objections else []) + [("sec-week", "이번 주 숫자")]
    return render.tidy_text(render._env().get_template("decision.html.j2").render(
        d=d, title=headline(d), desc=answer(d), page_url=SITE_URL, rows=rows, steps=steps(d), flips=flips(d), chip_text=ct, chip_facts=cf, objections=objections,
        prev_label="지난달" if d["month"] > FIRST_MONTH else "지난달 계산값", dd_text=dd_text(d, now_drawdown(d)),
        week_facts=week_facts(fs, has), events=[{"when": e["when_ko"], "event": e["event_ko"]} for e in ev[:4]], held=held,
        **_shell("index", items, has, d["generated"])))


def performance(d: dict, has: tuple) -> str:
    bt = json.loads(decide.TEST_PATH.read_text(encoding="utf-8"))
    dd, r1, m, now = bt["drawdown"], bt["r1"]["table"], bt["mix"]["table"], now_drawdown(d)
    n = lambda k: render.num(abs(r1[k]["전체"]["mdd"]) * 100, 0, "%")  # noqa: E731
    p = lambda k, f, dg=1: render.num(abs(m[k]["전체"][f]) * 100, dg, "%")  # noqa: E731
    chart = charts.line_chart("chart-drawdown", f"코스피를 계속 들고 있으면 최대 {n('hold')}, 규칙대로면 {n('rule')}까지 내려갔다",
                              "그때까지의 최고점보다 얼마나 내려갔나(%, 분기마다 가장 나빴던 달)", "자료: 한국은행 ECOS, 코드 계산",
                              [{"series": [charts.ser("규칙대로", "규칙", "%", 0, dd["labels"], dd["rule"]),
                                           charts.ser("계속 보유", "보유", "%", 0, dd["labels"], dd["hold"])]}])
    lv = d.get("live")
    live = (f"{month_ko(lv['from'])}부터 {month_ko(lv['to'])}까지 이 비중은 {pct(lv['rule'], 1, True)}, 코스피는 {pct(lv['kospi'], 1, True)}, "
            f"S&P 500은 {pct(lv['sp500'], 1, True)}입니다." if lv else "2027년 1월부터 쌓입니다. 과거 검증보다 이 기록이 더 믿을 만한 시험입니다.")
    a, b = abs(dd["rule"][-1]), abs(dd["hold"][-1])
    kr = f"외환위기와 금융위기처럼 길게 내린 때는 손실을 크게 줄였습니다. 지금은 규칙대로 해도 최고점보다 {a:.0f}% 낮아, 계속 보유({b:.0f}%)와 " + \
         ("큰 차이가 없습니다. 짧고 급한 하락에는 늦게 반응하기 때문입니다." if b - a < 8 else "차이가 있습니다.")
    text = [f"S&P 500만 들고 있었다면 수익률은 더 높았지만, 가장 나빴을 때 {p('sp500_krw', 'mdd', 0)}를 잃었습니다. 이 규칙의 목적은 최고 수익이 아니라 크게 잃지 않고 계속 투자하는 것입니다.",
            "한국을 빼고 미국 주식만 담아도 수익률은 비슷했고 손실은 더 작았습니다. 한국 주식은 수익을 높이려는 것이 아니라 한 나라에 몰지 않으려고 넣습니다."]
    items = [("sec-record", "규칙의 성적"), ("sec-drawdown", "한국 주식만 보면"), ("sec-signals", "통한 신호, 안 통한 신호"), ("sec-live", "공개한 뒤의 성과")]
    return render.tidy_text(render._env().get_template("performance.html.j2").render(
        d=d, title=f"1996년부터 연 {p('tilt', 'cagr')}, 가장 크게 잃은 때 {p('tilt', 'mdd', 0)}", desc=dd_text(d, now), page_url=SITE_URL + "performance.html",
        signals=signals(bt), record=record(bt), record_text=text, kr_text=kr, live_text=live, span=f"{bt['span'][0][:4]}년 이후", chart=chart,
        **_shell("performance", items, has, d["generated"])))


def check(page: str, kind: str = "index") -> list[str]:
    out = [f"missing #{i}" for i in ["site-header", "report-head", *REQUIRED[kind], "site-footer"] if f'id="{i}"' not in page]
    if "{{" in page or "Traceback" in page or ">None<" in page or "nan%" in page:
        out.append("internal text on page")
    if render.shell_dom.skeleton(page) != render.shell_skeleton():
        out.append("site header/footer structure differs from the shared research-ui partials (RV-16)")
    return out


def latest(d: dict, week_dir, held: dict | None) -> dict:
    """홈 카드용."""
    t, p = d["target"], d["prev_target"]
    moved = [f"{decide.NAMES[a]} {pct(p[a])} → {pct(t[a])}" for a in ("kr", "us", "bond", "gold") if t[a] != p[a]]
    return {"title": headline(d), "date": d["date"], "label": "한국 증시 · 이번 달 비중", "summary": answer(d), "url": SITE_URL,
            "facts": [{"label": "한국 주식", "value": pct(t["kr"])}, {"label": "10개월 평균 대비", "value": pct(d["gap"]["kr"], 1, True)}],
            "change": ", ".join(moved[:2]) or "비중 그대로", "published": d["generated"][:10], "corrected": False,
            **({"hold": {"week": held["week"], "reason": held["reason"], "at": held["at"]}} if held else {})}


def public(d: dict) -> dict:
    """/portfolio/ 계산기가 읽는 값."""
    return {k: d.get(k) for k in ("date", "month", "generated", "target", "base", "gap", "kr_share", "chip_share", "usd", "won", "episodes")}
