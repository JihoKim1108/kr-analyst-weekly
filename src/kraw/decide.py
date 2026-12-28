"""이번 달 비중: 한국 주식, 미국 주식, 국고채, 금, 현금. 모두 코드가 정하고 AI는 반대 의견만 쓴다.

규칙과 합격 기준은 docs/decision/PREREGISTRATION.md, 결과는 docs/decision/BACKTEST.md.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

from . import decide_backtest as bt
from . import longrun
from .factsheet import FactSheet
from .sources import http_get

ROOT = Path(__file__).resolve().parents[2]
FILE = "decision.json"
US_PATH = ROOT / "data" / "decision" / "us_monthly.csv"
TEST_PATH = ROOT / "data" / "decision" / "backtest.json"
CHIP_PATH = ROOT / "data" / "decision" / "chip_test.json"
US_RAW = "https://raw.githubusercontent.com/JihoKim1108/us-market-council/main/data/history/"
BASE = {"equity": 0.60, "bond": 0.25, "gold": 0.15}
SHARE = (0.40, 0.20)      # 지난 12개월에 한국이 앞섰으면 40%, 아니면 20%
MONTHS, LIVE_FROM = 10, "2027-01"
NAMES = {"kr": "한국 주식", "us": "미국 주식", "bond": "국고채", "gold": "금", "cash": "현금"}
CHIPS = ("005930", "005935", "000660")   # 삼성전자, 삼성전자우, SK하이닉스
EPISODES = (("외환위기", "1997-06", "1998-06"), ("금융위기", "2007-10", "2009-02"), ("코로나", "2020-01", "2020-03"),
            ("금리 급등", "2021-12", "2022-09"))


# ───────── 자료 ─────────
def refresh_us(path: Path = US_PATH) -> str | None:
    """미국 레포가 매주 갱신하는 월자료로 미국 주식·금 수익률을 다시 만든다. 실패하면 지난 파일을 쓴다."""
    try:
        sp = list(csv.DictReader(io.StringIO(http_get(US_RAW + "sp500.csv").text)))
        gold = {r["Date"][:7]: float(r["Price"]) for r in csv.DictReader(io.StringIO(http_get(US_RAW + "gold.csv").text))}
    except Exception as e:  # noqa: BLE001
        return f"미국 월자료를 새로 받지 못해 지난 자료를 썼습니다({type(e).__name__})"
    eq, div = {}, 0.0
    for r in sp:
        if r.get("SP500"):
            div = float(r["Dividend"]) if r.get("Dividend") not in (None, "", "0", "0.0") else div
            eq[r["Date"][:7]] = (float(r["SP500"]), div)
    yms = sorted(set(eq) & set(gold))
    rows = [(c, (eq[c][0] + eq[c][1] / 12) / eq[p][0] * 100 - 100, gold[c] / gold[p] * 100 - 100) for p, c in zip(yms, yms[1:]) if c >= "1993-01"]
    pd.DataFrame(rows, columns=["ym", "us_equity", "gold"]).round(4).to_csv(path, index=False)
    return None


def load_us(path: Path = US_PATH) -> pd.DataFrame:
    return pd.read_csv(path, index_col="ym")


def last_complete(dd: date) -> str:
    """기준일로 끝난 마지막 달. 그 달의 마지막 평일이 지났을 때만 그 달을 센다."""
    nxt = dd + timedelta(days=1)
    while nxt.weekday() >= 5:
        nxt += timedelta(days=1)
    first = dd.replace(day=1)
    return dd.strftime("%Y-%m") if nxt.month != dd.month else (first - timedelta(days=1)).strftime("%Y-%m")


# ───────── 규칙 ─────────
def _gap(levels: pd.Series, n: int = MONTHS) -> float:
    return float(levels.iloc[-1] / levels.iloc[-n:].mean() - 1)


def weights_at(kr_m: pd.Series, d: pd.DataFrame, ym: str) -> dict:
    """ym까지 끝난 달만 보고 정한 비중과 근거. 한국은 월말 종가, 나머지는 월평균."""
    k = (1 + kr_m[kr_m.index <= ym]).cumprod()
    lv = (1 + d[d.index <= ym]).cumprod()
    gaps = {"kr": _gap(k), "us": _gap(lv["us_usd"]), "bond": _gap(lv["bond"]), "gold": _gap(lv["gold_usd"])}
    r12 = {a: float(lv[a].iloc[-1] / lv[a].iloc[-13] - 1) for a in ("kr", "us")}
    share = SHARE[0] if r12["kr"] > r12["us"] else SHARE[1]
    base = {"kr": BASE["equity"] * share, "us": BASE["equity"] * (1 - share), "bond": BASE["bond"], "gold": BASE["gold"]}
    w = {a: x * (0.5 if gaps[a] < 0 else 1.0) for a, x in base.items()}
    w["cash"] = 1 - sum(w.values())
    pct = lambda m: {a: round(x * 100, 1) for a, x in m.items()}  # noqa: E731
    return {"month": ym, "target": pct(w), "base": pct({**base, "cash": 0.0}), "gap": pct(gaps), "r12": pct(r12), "kr_share": round(share * 100)}


def flip(kr_m: pd.Series) -> dict:
    """최신 값(진행 중인 달 포함)이 10개월 평균과 얼마나 떨어져 있고, 얼마나 움직이면 판단이 바뀌나."""
    k = (1 + kr_m).cumprod()
    now = float(k.iloc[-1])
    line = float(k.iloc[-MONTHS:-1].sum()) / (MONTHS - 1)      # 이 값과 같으면 10개월 평균과 같다
    return {"gap": round(_gap(k) * 100, 1), "move": round((line / now - 1) * 100, 1), "below": now < line}


def chip_share(stk: pd.DataFrame | None) -> float | None:
    """코스피 시가총액에서 삼성전자(우선주 포함)와 SK하이닉스가 차지하는 비율(%)."""
    if stk is None or stk.empty:
        return None
    x = stk[stk["date"] == stk["date"].max()]
    return round(float(x.loc[x["code"].isin(CHIPS), "mktcap"].sum() / x["mktcap"].sum() * 100), 1)


def episodes(d: pd.DataFrame) -> list[dict]:
    """원화 수익률(%). usd는 원/달러 변화."""
    lv = (1 + d).assign(usd=(1 + d["us"]) / (1 + d["us_usd"])).cumprod()
    return [{"name": n, "from": a, "to": b, **{c: round(float(lv.loc[b, c] / lv.loc[a, c] - 1) * 100, 1) for c in ("kr", "us", "bond", "gold", "usd")}}
            for n, a, b in EPISODES]


def won_when_kospi_falls(kr: pd.DataFrame) -> dict:
    """코스피가 가장 많이 내린 30개월(2000년 이후)에 원/달러는 어떻게 움직였나."""
    r = kr["kospi_r"][kr.index >= "2000-01"].dropna()
    fx = kr["usd"].pct_change() * 100
    bad = r.nsmallest(30).index
    return {"kospi": round(float(r[bad].mean()), 1), "usd": round(float(fx[bad].mean()), 1), "up": int((fx[bad] > 0).sum()), "n": 30}


def live(d: pd.DataFrame) -> dict | None:
    """공개한 뒤의 성과. 규칙이 바뀌지 않는 한 같은 계산이 나온다."""
    if not (d.index >= LIVE_FROM).any():
        return None
    out = {"from": LIVE_FROM, "to": d.index[-1]}
    for k, rule in (("rule", bt.mix_rule(tilt=True)), ("kospi", lambda lv: {"kr": 1.0}), ("sp500", lambda lv: {"us": 1.0})):
        out[k] = round(float((1 + bt.simulate(d, rule, 1, 0.002, LIVE_FROM)).prod() - 1) * 100, 1)
    return out


def build(kr: pd.DataFrame, us: pd.DataFrame, dd: date, stk: pd.DataFrame | None = None, prev: dict | None = None) -> dict:
    kr_m = bt.month_end(kr.assign(cd91=kr["cd91"].ffill()))["kr"]
    d = bt.monthly_avg(kr, us)
    ym = min(last_complete(dd), d.index[-1])
    months = [m for m in d.index if m <= ym][-13:]
    hist = [weights_at(kr_m, d, m) for m in months]
    share = chip_share(stk)
    old = (prev or {}).get("chip_share")
    return {"date": dd.isoformat(), **hist[-1], "prev_target": hist[-2]["target"], "flip": flip(kr_m[kr_m.index <= dd.strftime("%Y-%m")]),
            "history": [{"month": h["month"], "target": h["target"]} for h in hist[1:]],
            "chip_share": share if share is not None else old, "chip_share_date": dd.isoformat() if share is not None else (prev or {}).get("chip_share_date"),
            "usd": round(float(kr["usd"].dropna().iloc[-1]), 1), "won": won_when_kospi_falls(kr), "episodes": episodes(d), "live": live(d[d.index <= ym])}


# ───────── 과거 검증 ─────────
def backtest() -> dict:
    kr, us = longrun.load(), load_us()
    me, avg = bt.month_end(kr), bt.monthly_avg(kr, us)
    r1, mix = bt.run_r1(me), bt.run_mix(avg)
    dd = {}
    for k, s in (("rule", bt.simulate(me, bt.r1_rule(), 0, 0.0025)), ("hold", bt.simulate(me, lambda lv: {"kr": 1.0}, 0, 0.0))):
        v = (1 + s).cumprod()
        x = (v / v.cummax().clip(lower=1.0) - 1) * 100
        dd[k] = x.groupby([f"{i[:4]}-{(int(i[5:]) - 1) // 3 * 3 + 3:02d}" for i in x.index]).min().round(1)
    return {"r1": r1, "mix": mix, "explore": bt.explore(kr), "chip": json.loads(CHIP_PATH.read_text(encoding="utf-8")),
            "span": [bt.START, avg.index[-1]],
            "drawdown": {"labels": list(dd["rule"].index), "rule": dd["rule"].tolist(), "hold": dd["hold"].tolist()}}


# ───────── AI 반대 의견 ─────────
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
FORBID = ("매수", "매도", "목표주가", "목표 주가", "확실히", "추천")


def _nums(text: str) -> set[float]:
    return {float(x.replace(",", "")) for x in NUM_RE.findall(text)}


def contra_facts(dec: dict, fs: FactSheet) -> str:
    from .render import fmt

    t, g = dec["target"], dec["gap"]
    lines = [f"한국 주식 비중 {t["kr"]}%, 미국 주식 비중 {t['us']}%, 국고채 {t['bond']}%, 금 {t['gold']}%, 현금 {t['cash']}%",
             f"한국 주식의 원래 몫 {dec['base']['kr']}%",
             f"10개월 평균과의 차이: 코스피 {g['kr']}%, 미국 주식 {g['us']}%, 국고채 {g['bond']}%, 금 {g['gold']}%",
             f"지난 12개월 원화 수익률: 한국 {dec['r12']['kr']}%, 미국 {dec['r12']['us']}%"]
    if dec.get("chip_share"):
        lines.append(f"코스피에서 삼성전자와 SK하이닉스가 차지하는 비율 {dec['chip_share']}%")
    for f in fs.facts:
        if f.id[0] in "MDF" and f.kind != "missing" and isinstance(f.value, (int, float)):
            lines.append(f"{f.label}: {fmt(f)} (기준 {f.as_of})")
    return re.sub(r"(\d)\.0%", r"\1%", "\n".join(lines))


def parse_contra(text: str, facts: str) -> dict:
    """형식·숫자·금지어 검사. 사실 목록에 없는 숫자가 나온 항목은 버린다."""
    m = re.search(r"\{.*\}", text, re.S)
    raw = json.loads(m.group(0)) if m else {}
    known = _nums(facts)
    items = []
    for x in raw.get("objections", [])[:3]:
        title, detail = str(x.get("title", "")).strip(), str(x.get("detail", "")).strip()
        body = f"{title} {detail}"
        if title and detail and not (_nums(body) - known) and not any(w in body for w in FORBID) and len(detail) <= 260:
            items.append({"title": title, "detail": detail})
    return {"objections": items, "dropped": len(raw.get("objections", [])[:3]) - len(items)}


def contra(dec: dict, fs: FactSheet, llm) -> dict:
    facts = contra_facts(dec, fs)
    sys_p = (ROOT / "prompts" / "decision_contra.md").read_text(encoding="utf-8")
    best = {"objections": []}
    for _ in range(2):
        got = parse_contra(llm.complete([sys_p], facts), facts)
        if len(got["objections"]) > len(best["objections"]):
            best = got
        if len(best["objections"]) >= 3:
            break
    return {"objections": best["objections"], "model": llm.model}


# ───────── 저장 ─────────
def read(reports: Path) -> dict | None:
    p = reports / FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def save(reports: Path, dec: dict, now: datetime) -> None:
    dec["generated"] = now.strftime("%Y-%m-%d %H:%M KST")
    text = json.dumps(dec, ensure_ascii=False, indent=1)
    (reports / FILE).write_text(text, encoding="utf-8")
    (reports / "decisions").mkdir(exist_ok=True)
    (reports / "decisions" / f"{dec['date']}.json").write_text(text, encoding="utf-8")
