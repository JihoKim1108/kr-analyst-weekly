"""경제지표 비교 화면(research-ui explorer.js)의 자료. 한국은행·관세청 계열에 코스피 등락률, 외국인 매매, 미국 금리를 더한다."""
from __future__ import annotations

import csv
import io
import json
import urllib.request
from pathlib import Path

import pandas as pd
import yaml

from . import longrun

ROOT = Path(__file__).resolve().parents[2]
US_RATES = ROOT / "data" / "us_rates.csv"
FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id="
SHORT = {"spr": "10년−3년 금리차", "cred": "회사채 가산금리(AA−)", "cpi": "소비자물가", "core": "근원물가", "ex": "전체 수출", "semi": "반도체 수출", "mem": "메모리 수출", "up": "메모리 수출 단가",
         "cli": "경기선행지수", "cci": "경기동행지수", "gdp": "실질 GDP", "ip": "산업생산", "rt": "소매판매", "cx": "설비투자", "bsi": "제조업 체감경기(BSI)", "un": "실업률", "er": "고용률(15세 이상)",
         "jb": "취업자 증감", "im": "전체 수입", "ppi": "생산자물가", "hp": "주택 매매가격", "m2": "통화량(M2)", "hh": "가계대출"}
ORDER = ["주가·수급", "금리·통화", "환율", "물가", "경기·생산", "고용", "무역·대외", "심리·자산"]
# 통계청 기준순환일(제11순환기 정점 2017년 9월, 저점 2020년 5월). 그 뒤의 정점은 아직 공식 발표가 없다.
SLOWDOWNS = [["2017-09-30", "2020-05-31"]]

SETS = [
    {"id": "main", "name": "주가와 수출", "why": "한국 상장사 이익은 수출, 특히 반도체를 따라 움직입니다. 코스피와 수출 증가율을 같은 날짜에 맞춰 봅니다.",
     "panels": [{"title": "코스피, 1년 전 대비(%)", "ids": ["kospi"]}, {"title": "수출, 1년 전 대비(%)", "ids": ["ex", "semi"]}]},
    {"id": "fx", "name": "환율과 외국인", "why": "외국인이 주식을 팔고 나가면 원화가 약해지는 때가 많습니다.",
     "panels": [{"title": "원/달러", "ids": ["usd"]}, {"title": "외국인 순매수, 12개월 합계(조원)", "ids": ["foreign"]}]},
    {"id": "gap", "name": "한미 금리", "why": "미국 금리가 더 높을수록 달러로 돈이 옮겨 갈 이유가 커집니다.",
     "panels": [{"title": "10년 국채(%)", "ids": ["ktb10", "us10"]}, {"title": "한국 − 미국(%p)", "ids": ["gap10", "gapb"]}]},
    {"id": "cpi", "name": "물가와 기준금리", "why": "물가가 목표 2%에서 멀어지면 한국은행의 금리 결정이 달라집니다.",
     "panels": [{"title": "물가, 1년 전 대비(%)", "ids": ["cpi", "core"], "ref": 2, "ref_label": "한국은행 목표 2%"}, {"title": "금리(%)", "ids": ["base", "ktb3"]}]},
    {"id": "cycle", "name": "경기", "why": "선행지수는 앞으로의 경기를, 동행지수는 지금의 경기를 보여 줍니다.",
     "panels": [{"title": "순환변동치", "ids": ["cli", "cci"], "ref": 100, "ref_label": "장기 추세 100"}, {"title": "1년 전 대비(%)", "ids": ["ip", "rt"]}]},
    {"id": "chip", "name": "반도체", "why": "수출 금액이 가격 때문에 늘었는지, 물량 때문에 늘었는지 나눠 봅니다.",
     "panels": [{"title": "수출 금액, 1년 전 대비(%)", "ids": ["semi", "mem"]}, {"title": "수출 단가, 1년 전 대비(%)", "ids": ["up"]}]},
    {"id": "credit", "name": "신용과 돈", "why": "회사채 가산금리가 벌어지면 기업이 돈을 빌리기 어려워진다는 뜻입니다.",
     "panels": [{"title": "금리차(bp)", "ids": ["cred", "spr"]}, {"title": "1년 전 대비(%)", "ids": ["m2", "hh"]}]},
]


def fetch_us(path: Path = US_RATES) -> None:
    """미국 10년 금리와 기준금리(월평균). 실패하면 지난 값을 그대로 쓴다."""
    try:
        cols = {}
        for sid in ("GS10", "FEDFUNDS"):
            with urllib.request.urlopen(FRED + sid, timeout=40) as r:
                rows = list(csv.reader(io.StringIO(r.read().decode("utf-8"))))[1:]
            cols[sid] = {d[:7]: float(v) for d, v in rows if v not in ("", ".")}
        yms = sorted(set(cols["GS10"]) & set(cols["FEDFUNDS"]))
        if len(yms) < 200:
            raise ValueError("자료가 너무 짧음")
        path.write_text("ym,us10,usff\n" + "".join(f"{y},{cols['GS10'][y]},{cols['FEDFUNDS'][y]}\n" for y in yms if y >= "2015-01"), encoding="utf-8")
    except Exception as e:  # noqa: BLE001 - 비교용 자료라 실패해도 발행은 계속한다
        print(f"  ⚠ 미국 금리를 새로 받지 못해 지난 값을 씀: {str(e)[:120]}")


def saved(cfg: dict | None = None) -> dict | None:
    """키 없이 사이트를 다시 만들 때: 정의(series.yaml)와 저장된 값(data/explorer.json)을 합친다."""
    from .compute import SRC_NAME
    p = ROOT / "data" / "explorer.json"
    if not p.exists():
        return None
    cfg = cfg or yaml.safe_load((ROOT / "config/series.yaml").read_text(encoding="utf-8"))
    d = json.loads(p.read_text(encoding="utf-8"))
    v, cats, out = {s["id"]: s["v"] for s in d["series"]}, [], []
    for c in cfg["series"]:
        if c["cat"] not in cats:
            cats.append(c["cat"])
        out.append({"id": c["id"], "n": c["name"], "c": cats.index(c["cat"]), "u": c["unit"], "d": c["digits"], "q": c.get("cycle") == "Q", "v": v.get(c["id"]),
                    "s": SRC_NAME[c["source"]] if c["source"] != "derived" else "ECOS·관세청 가공"})
    n = max((len(x) for x in v.values() if x), default=0)
    return {"start": d["start"], "n": n, "cats": cats, "series": out}


def _ser(sid: str, name: str, group: str, unit: str, d: int, src: str, v: list, f: str = "월", k: str = "abs") -> dict:
    return {"id": sid, "n": name, "g": ORDER.index(group), "u": unit, "d": d, "src": src, "f": f, "x": "m", "k": k, "v": v}


def payload(explorer: dict, upto: str | None = None) -> dict:
    """upto: 끝난 마지막 달. 코스피와 외국인 매매는 덜 끝난 달을 넣지 않는다."""
    idx = [str(p) for p in pd.period_range(explorer["start"], periods=explorer["n"], freq="M")]
    m = longrun.load()
    m = m[m.index <= (upto or idx[-1])]
    cut = lambda s, d: [None if x not in s.index or pd.isna(s[x]) else round(float(s[x]), d) for x in idx]  # noqa: E731
    kospi = ((1 + m["kospi_r"] / 100).rolling(12).apply(lambda x: x.prod(), raw=True) - 1) * 100
    out = [_ser("kospi", "코스피(1년 전 대비)", "주가·수급", "%", 1, "한국은행 ECOS 가공", cut(kospi, 1)),
           _ser("foreign", "외국인 순매수(12개월 합계)", "주가·수급", "조원", 1, "한국은행 ECOS 가공", cut(m["foreign"].rolling(12).sum() / 1e4, 1))]
    by = {}
    for s in explorer["series"]:
        if s["v"] and any(x is not None for x in s["v"]):
            by[s["id"]] = s["v"]
            out.append(_ser(s["id"], SHORT.get(s["id"], s["n"]), explorer["cats"][s["c"]], s["u"], s["d"], s["s"], s["v"], "분기" if s["q"] else "월", "pct" if s["u"] == "원" else "abs"))
    if US_RATES.exists():
        us = pd.read_csv(US_RATES, index_col="ym")
        u10, uff = cut(us["us10"], 2), cut(us["usff"], 2)
        sub = lambda a, b: [None if x is None or y is None else round(x - y, 2) for x, y in zip(a, b)]  # noqa: E731
        out += [_ser("us10", "미국 국채 10년", "금리·통화", "%", 2, "FRED", u10), _ser("usff", "미국 기준금리", "금리·통화", "%", 2, "FRED", uff)]
        if "ktb10" in by and "base" in by:
            out += [_ser("gap10", "10년 금리차(한국−미국)", "금리·통화", "%p", 2, "ECOS·FRED 가공", sub(by["ktb10"], u10)),
                    _ser("gapb", "기준금리차(한국−미국)", "금리·통화", "%p", 2, "ECOS·FRED 가공", sub(by["base"], uff))]
    return {"grids": {"m": {"month": explorer["start"]}}, "groups": ORDER, "recess": SLOWDOWNS, "sets": SETS, "series": out}


def dump(p: dict) -> str:
    return json.dumps(p, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
