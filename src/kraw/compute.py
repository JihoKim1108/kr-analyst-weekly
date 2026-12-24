"""모든 계산. 순수 함수: 입력 DataFrame → FactSheet. 네트워크 없음.

ID 접두어: M(매크로) S(섹터 스캔) D(심층) T(지난주 판단 점검)
"""
from __future__ import annotations

import operator
from dataclasses import dataclass, field
from datetime import date

import numpy as np
import pandas as pd

from . import thesis
from .factsheet import Fact, FactSheet
from .schemas import SourceResult

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
SRC_NAME = {"ecos": "ECOS", "customs": "관세청", "derived": "ECOS 가공"}


@dataclass
class Inputs:
    series_cfg: dict
    sectors_cfg: dict
    data_date: date
    week: str
    ecos: dict[str, SourceResult] = field(default_factory=dict)  # series id → 원계열(일/월/분기)
    customs: dict[str, SourceResult] = field(default_factory=dict)  # hs → value/weight 월별
    krx_idx: SourceResult | None = None  # long: date, name, close
    krx_stk: SourceResult | None = None  # long: date, code, name, close, mktcap
    dart: SourceResult | None = None  # stock, period, revenue, op, ni, equity
    prev: FactSheet | None = None
    prev_thesis: list[dict] = field(default_factory=list)  # thesis.load 결과(v1·v2)
    calendar: list[dict] = field(default_factory=list)  # config/calendar.yaml events (발표 일정 포함)
    flows: dict[str, SourceResult] = field(default_factory=dict)  # Fact ID → ECOS 901Y055 월간 순매수(백만원)


# ───────────────────────── 기본 계산 (단위 테스트 대상) ─────────────────────────
def pct(a: float, b: float) -> float | None:
    return None if b in (0, None) or a is None or pd.isna(a) or pd.isna(b) else (a / b - 1) * 100


def yoy(s: pd.Series, periods: int = 12) -> pd.Series:
    """전년동기비(%). 월별 계열 → 12, 분기 → 4."""
    s = s.asfreq("MS") if periods == 12 else s
    return (s / s.shift(periods) - 1) * 100


def zscore_last(s: pd.Series, window: int = 52) -> float | None:
    w = s.dropna().iloc[-window:]
    if len(w) < 8 or w.std(ddof=0) == 0:
        return None
    return float((w.iloc[-1] - w.mean()) / w.std(ddof=0))


def pct_rank(hist: pd.Series, x: float) -> float | None:
    h = hist.dropna()
    return None if h.empty or x is None else float((h <= x).mean())


def vol20(daily: pd.Series) -> pd.Series:
    r = np.log(daily.dropna()).diff()
    return r.rolling(20).std() * np.sqrt(252) * 100


def denominator(fin: pd.DataFrame, col: str, upto: pd.Period) -> float | None:
    """col=ni → 최근 연속 4개 분기 순이익 합, col=equity → 최근 분기말 자본. upto 분기까지만 사용."""
    f = fin[fin["period"] <= upto].dropna(subset=[col]).sort_values("period")
    if f.empty:
        return None
    if col == "ni":
        if len(f) < 4 or (f["period"].iloc[-1] - f["period"].iloc[-4]).n != 3:
            return None
        return float(f[col].iloc[-4:].sum())
    return float(f[col].iloc[-1])


def ttm_multiple(mktcap: float, fin: pd.DataFrame, col: str, upto: pd.Period) -> float | None:
    """시가총액 ÷ denominator. 분모가 0 이하(적자·자본잠식)면 None."""
    den = denominator(fin, col, upto)
    return None if den is None or den <= 0 else mktcap / den


# ───────────────────────── 매크로 계열 ─────────────────────────
def build_series(inp: Inputs) -> tuple[dict[str, pd.Series], dict[str, pd.Series], dict[str, str]]:
    """(월별 표시계열, 일별계열, 실패 사유) — 탐색기와 M Fact가 같은 계열을 쓴다."""
    monthly, daily, err = {}, {}, {}
    cfgs = inp.series_cfg["series"]
    raw = {k: r.data["value"] for k, r in inp.ecos.items() if r.ok}
    for c in cfgs:
        sid = c["id"]
        try:
            if c["source"] == "ecos":
                if sid not in raw:
                    err[sid] = inp.ecos.get(sid, SourceResult.fail("미수집")).error
                    continue
                s = raw[sid]
                if c["cycle"] == "D":
                    daily[sid] = s
                    s = s.resample("MS").mean() if c.get("agg") == "mean" else s.resample("MS").last()
                if c["transform"] == "yoy":
                    s = yoy(s, 4 if c["cycle"] == "Q" else 12)
                elif c["transform"] == "yoy_diff":
                    s = (s.asfreq("MS") - s.asfreq("MS").shift(12)) * c.get("scale", 1)
                elif c["transform"] == "scale":
                    s = s * c["scale"]
                monthly[sid] = s
            elif c["source"] == "customs":
                r = inp.customs.get(c["hs"])
                if not r or not r.ok:
                    err[sid] = r.error if r else "미수집"
                    continue
                monthly[sid] = yoy(r.data["value"])
            else:
                monthly[sid], d = _derived(sid, raw, daily, inp)
                if d is not None:
                    daily[sid] = d
        except Exception as e:  # noqa: BLE001 — 한 지표 실패가 전체를 멈추지 않게
            err[sid] = f"계산 오류: {e}"
    start = pd.Timestamp(inp.series_cfg.get("start", "2016-01") + "-01")
    monthly = {k: v.dropna()[lambda x: x.index >= start] for k, v in monthly.items() if k not in err}
    for k in [k for k, v in monthly.items() if v.empty]:
        err[k] = "가공 후 값 없음"
        monthly.pop(k)
    return monthly, daily, err


def _derived(sid: str, raw: dict, daily: dict, inp: Inputs):
    if sid in ("spr", "cred"):
        a, b = ("ktb10", "ktb3") if sid == "spr" else ("corp", "ktb3")
        d = ((raw[a] - raw[b]) * 100).dropna()
        return d.resample("MS").mean(), d
    if sid == "vol":
        v = vol20(raw["usd"])
        return v.resample("MS").last(), v
    if sid == "tb":
        return (raw["ex"] - raw["im"]).asfreq("MS") / 100000, None
    if sid == "up":
        r = inp.customs.get(next(d["export_hs"]["detail"] for d in inp.sectors_cfg["deep"]))
        if not r or not r.ok:
            raise KeyError("메모리 수출 결측")
        return yoy(r.data["value"] / r.data["weight"]), None
    raise KeyError(sid)


def explorer_json(inp: Inputs, monthly: dict, err: dict) -> dict:
    """탐색기용: ECOS·관세청 계열만. KRX 데이터는 넣지 않는다."""
    start = pd.Period(inp.series_cfg.get("start", "2016-01"), "M")
    end = pd.Period(inp.data_date, "M")
    n = (end - start).n + 1
    idx = pd.period_range(start, end, freq="M")
    cats, out = [], []
    for c in inp.series_cfg["series"]:
        if c["cat"] not in cats:
            cats.append(c["cat"])
        s = monthly.get(c["id"])
        vals = None
        if s is not None:
            s = s.copy()
            s.index = s.index.to_period("M")
            vals = [None if pd.isna(x) else round(float(x), c["digits"]) for x in s.reindex(idx)]
        agg = {"mean": "일별 값의 월평균", "last": "일별 값의 월말"}.get(c.get("agg", ""), "")
        if c["id"] in ("spr", "cred"):
            agg = "일별 차이의 월평균"
        out.append(dict(id=c["id"], n=c["name"], c=cats.index(c["cat"]), u=c["unit"], d=c["digits"],
                        s=SRC_NAME[c["source"]] if c["source"] != "derived" else "ECOS·관세청 가공", q=c.get("cycle") == "Q",
                        note=_note(c, agg), v=vals, err=err.get(c["id"])))
    return {"start": str(start), "n": n, "cats": cats, "series": out}


def _note(c: dict, agg: str) -> str:
    """탐색기 지표 카드의 계산 방식 설명(공개용)."""
    if c["source"] == "derived":
        return c["how"].replace("가공: ", "") + (f" · {agg}" if agg else "")
    t = {"yoy": "원계열의 전년동기비(가공)", "yoy_diff": "전년동월 대비 증감(가공)", "scale": "단위 환산"}.get(c["transform"], "")
    return " · ".join(x for x in (t, agg) if x)


# ───────────────────────── 시점 판정 (RV-01) ─────────────────────────
def week_range(d: date) -> tuple[date, date]:
    """보고서 주간: data_date가 속한 주의 월요일 ~ 금요일(KST)."""
    mon = d - pd.Timedelta(days=d.weekday())
    mon = date(mon.year, mon.month, mon.day)
    return mon, date.fromordinal(mon.toordinal() + 4)


def in_week(released_at: str | None, d: date) -> bool:
    if not released_at:
        return False
    mon, fri = week_range(d)
    r = date.fromisoformat(released_at[:10])
    return mon <= r <= min(fri, d) if r <= d else False


def last_change_date(s: pd.Series, upto: pd.Timestamp) -> pd.Timestamp | None:
    """값이 마지막으로 바뀐 날(정책금리: 금통위 결정일. ECOS 722Y001은 결정일에 새 값을 기록한다)."""
    v = s.dropna()
    v = v[v.index <= upto]
    if len(v) < 2:
        return None
    ch = v[v.ne(v.shift())].index
    return ch[-1] if len(ch) > 1 else None


def calendar_release(cal: list[dict], fid: str, period: str) -> str | None:
    """공식 발표 일정에서 (Fact ID, 관측 기간)의 발표일을 찾는다."""
    for e in cal:
        if fid in (e.get("related_anchor_ids") or []) and str(e.get("period", "")) == period:
            return str(e["date_kst"])
    return None


def prev_week_value(s: pd.Series, mon: date) -> tuple[pd.Timestamp | None, float | None]:
    """직전 회차가 없을 때의 주간 비교 기준: 직전 금요일(이하 마지막 관측) 값."""
    fri = pd.Timestamp(mon) - pd.Timedelta(days=3)
    p = s[s.index <= fri].dropna()
    return (p.index[-1], float(p.iloc[-1])) if len(p) else (None, None)


# ───────────────────────── Fact 생성 ─────────────────────────
def macro_facts(fs: FactSheet, inp: Inputs, monthly: dict, daily: dict, err: dict) -> None:
    dd = pd.Timestamp(inp.data_date)
    mon, fri = week_range(inp.data_date)
    fs.extras["week_range"] = {"start": mon.isoformat(), "end": min(fri, inp.data_date).isoformat()}
    for c in inp.series_cfg["series"]:
        fid = c.get("fact")
        if not fid:
            continue
        src = SRC_NAME[c["source"]]
        label = c["name"] + (" 전년동월비" if c.get("transform") == "yoy" and "증가율" not in c["name"] and "상승률" not in c["name"] else "")
        if c["id"] in err or c["id"] not in monthly:
            fs.add(Fact(fid, label, None, c["unit"], None, src, "missing", context={"error": err.get(c["id"], "결측")}))
            continue
        old = inp.prev.get(fid) if inp.prev else None
        if c["id"] in daily:
            s = daily[c["id"]].dropna()
            s = s[s.index <= dd]
            v, obs = float(s.iloc[-1]), s.index[-1]
            # 주간 비교 기준: 직전 회차 Fact 값, 없으면 직전 금요일 값
            if old is not None and isinstance(old.value, (int, float)):
                pv, pbasis = float(old.value), f"직전 회차({inp.prev.data_date})"
            else:
                pdt, pv = prev_week_value(s, mon)
                pbasis = f"직전 금요일({pdt:%Y-%m-%d})" if pdt is not None else "없음"
            ctx = {"prev_week": pv}
            if c["unit"] == "%":
                ctx["chg_bp"] = None if pv is None else round((v - pv) * 100, 0)
            elif c["unit"] == "bp":
                ctx["chg_bp"] = None if pv is None else v - pv
            else:
                ctx["chg_pct"] = pct(v, pv)
            if c["id"] == "usd":
                ctx["vol20"] = round(float(vol20(s).iloc[-1]), 1)
            if c.get("release") == "decision":  # 정책금리: 값이 바뀐 날 = 결정일
                ch = last_change_date(s, dd)
                rel = ch.strftime("%Y-%m-%d") if ch is not None else None
                basis = "결정일" if rel else "발표일 미상"
                if rel:
                    ctx["decided_on"] = rel
            else:
                rel, basis = obs.strftime("%Y-%m-%d"), "관측일(일별 시장 데이터)"
            ctx["compare_basis"] = pbasis
            fs.add(Fact(fid, label, v, c["unit"], obs.strftime("%Y-%m-%d"), src, "macro",
                        released_this_week=in_week(rel, inp.data_date), digits=c["digits"], context=ctx,
                        obs_date=obs.strftime("%Y-%m-%d"), released_at=rel, release_basis=basis))
            continue
        s = monthly[c["id"]].dropna()
        v, as_of = float(s.iloc[-1]), s.index[-1].strftime("%Y-%m")
        ago = s[s.index == s.index[-1] - pd.DateOffset(years=1)]
        ctx = {"prev": float(s.iloc[-2]) if len(s) > 1 else None, "chg": float(s.iloc[-1] - s.iloc[-2]) if len(s) > 1 else None,
               "3m_avg": float(s.iloc[-3:].mean()), "1y_ago": float(ago.iloc[0]) if len(ago) else None,
               "pct_rank": pct_rank(s, v)}
        rel = calendar_release(inp.calendar, fid, as_of)
        if rel:
            basis, new = "공식 발표 일정", in_week(rel, inp.data_date)
        elif old is not None and old.as_of != as_of:
            basis, new = "직전 회차 이후 갱신", True
        elif old is not None and old.as_of == as_of:
            rel, basis, new = old.released_at, old.release_basis or "발표일 미상", in_week(old.released_at, inp.data_date)
        else:
            basis, new = "발표일 미상", False
        fs.add(Fact(fid, label, v, c["unit"], as_of, src, "macro", released_this_week=new,
                    digits=c["digits"], context=ctx, obs_date=as_of, released_at=rel, release_basis=basis))


def _monthly_release(inp: Inputs, fid: str, as_of: str, old) -> tuple[str | None, str, bool]:
    """월간 지표의 (발표일, 판정 근거, 이번 주 신규). macro_facts와 같은 규칙."""
    rel = calendar_release(inp.calendar, fid, as_of)
    if rel:
        return rel, "공식 발표 일정", in_week(rel, inp.data_date)
    if old is not None and old.as_of != as_of:
        return None, "직전 회차 이후 갱신", True
    if old is not None and old.as_of == as_of:
        return old.released_at, old.release_basis or "발표일 미상", in_week(old.released_at, inp.data_date)
    return None, "발표일 미상", False


def flow_facts(fs: FactSheet, inp: Inputs) -> None:
    """투자자별 월간 순매수(RV-10). 조원 단위 가공값만 Fact로 남긴다."""
    cfg = inp.series_cfg.get("flows")
    if not cfg:
        return
    rows = []
    for it in cfg["investors"]:
        fid, name = it["fact"], it["name"]
        label = f"{name} 주식 순매수(월간)"
        r = inp.flows.get(fid)
        if not r or not r.ok:
            fs.add(Fact(fid, label, None, "조원", None, "ECOS(한국거래소)", "missing",
                        context={"error": r.error if r else "미수집"}))
            continue
        s = (r.data["value"] * cfg["scale"]).dropna()
        v, as_of = float(s.iloc[-1]), s.index[-1].strftime("%Y-%m")
        old = inp.prev.get(fid) if inp.prev else None
        rel, basis, new = _monthly_release(inp, fid, as_of, old)
        ctx = {"prev": float(s.iloc[-2]) if len(s) > 1 else None,
               "sum_3m": float(s.iloc[-3:].sum()) if len(s) >= 3 else None,
               "sum_12m": float(s.iloc[-12:].sum()) if len(s) >= 12 else None,
               "direction": "순매수" if v > 0 else ("순매도" if v < 0 else "균형")}
        fs.add(Fact(fid, label, v, "조원", as_of, "ECOS(한국거래소) 가공", "flow", released_this_week=new,
                    digits=1, context=ctx, obs_date=as_of, released_at=rel, release_basis=basis))
        tail = s.iloc[-12:]
        rows.append({"fid": fid, "name": name, "labels": [t.strftime("%Y-%m") for t in tail.index],
                     "values": [round(float(x), 1) for x in tail]})
    if rows:
        fs.extras["flows"] = rows


BAND_Q = (0.1, 0.25, 0.5, 0.75, 0.9)


def band(values: pd.Series) -> dict | None:
    """분기말 PBR 분포의 분위수(RV-11). 8개 분기 미만이면 None."""
    v = values.dropna()
    if len(v) < 8:
        return None
    return {f"p{int(q * 100)}": float(v.quantile(q)) for q in BAND_Q}


def band_position(x: float | None, b: dict | None) -> str | None:
    if x is None or b is None:
        return None
    if x < b["p10"]:
        return "밴드 최하단(10% 미만)"
    if x < b["p25"]:
        return "밴드 하단(10~25%)"
    if x <= b["p75"]:
        return "밴드 중간(25~75%)"
    if x <= b["p90"]:
        return "밴드 상단(75~90%)"
    return "밴드 최상단(90% 초과)"


def sector_opm(fin: pd.DataFrame, codes: list[str]) -> pd.Series:
    """분기별 섹터 영업이익률(%) = Σ영업이익 ÷ Σ매출. 바스켓 종목 모두의 값이 있는 분기만."""
    f = fin[fin["stock"].isin(codes)].dropna(subset=["op", "revenue"])
    have = f.groupby("period")["stock"].nunique()
    full = have[have == f["stock"].nunique()].index
    g = f[f["period"].isin(full)].groupby("period")[["op", "revenue"]].sum()
    g = g[g["revenue"] > 0]
    return (g["op"] / g["revenue"] * 100).sort_index()


def opm_cycle(s: pd.Series) -> dict | None:
    """영업이익률 사이클 위치: 수준·백분위·분기 변화·정점 대비(RV-11)."""
    s = s.dropna()
    if len(s) < 8:
        return None
    v = float(s.iloc[-1])
    yago = s[s.index == s.index[-1] - 4]
    peak_q = s.idxmax()
    return {"quarter": str(s.index[-1]), "value": v,
            "chg_qoq": v - float(s.iloc[-2]),
            "chg_yoy": v - float(yago.iloc[0]) if len(yago) else None,
            "pct_rank": pct_rank(s, v), "peak": float(s.max()), "peak_q": str(peak_q),
            "from_peak": v - float(s.max()), "since": str(s.index[0]),
            "trend_2q": "상승" if v > float(s.iloc[-2]) > float(s.iloc[-3]) else
                        ("하락" if v < float(s.iloc[-2]) < float(s.iloc[-3]) else "혼조")}


def _weekly(inp: Inputs) -> pd.DataFrame | None:
    if not inp.krx_idx or not inp.krx_idx.ok:
        return None
    return inp.krx_idx.data.pivot_table(index="date", columns="name", values="close").sort_index()


def _rets(s: pd.Series, ytd_base: pd.Timestamp | None) -> dict:
    s = s.dropna()
    r = {"1w": pct(s.iloc[-1], s.iloc[-2]) if len(s) > 1 else None,
         "1m": pct(s.iloc[-1], s.iloc[-5]) if len(s) > 4 else None,
         "3m": pct(s.iloc[-1], s.iloc[-14]) if len(s) > 13 else None}
    base = s[s.index <= ytd_base] if ytd_base is not None else s.iloc[:0]
    r["ytd"] = pct(s.iloc[-1], base.iloc[-1]) if len(base) else None
    return r


def sector_facts(fs: FactSheet, inp: Inputs) -> pd.DataFrame | None:
    w = _weekly(inp)
    bench = inp.sectors_cfg["benchmark"]["krx_name"]
    if w is None or bench not in w:
        fs.add(Fact("S01", "코스피 주간 수익률", None, "%", None, "KRX", "missing"))
        return None
    ytd_base = pd.Timestamp(inp.data_date.year - 1, 12, 31)
    as_of = w.index[-1].strftime("%Y-%m-%d")
    kr = _rets(w[bench], ytd_base)
    fs.add(Fact("S01", "코스피 주간 수익률", kr["1w"], "%", as_of, "KRX 가공", "sector",
                context={"1m": kr["1m"], "3m": kr["3m"], "ytd": kr["ytd"]}))
    rows, missing = [], []
    for i, sc in enumerate(inp.sectors_cfg["sectors"]):
        name = sc["krx_name"]
        if name not in w or w[name].dropna().shape[0] < 2:
            missing.append(name)
            continue
        r = _rets(w[name], ytd_base)
        rs = (w[name] / w[bench]).dropna()
        rel4 = (rs / rs.shift(4) - 1) * 100
        win = w[name].dropna().iloc[-53:]
        pos = (win.iloc[-1] - win.min()) / (win.max() - win.min()) if win.max() > win.min() else None
        fid = f"S{11 + i:02d}"
        rel1 = None if r["1w"] is None or kr["1w"] is None else r["1w"] - kr["1w"]
        fs.add(Fact(fid, f"{name} 업종 주간 수익률", r["1w"], "%", as_of, "KRX 가공", "sector",
                    context={"1m": r["1m"], "3m": r["3m"], "ytd": r["ytd"], "rel_1w": rel1,
                             "z": zscore_last(rel4), "pos52": pos}))
        rows.append(dict(name=name, fid=fid, **r, z=zscore_last(rel4), rel1=rel1))
    df = pd.DataFrame(rows)
    if df.empty:
        return None
    above = int((df["1w"] > kr["1w"]).sum())
    fs.add(Fact("S02", "코스피 상회 업종 수(주간)", above, "개", as_of, "KRX 가공", "sector", context={"total": len(df)}))
    zz = df.dropna(subset=["z"]).sort_values("z")
    if len(zz):
        fs.add(Fact("S03", f"상대강도 변화 z-score 최고: {zz.iloc[-1]['name']}", zz.iloc[-1]["z"], "", as_of, "KRX 가공", "sector", digits=1))
        fs.add(Fact("S04", f"상대강도 변화 z-score 최저: {zz.iloc[0]['name']}", zz.iloc[0]["z"], "", as_of, "KRX 가공", "sector", digits=1))
    if missing:
        fs.sources["krx_sector_missing"] = ", ".join(missing)
    fs.extras["heatmap"] = [dict(name="코스피", fid="S01", **{k: _r1(v) for k, v in kr.items()}, z=None)] + [
        {k: (_r1(v) if isinstance(v, float) else v) for k, v in r.items() if k != "rel1"} for r in rows]
    return df


def _r1(v):
    return None if v is None or pd.isna(v) else round(float(v), 1)


def deep_facts(fs: FactSheet, inp: Inputs, monthly: dict, base: int = 0) -> None:
    for k, deep in enumerate(inp.sectors_cfg["deep"]):
        _deep_one(fs, inp, deep, monthly, base + k * 40)


def _deep_one(fs: FactSheet, inp: Inputs, deep: dict, monthly: dict, off: int) -> None:
    D = lambda n: f"D{off + n:02d}"  # noqa: E731
    name, codes = deep["name"], [s["code"] for s in deep["stocks"]]
    names = {s["code"]: s["name"] for s in deep["stocks"]}
    ex = {"name": name, "stocks": [], "chart": None}
    fs.extras.setdefault("deep", []).append(ex)
    stk = inp.krx_stk.data if inp.krx_stk and inp.krx_stk.ok else None
    w = _weekly(inp)
    bench = inp.sectors_cfg["benchmark"]["krx_name"]
    caps = None
    if stk is not None:
        caps = stk[stk["code"].isin(codes)].pivot_table(index="date", columns="code", values="mktcap").sort_index()
        caps = caps.dropna(axis=1, thresh=int(len(caps) * 0.9)).dropna()
    as_of = inp.data_date.isoformat()
    if caps is None or caps.empty or w is None or bench not in w:
        fs.add(Fact(D(1), f"{name} 바스켓 주간 수익률", None, "%", None, "KRX", "missing"))
        fs.add(Fact(D(2), f"{name} 바스켓 3개월 상대수익률", None, "%p", None, "KRX", "missing"))
    else:
        weekly_dates = w.index
        basket = caps.sum(axis=1).reindex(weekly_dates).dropna()
        br, kr = _rets(basket, None), _rets(w[bench].reindex(basket.index), None)
        as_of = basket.index[-1].strftime("%Y-%m-%d")
        rel3 = None if br["3m"] is None or kr["3m"] is None else br["3m"] - kr["3m"]
        fs.add(Fact(D(1), f"{name} 바스켓 주간 수익률", br["1w"], "%", as_of, "KRX 가공", "deep",
                    context={"1m": br["1m"], "3m": br["3m"], "kospi_3m": kr["3m"]}))
        fs.add(Fact(D(2), f"{name} 바스켓 3개월 상대수익률", rel3, "%p", as_of, "KRX 가공", "deep",
                    context={"1m_rel": None if br["1m"] is None or kr["1m"] is None else br["1m"] - kr["1m"]}))
        rs = (basket / w[bench].reindex(basket.index)).dropna()
        rsm = rs.groupby(rs.index.to_period("M")).last().iloc[-13:]
        ex["rs"] = {"labels": [str(p) for p in rsm.index], "values": [round(float(x / rsm.iloc[0] * 100), 1) for x in rsm]}
    # 밸류에이션: 시가총액(KRX) ÷ DART 재무
    fin = inp.dart.data if inp.dart and inp.dart.ok else None
    if fin is None or stk is None or caps is None or caps.empty:
        for n, lab, u in ((3, "섹터 PBR", "배"), (4, "섹터 PER(4개 분기 합산)", "배"), (7, "섹터 영업이익률(분기)", "%")):
            fs.add(Fact(D(n), f"{name} {lab}", None, u, None, "KRX·DART", "missing"))
    else:
        hist_pbr, hist_per, cur = [], [], {}
        for d in caps.index:
            q = pd.Period(d, "Q") - 1  # 해당 시점에 공시됐을 가능성이 높은 직전 분기
            pb = _sum_multiple(caps.loc[d], fin, "equity", q)
            pe = _sum_multiple(caps.loc[d], fin, "ni", q)
            hist_pbr.append(pb)
            hist_per.append(pe)
            cur = {"pbr": pb, "per": pe, "q": str(q)}
        hp, he = pd.Series(hist_pbr, dtype=float), pd.Series(hist_per, dtype=float)
        yrs = round((caps.index[-1] - caps.index[0]).days / 365.25)
        # PBR 밴드: 분기말(분기마다 마지막 관측) 분포. 최근 주간 관측이 분포를 과대 대표하지 않게 한다.
        hq = pd.Series(hist_pbr, index=caps.index, dtype=float).dropna()
        hq = hq.groupby(hq.index.to_period("Q")).last()
        bd = band(hq)
        pctx = {"pct_rank": pct_rank(hq, cur["pbr"]), "hist_years": yrs, "fin_q": cur["q"]}
        if bd:
            pctx.update({"p10": bd["p10"], "p25": bd["p25"], "median": bd["p50"], "p75": bd["p75"], "p90": bd["p90"],
                         "band_pos": band_position(cur["pbr"], bd), "band_quarters": len(hq)})
            ex["pbr_band"] = {"labels": [str(q) for q in hq.index], "values": [round(float(x), 2) for x in hq],
                              **{k: round(v, 2) for k, v in bd.items()}}
        fs.add(Fact(D(3), f"{name} 섹터 PBR", cur["pbr"], "배", as_of, "KRX·DART 가공", "deep", context=pctx))
        fs.add(Fact(D(4), f"{name} 섹터 PER(4개 분기 합산)", cur["per"], "배", as_of, "KRX·DART 가공", "deep",
                    context={"pct_rank": pct_rank(he[he > 0], cur["per"]), "hist_years": yrs, "fin_q": cur["q"],
                             "role": "보조 지표: 지난 4개 분기 이익 기준이라 이익 정점에서 낮아지는 경향이 있다"}))
        oc = opm_cycle(sector_opm(fin, list(caps.columns)))
        if oc:
            fs.add(Fact(D(7), f"{name} 섹터 영업이익률(분기)", oc["value"], "%", oc["quarter"], "DART 가공", "deep",
                        context={"chg_qoq": oc["chg_qoq"], "chg_yoy": oc["chg_yoy"], "pct_rank": oc["pct_rank"],
                                 "peak": oc["peak"], "peak_q": oc["peak_q"], "from_peak": oc["from_peak"],
                                 "since": oc["since"], "trend_2q": oc["trend_2q"]}))
            so = sector_opm(fin, list(caps.columns))
            ex["opm"] = {"labels": [str(q) for q in so.index], "values": [round(float(x), 1) for x in so],
                         "median": round(float(so.median()), 1)}
        else:
            fs.add(Fact(D(7), f"{name} 섹터 영업이익률(분기)", None, "%", None, "DART", "missing"))
        last_caps = caps.iloc[-1]
        for j, code in enumerate(codes):
            f = fin[fin["stock"] == code].sort_values("period")
            if code not in last_caps or f.empty:
                fs.add(Fact(D(11 + j), f"{names[code]} PBR", None, "배", None, "KRX·DART", "missing"))
                continue
            lq = f.dropna(subset=["op", "revenue"]).iloc[-1]
            yago = f[f["period"] == lq["period"] - 4]
            opm = lq["op"] / lq["revenue"] * 100 if lq["revenue"] else None
            opy = pct(lq["op"], yago["op"].iloc[0]) if len(yago) and yago["op"].iloc[0] > 0 else None
            pb = ttm_multiple(last_caps[code], f, "equity", lq["period"])
            pe = ttm_multiple(last_caps[code], f, "ni", lq["period"])
            fid = D(11 + j)
            fs.add(Fact(fid, f"{names[code]} PBR", pb, "배", as_of, "KRX·DART 가공", "deep",
                        context={"per": pe, "opm": opm, "op_yoy": opy, "quarter": str(lq["period"])}))
            ex["stocks"].append(dict(name=names[code], pbr=_r1(pb), per=_r1(pe), opm=_r1(opm), op_yoy=_r1(opy),
                                     q=str(lq["period"]), fid=fid))
    # 수출 분해: 금액 = 단가 대용치 × 중량
    hs = deep["export_hs"]
    r = inp.customs.get(hs["detail"])
    if r and r.ok:
        m = r.data.asfreq("MS")
        vy, wy = yoy(m["value"]).iloc[-1], yoy(m["weight"]).iloc[-1]
        uy = yoy(m["value"] / m["weight"]).iloc[-1]
        mid = next((c["fact"] for c in inp.series_cfg["series"] if c.get("hs") == hs["detail"] and c.get("fact")), None)
        mf = fs.get(mid) if mid else None
        new = bool(mf and mf.released_this_week)
        fs.add(Fact(D(5), f"{hs['detail_name']} 수출 단가 대용치 전년동월비", float(uy), "%", m.index[-1].strftime("%Y-%m"),
                    "관세청 가공", "deep", released_this_week=new, context={"weight_yoy": float(wy), "value_yoy": float(vy)}))
        fs.add(Fact(D(6), f"{name} 이번 주 신규 수출 데이터", "있음" if new else "없음", "", m.index[-1].strftime("%Y-%m"),
                    "관세청", "deep"))
        ys = yoy(m["value"]).dropna().iloc[-13:]
        ex["chart"] = {"labels": [t.strftime("%Y-%m") for t in ys.index], "export_yoy": [round(float(x), 1) for x in ys]}
    else:
        fs.add(Fact(D(5), f"{hs['detail_name']} 수출 단가 대용치 전년동월비", None, "%", None, "관세청", "missing"))
        fs.add(Fact(D(6), f"{name} 이번 주 신규 수출 데이터", None, "", None, "관세청", "missing"))
    ex["falsify_defaults"] = deep.get("falsify_defaults", [])


def _sum_multiple(caps_row: pd.Series, fin: pd.DataFrame, col: str, q: pd.Period) -> float | None:
    """섹터 배수 = Σ시가총액 ÷ Σ분모. 한 종목이라도 분모가 없으면 None."""
    dens = [denominator(fin[fin["stock"] == code], col, q) for code in caps_row.index]
    if any(d is None for d in dens) or sum(dens) <= 0:
        return None
    return float(caps_row.sum() / sum(dens))


def thesis_facts(fs: FactSheet, inp: Inputs) -> None:
    fs.extras["prev_thesis"] = inp.prev_thesis
    for i, th in enumerate(thesis.flat(inp.prev_thesis), start=1):
        fl = th.get("falsify", {})
        f = fs.by_label(fl.get("fact_label", ""))
        thr, op = fl.get("threshold"), fl.get("op", "<")
        try:
            thr = float(thr)
        except (TypeError, ValueError):
            thr = None
        label = f"지난주 판단 점검 {i}: {th.get('claim', '')[:60]}"
        if f is None or thr is None or not isinstance(f.value, (int, float)) or op not in OPS:
            fs.add(Fact(f"T{i:02d}", label, None, "", None, "가공", "thesis",
                        context={"condition": f"{fl.get('fact_label')} {op} {thr:g}" if isinstance(thr, (int, float)) else str(fl), "status": "점검 불가(결측 또는 라벨 불일치)"}))
            continue
        hit = OPS[op](f.value, thr)
        fresh = f.released_this_week or f.kind == "sector" or (f.kind == "deep" and f.source.startswith("KRX"))
        fs.add(Fact(f"T{i:02d}", label, f.value, f.unit, f.as_of, f"{f.id} 기준", "thesis", digits=f.digits,
                    context={"condition": f"{fl['fact_label']} {op} {thr:g}", "threshold": thr,
                             "margin": abs(f.value - thr), "triggered": "충족(판단 재검토)" if hit else "미충족",
                             "data": "신규" if fresh else "새 데이터 없음",
                             "stance": th.get("stance"), "fact": f.id,
                             **({"direction": f"{thesis.target(th['stance'], th['direction'])} 검토"} if th.get("direction") else {})}))


def calendar_facts(fs: FactSheet, inp: Inputs) -> None:
    """다음 7일 공식 일정(RV-06) → E Fact(값 = 한국 시각 표시) + 렌더용 extras."""
    if not inp.calendar:
        return
    from . import calendar as kcal

    cal = {"events": inp.calendar}
    ev = kcal.upcoming(inp.data_date, cal)
    for i, e in enumerate(ev, start=1):
        fs.add(Fact(f"E{i:02d}", f"다음 주 일정: {e['event_ko']}", e["when_ko"], "", e["date_kst"], e.get("scope", ""),
                    "calendar", context={"category": e.get("category"), "related": ", ".join(e.get("related_anchor_ids") or []) or None}))
    fs.extras["calendar"] = {"upcoming": [{**e, "fid": f"E{i:02d}"} for i, e in enumerate(ev, start=1)],
                             "warnings": kcal.horizon_warning(inp.data_date, cal), "last_dates": kcal.last_dates(cal)}


def build(inp: Inputs) -> tuple[FactSheet, dict]:
    fs = FactSheet(week=inp.week, data_date=inp.data_date.isoformat())
    monthly, daily, err = build_series(inp)
    macro_facts(fs, inp, monthly, daily, err)
    flow_facts(fs, inp)
    sector_facts(fs, inp)
    deep_facts(fs, inp, monthly)
    thesis_facts(fs, inp)
    calendar_facts(fs, inp)
    for name, r in [("ecos", None), ("krx", inp.krx_idx), ("krx_stock", inp.krx_stk), ("dart", inp.dart)]:
        if name == "ecos":
            bad = [k for k, v in inp.ecos.items() if not v.ok]
            fs.sources[name] = "ok" if inp.ecos and len(bad) < len(inp.ecos) else "실패"
            if bad:
                fs.sources["ecos_missing"] = ", ".join(bad)
        else:
            fs.sources[name] = "ok" if r and r.ok else (r.error if r else "미수집")
    cu = [r for r in inp.customs.values()]
    fs.sources["customs"] = "ok" if cu and all(r.ok for r in cu) else "; ".join(r.error or "" for r in cu if not r.ok) or "미수집"
    return fs, explorer_json(inp, monthly, err)
