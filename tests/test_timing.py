"""RV-01·RV-02: 발표·결정일 기준 시점 판정과 서술 속 시점 검사 (P1 회귀)."""
from datetime import date

import pandas as pd
import pytest

from kraw import compute
from kraw.factsheet import Fact, FactSheet
from kraw.schemas import SourceResult
from kraw.verify import check_section, timing_issues

BASE_CFG = {"start": "2016-01", "series": [
    {"id": "base", "name": "기준금리", "cat": "금리·통화", "unit": "%", "digits": 2, "source": "ecos", "stat": "722Y001",
     "cycle": "D", "items": ["0101000"], "transform": "level", "agg": "last", "fact": "M01", "release": "decision"},
    {"id": "cpi", "name": "소비자물가 상승률", "cat": "물가", "unit": "%", "digits": 1, "source": "ecos", "stat": "901Y009",
     "cycle": "M", "items": ["0"], "transform": "level", "fact": "M08"},
]}


def _base_rate() -> SourceResult:
    """ECOS 722Y001 실제 형식: 매일 값, 금통위 결정일(2026-11-26)에 3.00 → 3.25."""
    idx = pd.date_range("2025-01-01", "2026-12-03", freq="D")
    v = [3.25 if d >= pd.Timestamp("2026-11-26") else 3.0 for d in idx]
    return SourceResult(ok=True, data=pd.DataFrame({"value": v}, index=idx))


def _cpi() -> SourceResult:
    idx = pd.date_range("2025-01-01", "2026-11-01", freq="MS")
    return SourceResult(ok=True, data=pd.DataFrame({"value": [2.0] * (len(idx) - 1) + [2.7]}, index=idx))


def _facts(dd: date, prev: FactSheet | None = None, calendar=None) -> FactSheet:
    week = compute.week_range(dd)
    inp = compute.Inputs(BASE_CFG, {"deep": [], "sectors": [], "benchmark": {"krx_name": "코스피"}}, dd,
                         f"{dd.isocalendar()[0]}-W{dd.isocalendar()[1]:02d}", prev=prev, calendar=calendar or [])
    inp.ecos = {"base": _base_rate(), "cpi": _cpi()}
    fs = FactSheet(week=inp.week, data_date=dd.isoformat())
    monthly, daily, err = compute.build_series(inp)
    compute.macro_facts(fs, inp, monthly, daily, err)
    assert week[0].weekday() == 0
    return fs


def test_week_range_is_monday_to_friday():
    assert compute.week_range(date(2026, 12, 4)) == (date(2026, 11, 30), date(2026, 12, 4))
    assert compute.week_range(date(2026, 11, 27)) == (date(2026, 11, 23), date(2026, 11, 27))


def test_rate_decision_new_in_w48_existing_in_w49():
    """회귀: 11-26 금통위 결정 → W48(11-23~27) 신규, W49(11-30~12-04) 기존."""
    w48 = _facts(date(2026, 11, 27))
    m = w48.get("M01")
    assert m.released_at == "2026-11-26" and m.release_basis == "결정일"
    assert m.released_this_week is True
    w49 = _facts(date(2026, 12, 4), prev=w48)
    m = w49.get("M01")
    assert m.released_at == "2026-11-26" and m.released_this_week is False
    assert m.value == 3.25 and m.context["prev_week"] == 3.25 and m.context["chg_bp"] == 0
    assert m.context["compare_basis"].startswith("직전 회차")
    assert m.obs_date == "2026-12-03"     # 관측일은 마지막 관측, 판정에는 쓰지 않는다


def test_w49_without_previous_report_compares_with_previous_friday():
    m = _facts(date(2026, 12, 4)).get("M01")
    assert m.released_this_week is False and m.context["prev_week"] == 3.25 and m.context["chg_bp"] == 0
    assert m.context["compare_basis"] == "직전 금요일(2026-11-27)"


def test_monthly_release_from_official_calendar():
    cal = [{"date_kst": "2026-12-02", "related_anchor_ids": ["M08"], "period": "2026-11", "event_ko": "11월 소비자물가동향"}]
    m = _facts(date(2026, 12, 4), calendar=cal).get("M08")
    assert m.released_at == "2026-12-02" and m.release_basis == "공식 발표 일정" and m.released_this_week
    m = _facts(date(2026, 12, 11), calendar=cal).get("M08")
    assert m.released_this_week is False
    m = _facts(date(2026, 12, 4)).get("M08")          # 일정도 직전 회차도 없으면 미상, 신규로 세지 않는다
    assert m.released_at is None and m.release_basis == "발표일 미상" and not m.released_this_week


def test_new_since_last_label_is_not_carried_over():
    """12월 둘째 주에 들어온 수출 값이 셋째·넷째 주 표에도 '갱신'으로 남던 오류."""
    from kraw.render import shown_basis

    def fact(basis, new=False):
        return Fact("M14", "메모리 수출 증가율", 296.6, "%", "2026-11", "관세청", "macro", released_this_week=new, release_basis=basis)
    assert compute.carried_basis(fact("직전 회차 이후 갱신", True)) == "새 발표 없음"
    assert compute.carried_basis(fact("새 발표 없음")) == "새 발표 없음"
    assert compute.carried_basis(fact("공식 발표 일정")) == "공식 발표 일정" and compute.carried_basis(fact("")) == "발표일 미상"
    assert shown_basis(fact("직전 회차 이후 갱신", True)) == "직전 회차 이후 갱신"
    assert shown_basis(fact("직전 회차 이후 갱신")) == "새 발표 없음"


# ───────────── RV-02 시점 검사기 ─────────────
def _fs49() -> FactSheet:
    return _facts(date(2026, 12, 4), prev=_facts(date(2026, 11, 27)))


@pytest.mark.parametrize("bad", [
    "[관찰] 기준금리는 12월 2일 3.00%에서 3.25%로 올랐다[M01].",          # 날짜가 결정일과 다름
    "[관찰] 이번 주 새로 들어온 숫자는 기준금리 결정이다[M01].",             # 지난주 결정을 이번 주로
    "[해석] 금리 인상 주에 기준금리가 3.25%가 됐다[M01].",                  # '인상 주' = 이번 주로 읽힘
])
def test_timing_checker_catches_wrong_dates(bad):
    fs = _fs49()
    assert timing_issues(bad, fs), bad
    chk = check_section("macro", bad, fs, {})
    assert any(i["type"] == "timing" for i in chk.issues)


@pytest.mark.parametrize("good", [
    "[관찰] 기준금리는 지난주 11월 26일 금통위에서 3.25%로 올랐다[M01].",
    "[관찰] 이번 주 새로 발표된 월간 지표는 없다[M01].",
    "[관찰] 기준금리는 3.25%다[M01].",
])
def test_timing_checker_accepts_correct_text(good):
    assert timing_issues(good, _fs49()) == []


def test_same_week_claim_across_weeks_is_flagged():
    fs = _fs49()
    fs.add(Fact("S01", "코스피 주간 수익률", 6.6, "%", "2026-12-04", "KRX 가공", "sector",
                obs_date="2026-12-04", released_at="2026-12-04", release_basis="관측일(일별 시장 데이터)"))
    assert timing_issues("[관찰] 금리 인상과 코스피 상승은 같은 주에 나타났다[M01][S01].", fs)


def test_persistent_timing_issue_gets_deterministic_replacement():
    from kraw.verify import apply_fallbacks
    fs = _fs49()
    text = "[관찰] 기준금리는 12월 2일 3.00%에서 3.25%로 25bp 올랐다[M01]. 국고채는 생략한다."
    chk = check_section("macro", text, fs, {})
    out, repl = apply_fallbacks(text, chk.issues, fs)
    assert repl and "12월 2일" not in out and "결정 2026-11-26" in out and out.startswith("[관찰] 기준금리 3.25%")
    assert check_section("macro", out, fs, {}).ok
    assert out.endswith("국고채는 생략한다.")
