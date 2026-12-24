"""Phase 2: 계산 단위 테스트 — 손으로 검산한 값과 비교."""
from datetime import date

import numpy as np
import pandas as pd
import pytest

from kraw import compute, thesis
from kraw.factsheet import Fact, FactSheet
from kraw.schemas import SourceResult


def test_pct():
    assert compute.pct(110, 100) == pytest.approx(10.0)
    assert compute.pct(95, 100) == pytest.approx(-5.0)
    assert compute.pct(1, 0) is None


def test_yoy_monthly():
    idx = pd.date_range("2025-01-01", periods=13, freq="MS")
    s = pd.Series([100] * 12 + [123.4], index=idx)
    assert compute.yoy(s).iloc[-1] == pytest.approx(23.4)  # 123.4/100 − 1


def test_yoy_quarterly():
    s = pd.Series([100, 101, 102, 103, 110], index=pd.date_range("2025-03-01", periods=5, freq="3MS"))
    assert compute.yoy(s, 4).iloc[-1] == pytest.approx(10.0)


def test_zscore_hand():
    s = pd.Series([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], dtype=float)
    # 평균 5.5, 모표준편차 sqrt(8.25)=2.8723 → (10−5.5)/2.8723 = 1.5667
    assert compute.zscore_last(s) == pytest.approx(1.5667, abs=1e-4)
    assert compute.zscore_last(pd.Series([1.0] * 10)) is None


def test_pct_rank():
    assert compute.pct_rank(pd.Series([1, 2, 3, 4]), 3) == 0.75


def test_vol20():
    r = np.log(pd.Series(np.exp(np.cumsum([0.01, -0.01] * 15))))
    v = compute.vol20(np.exp(r))
    # 수익률이 ±0.01 교대 → 표본표준편차 0.01026, × √252 × 100 = 16.29
    assert v.iloc[-1] == pytest.approx(0.0102598 * np.sqrt(252) * 100, rel=1e-3)


def _fin():
    per = pd.period_range("2025Q1", "2025Q4", freq="Q")
    return pd.DataFrame({"stock": "A", "period": per, "ni": [10, 20, 30, 40], "equity": [500, 510, 520, 1000],
                         "op": [1, 2, 3, 4], "revenue": [10, 10, 10, 10]})


def test_per_pbr():
    f = _fin()
    assert compute.ttm_multiple(1000, f, "ni", pd.Period("2025Q4")) == pytest.approx(10.0)  # 1000/(10+20+30+40)
    assert compute.ttm_multiple(1000, f, "equity", pd.Period("2025Q4")) == pytest.approx(1.0)
    assert compute.ttm_multiple(1000, f, "ni", pd.Period("2025Q3")) is None  # 4개 분기 미만
    f.loc[3, "ni"] = -100
    assert compute.ttm_multiple(1000, f, "ni", pd.Period("2025Q4")) is None  # 적자


def test_sum_multiple_sector():
    f = pd.concat([_fin(), _fin().assign(stock="B", ni=[5, 5, 5, 5])])
    caps = pd.Series({"A": 1000.0, "B": 200.0})
    # (1000+200)/(100+20) = 10
    assert compute._sum_multiple(caps, f, "ni", pd.Period("2025Q4")) == pytest.approx(10.0)


def _inputs(prev=None, thesis=None):
    series_cfg = {"start": "2016-01", "series": [
        {"id": "cpi", "name": "소비자물가 상승률", "cat": "물가", "unit": "%", "digits": 1, "source": "ecos", "stat": "X", "cycle": "M",
         "items": ["0"], "transform": "yoy", "fact": "M08", "how": "t"}]}
    idx = pd.date_range("2015-01-01", "2026-11-01", freq="MS")
    lv = pd.Series(100 * 1.02 ** (np.arange(len(idx)) / 12), index=idx)
    ecos = {"cpi": SourceResult(True, lv.to_frame("value"), None, date(2026, 11, 1))}
    days = pd.date_range("2025-11-07", periods=60, freq="7D")
    rows = []
    for i, d in enumerate(days):
        rows.append({"date": d, "name": "코스피", "close": 100 * (1.01 ** i)})
        rows.append({"date": d, "name": "전기·전자", "close": 100 * (1.02 ** i)})
        rows.append({"date": d, "name": "화학", "close": 100.0})
    krx_idx = SourceResult(True, pd.DataFrame(rows), None, days[-1].date())
    sectors_cfg = {"benchmark": {"krx_name": "코스피"}, "sectors": [{"key": "e", "krx_name": "전기·전자"}, {"key": "c", "krx_name": "화학"}],
                   "deep": []}
    return compute.Inputs(series_cfg, sectors_cfg, days[-1].date(), "2026-W52", ecos=ecos, krx_idx=krx_idx,
                          prev=prev, prev_thesis=thesis or [])


def test_build_macro_and_sector_facts():
    fs, ex = compute.build(_inputs())
    m = fs.get("M08")
    assert m.value == pytest.approx(2.0) and m.as_of == "2026-11"  # 1.02^1 − 1
    s01 = fs.get("S01")
    assert s01.value == pytest.approx(1.0)  # 주간 1%
    assert s01.context["1m"] == pytest.approx((1.01 ** 4 - 1) * 100, abs=0.05)
    assert fs.get("S02").value == 1 and fs.get("S02").context["total"] == 2  # 전기·전자만 코스피 상회
    e = fs.get("S11")
    assert e.context["rel_1w"] == pytest.approx(1.0) and e.context["pos52"] == 1.0
    assert fs.get("S12").context["pos52"] is None  # 변동 없음
    assert ex["series"][0]["v"][0] == pytest.approx(2.0) and ex["start"] == "2016-01"
    assert "close" not in fs.to_json()  # KRX 원시값 없음


def test_released_this_week_and_thesis():
    prev = FactSheet("2026-W51", "2026-12-18", [Fact("M08", "소비자물가 상승률", 2.1, "%", "2026-10", "ECOS", "macro")])
    th = [{"sector": "x", "stance": "우호", "claim": "물가 안정", "falsify": {"fact_label": "소비자물가 상승률", "op": ">", "threshold": 3}},
          {"sector": "x", "stance": "우호", "claim": "없는 라벨", "falsify": {"fact_label": "없음", "op": "<", "threshold": 0}}]
    fs, _ = compute.build(_inputs(prev, thesis.parse(th)))
    assert fs.get("M08").released_this_week is True
    t1, t2 = fs.get("T01"), fs.get("T02")
    assert t1.context["triggered"] == "미충족" and t1.context["margin"] == pytest.approx(1.0) and t1.context["data"] == "신규"
    assert "점검 불가" in t2.context["status"]


def test_missing_source_marks_missing():
    inp = _inputs()
    inp.ecos = {"cpi": SourceResult.fail("ECOS 장애")}
    inp.krx_idx = SourceResult.fail("KRX 장애")
    fs, ex = compute.build(inp)
    assert fs.get("M08").kind == "missing" and fs.get("S01").kind == "missing"
    assert ex["series"][0]["v"] is None and ex["series"][0]["err"] == "ECOS 장애"


def test_fact_rounding():
    f = Fact("M02", "국고채 3년", 2.71449, "%", "2026-12-04", "ECOS", "macro", digits=2, context={"pct_rank": 0.7777})
    assert f.value == 2.71 and f.context["pct_rank"] == 0.78
