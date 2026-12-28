"""한국 비중 규칙의 과거 검증(docs/decision/PREREGISTRATION.md). AI 판단은 검증 대상이 아니다."""
from __future__ import annotations

import math

import pandas as pd

SUBS = {"1996–2004": ("1996-01", "2004-12"), "2005–2014": ("2005-01", "2014-12"), "2015–최근": ("2015-01", "9999")}
START = "1996-01"
RISKY = ("kr", "us", "bond", "gold")


def bond_return(y0: float, y1: float, years: float) -> float:
    """금리 y0(%)에 산 이표채를 한 달 뒤 y1(%)로 평가한 수익률."""
    c, y, n = y0 / 200, y1 / 200, years * 2 - 1 / 6
    price = c * (1 - (1 + y) ** -n) / y + (1 + y) ** -n
    return price - 1 + y0 / 1200


def _bonds(kr: pd.DataFrame, suffix: str) -> pd.Series:
    out = {}
    for p, c in zip(kr.index, kr.index[1:]):
        a, b = kr.loc[p], kr.loc[c]
        if pd.notna(a["ktb10" + suffix]) and pd.notna(b["ktb10" + suffix]):
            out[c] = bond_return(a["ktb10" + suffix], b["ktb10" + suffix], 10)
        elif pd.notna(a["ktb3" + suffix]) and pd.notna(b["ktb3" + suffix]):
            out[c] = bond_return(a["ktb3" + suffix], b["ktb3" + suffix], 3)
        else:
            out[c] = a["cd91" + suffix] / 1200
    return pd.Series(out)


def month_end(kr: pd.DataFrame) -> pd.DataFrame:
    """R1: 월말 종가 기준 코스피(배당 포함)와 현금."""
    d = pd.DataFrame({"kr": kr["kospi_r"] / 100 + kr["div"].shift(1).fillna(0) / 1200, "cash": kr["cd91"].shift(1) / 1200})
    return d.dropna()


def monthly_avg(kr: pd.DataFrame, us: pd.DataFrame) -> pd.DataFrame:
    """R2·R3: 월평균 기준. us_usd·gold_usd는 추세 판단용(달러), us·gold는 원화 수익률."""
    fx = kr["usd_avg"].pct_change()
    d = pd.DataFrame({"kr": kr["kospi_avg_r"] / 100 + kr["div"].shift(1).fillna(0) / 1200, "bond": _bonds(kr, "_avg"),
                      "cash": kr["cd91_avg"].shift(1) / 1200, "us_usd": us["us_equity"] / 100, "gold_usd": us["gold"] / 100})
    d["us"], d["gold"] = (1 + d["us_usd"]) * (1 + fx) - 1, (1 + d["gold_usd"]) * (1 + fx) - 1
    return d.dropna()


def below(levels: list[float], n: int) -> bool:
    return len(levels) >= n and levels[-1] < sum(levels[-n:]) / n


def simulate(d: pd.DataFrame, rule, delay: int, cost: float, start: str = START) -> pd.Series:
    """rule(지금까지의 지수 dict) → 비중. delay=0이면 다음 달부터, 1이면 한 달을 통째로 미뤄 적용한다."""
    cols = list(d.columns)
    lv = {c: [1.0] for c in cols}
    decided: list[dict[str, float]] = []
    held: dict[str, float] = {}
    out = {}
    for ym, row in d.iterrows():
        target = decided[-1 - delay] if len(decided) > delay else None
        if target is not None:
            turn = sum(abs(target.get(a, 0) - held.get(a, 0)) for a in set(target) | set(held)) / 2 if held else 0.0
            g = sum(w * (1 + row[a]) for a, w in target.items())
            if ym >= start:
                out[ym] = g * (1 - 2 * cost * turn) - 1
            held = {a: w * (1 + row[a]) / g for a, w in target.items()}
        for c in cols:
            lv[c].append(lv[c][-1] * (1 + row[c]))
        decided.append(rule(lv))
    return pd.Series(out)


def stats(r: pd.Series, cash: pd.Series) -> dict:
    lvl = (1 + r).cumprod()
    ex = r - cash.reindex(r.index)
    peak = lvl.cummax().clip(lower=1.0)
    return {"cagr": float(lvl.iloc[-1] ** (12 / len(r)) - 1), "sharpe": float(ex.mean() / ex.std() * math.sqrt(12)),
            "mdd": float((lvl / peak - 1).min()), "worst_12m": float(((1 + r).rolling(12).apply(lambda x: x.prod()) - 1).min()),
            "months": len(r)}


def table(series: dict[str, pd.Series], cash: pd.Series) -> dict:
    spans = {"전체": (START, "9999"), **SUBS}
    return {k: {p: stats(r[(r.index >= a) & (r.index <= b)], cash) for p, (a, b) in spans.items()} for k, r in series.items()}


def wins(t: dict, ref: dict) -> int:
    return sum(t[p]["sharpe"] > ref[p]["sharpe"] for p in SUBS)


def calmer(t: dict, ref: dict) -> bool:
    return t["mdd"] >= 0.8 * ref["mdd"]


# ── R1 ──
def r1_rule(n: int = 10, cut: float = 0.5):
    def f(lv):
        w = 1 - cut if below(lv["kr"], n) else 1.0
        return {"kr": w, "cash": 1 - w}
    return f


def run_r1(d: pd.DataFrame) -> dict:
    sim = lambda rule, cost=0.0025: simulate(d, rule, 0, cost)  # noqa: E731
    s = {"rule": sim(r1_rule()), "hold": sim(lambda lv: {"kr": 1.0}, 0.0)}
    t = table(s, d["cash"])
    r, h = t["rule"], t["hold"]
    nb = []
    for n, c in [(n, c) for n in (8, 9, 11, 12) for c in (0.5, 1.0)] + [(10, 1.0)]:
        x = stats(sim(r1_rule(n, c)), d["cash"])
        nb.append({"months": n, "cut": c, **x, "ok": calmer(x, h["전체"]) and x["sharpe"] > h["전체"]["sharpe"]})
    ck = {"mdd": calmer(r["전체"], h["전체"]), "sharpe": r["전체"]["sharpe"] > h["전체"]["sharpe"] and wins(r, h) >= 2,
          "cagr": r["전체"]["cagr"] >= h["전체"]["cagr"] - 0.01, "robust": sum(x["ok"] for x in nb) >= 0.8 * len(nb)}
    return {"table": t, "neighbours": nb, "checks": ck, "passed": all(ck.values())}


# ── R2·R3 ──
def mix_rule(kr_share: float = 0.3, n: int = 10, gold: float = 0.15, tilt: bool = False):
    sig = {"kr": "kr", "us": "us_usd", "bond": "bond", "gold": "gold_usd"}

    def f(lv):
        share = kr_share
        if tilt and len(lv["kr"]) > 12:
            share = 0.4 if lv["kr"][-1] / lv["kr"][-13] > lv["us"][-1] / lv["us"][-13] else 0.2
        base = {"kr": 0.6 * share, "us": 0.6 * (1 - share), "bond": 0.4 - gold, "gold": gold}
        w = {a: x * (0.5 if below(lv[sig[a]], n) else 1.0) for a, x in base.items()}
        return {**w, "cash": 1 - sum(w.values())}
    return f


def run_mix(d: pd.DataFrame) -> dict:
    sim = lambda rule, cost=0.002: simulate(d, rule, 1, cost)  # noqa: E731
    s = {"mix": sim(mix_rule()), "kr6040": sim(lambda lv: {"kr": 0.6, "bond": 0.4}), "all_us": sim(mix_rule(0.0)),
         "all_kr": sim(mix_rule(1.0)), "tilt": sim(mix_rule(tilt=True)), "kospi": sim(lambda lv: {"kr": 1.0}, 0.0),
         "sp500_krw": sim(lambda lv: {"us": 1.0}, 0.0)}
    t = table(s, d["cash"])
    m, ref = t["mix"], t["kr6040"]
    nb = []
    for k in (0.2, 0.3, 0.4, 0.5):
        for n in (8, 10, 12):
            for g in (0.10, 0.15, 0.20):
                if (k, n, g) == (0.3, 10, 0.15):
                    continue
                x = stats(sim(mix_rule(k, n, g)), d["cash"])
                nb.append({"kr_share": k, "months": n, "gold": g, **x,
                           "ok": calmer(x, ref["전체"]) and x["sharpe"] > ref["전체"]["sharpe"]})
    ck = {"sharpe": m["전체"]["sharpe"] > ref["전체"]["sharpe"] and wins(m, ref) >= 2, "mdd": calmer(m["전체"], ref["전체"]),
          "cagr": m["전체"]["cagr"] >= ref["전체"]["cagr"] - 0.005, "robust": sum(x["ok"] for x in nb) >= 0.8 * len(nb)}
    tl = t["tilt"]
    ck3 = {"sharpe": tl["전체"]["sharpe"] > m["전체"]["sharpe"] and wins(tl, m) >= 2, "cagr": tl["전체"]["cagr"] > m["전체"]["cagr"]}
    return {"table": t, "neighbours": nb, "checks": ck, "passed": all(ck.values()),
            "tilt": {"checks": ck3, "passed": all(ck3.values())}}


# ── R4 ──
def chip_score(kr: pd.DataFrame, elec_r: pd.Series, k: int = 3, n: int = 10) -> pd.DataFrame:
    """월말에 알 수 있던 자료만 쓴다(수출 자료는 한 달 늦춤). 값 1·0, 합계 score."""
    price = (kr["chip_price"].pct_change(k) > 0).where(kr["chip_price"].pct_change(k).notna()).shift(1)
    g = kr["chip_export"].pct_change(12).rolling(3).mean()
    export = (g > g.shift(k)).where(g.shift(k).notna()).shift(1)
    lvl = (1 + elec_r / 100).cumprod()
    trend = (lvl >= lvl.rolling(n).mean()).where(lvl.rolling(n).mean().notna())
    d = pd.DataFrame({"price": price, "export": export, "trend": trend}).dropna().astype(int)
    d["score"] = d.sum(axis=1)
    return d


def split_test(sig: pd.Series, fwd: pd.Series) -> dict:
    """sig(참·거짓) 다음 달의 초과수익률 차이와 t값(웰치)."""
    x = pd.DataFrame({"s": sig, "f": fwd}).dropna()
    x["s"] = x["s"].astype(bool)
    a, b = x.loc[x["s"], "f"], x.loc[~x["s"], "f"]
    if len(a) < 5 or len(b) < 5:
        return {"diff": None, "t": None, "n": [len(a), len(b)]}
    se = math.sqrt(a.var() / len(a) + b.var() / len(b))
    return {"diff": round(float(a.mean() - b.mean()), 3), "t": round(float((a.mean() - b.mean()) / se), 2),
            "on": round(float(a.mean()), 3), "off": round(float(b.mean()), 3), "n": [len(a), len(b)]}


def run_r4(kr: pd.DataFrame, elec_r: pd.Series) -> dict:
    fwd = (elec_r - kr["kospi_r"].reindex(elec_r.index)).shift(-1)
    one = lambda k, n, a="0", b="9999": (lambda s: split_test((s["score"] >= 2)[(s.index >= a) & (s.index <= b)], fwd))(chip_score(kr, elec_r, k, n))  # noqa: E731
    main, h1, h2 = one(3, 10), one(3, 10, "2010", "2017-12"), one(3, 10, "2018-01")
    nb = {f"{k}개월·{n}개월 평균": one(k, n) for k, n in ((6, 10), (3, 8), (3, 12))}
    pos = lambda x: x["diff"] is not None and x["diff"] > 0  # noqa: E731
    ck = {"diff": pos(main), "t": (main["t"] or 0) >= 2, "halves": pos(h1) and pos(h2), "robust": all(pos(x) for x in nb.values())}
    s = chip_score(kr, elec_r)
    parts = {c: split_test(s[c] == 1, fwd) for c in ("price", "export", "trend")}
    return {"main": main, "halves": {"2010–2017": h1, "2018–최근": h2}, "neighbours": nb, "parts": parts, "checks": ck, "passed": all(ck.values())}


# ── 탐색 ──
def explore(kr: pd.DataFrame) -> dict:
    f1 = kr["kospi_r"].shift(-1)
    lvl = (1 + kr["kospi_r"].fillna(0) / 100).cumprod()
    f12 = (lvl.shift(-12) / lvl - 1) * 100
    per_med = kr["per"].expanding(36).median()
    has = kr["per"].notna() & per_med.notna()
    price3 = kr["chip_price"].pct_change(3).shift(1)
    out = {}
    for name, sig in (("foreign", (kr["foreign"] > 0)[kr["foreign"].notna()]), ("cheap", (kr["per"] < per_med)[has]),
                      ("chip_price", (price3 > 0)[price3.notna()])):
        out[name] = {"next_1m": split_test(sig, f1), "next_12m": split_test(sig, f12)}
    return out
