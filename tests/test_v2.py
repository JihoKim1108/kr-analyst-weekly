"""개정 v2: 일정(RV-06), 수급(RV-10), PBR 밴드·이익률 사이클(RV-11), 문체(RV-14), 각주(RV-15)."""
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from kraw import calendar as kcal
from kraw import compute, verify
from kraw.factsheet import Fact, FactSheet
from kraw.render import Footnotes, check_page, partial
from kraw.schemas import SourceResult

CAL = {"events": [
    {"id": "a", "date_kst": "2026-12-16", "time_kst": "08:00", "event_ko": "고용동향", "scope": "국내", "related_anchor_ids": [],
     "source_url": "https://mods.go.kr/"},
    {"id": "b", "date_et": "2026-12-10", "time_et": "08:30", "event_ko": "미국 CPI", "scope": "미국", "related_anchor_ids": [],
     "source_url": "https://www.bls.gov/"},
    {"id": "c", "date_et": "2027-04-13", "time_et": "08:30", "event_ko": "미국 CPI 3월", "scope": "미국", "related_anchor_ids": [],
     "source_url": "https://www.bls.gov/"},
    {"id": "d", "date_et": "2026-12-09", "time_et": None, "event_ko": "FOMC", "scope": "미국", "related_anchor_ids": [],
     "source_url": "https://www.federalreserve.gov/"},
]}


def _cal(tmp_path: Path) -> dict:
    import yaml

    p = tmp_path / "cal.yaml"
    p.write_text(yaml.safe_dump({"checked_on": "2026-12-06", "events": [dict(e) for e in CAL["events"]]}, allow_unicode=True))
    return kcal.load(p)


def test_calendar_kst_conversion_and_window(tmp_path):
    cal = _cal(tmp_path)
    b = next(e for e in cal["events"] if e["id"] == "b")
    assert (b["date_kst"], b["time_kst"]) == ("2026-12-10", "22:30")          # 12월: EST(UTC−5) → KST +14h
    c = next(e for e in cal["events"] if e["id"] == "c")
    assert (c["date_kst"], c["time_kst"]) == ("2027-04-13", "21:30")          # 서머타임(EDT, UTC−4) → +13h
    d = next(e for e in cal["events"] if e["id"] == "d")
    assert d["time_kst"] is None and "발표 시각 미기재" in d["when_ko"]
    ids = [e["id"] for e in kcal.upcoming(date(2026, 12, 4), cal)]
    assert ids == ["d", "b"]                                                  # 발행일 12/4부터 7일, 시간순
    assert [e["id"] for e in kcal.upcoming(date(2026, 12, 16), cal)] == ["a"]   # 발행일 당일 일정도 넣는다
    assert kcal.upcoming(date(2026, 12, 24), cal) == [] and [e["id"] for e in kcal.following(date(2026, 12, 24), cal)] == ["c"]
    assert [e["id"] for e in kcal.upcoming(date(2026, 12, 11), cal)] == ["a"]


def test_calendar_horizon_warning_per_scope(tmp_path):
    cal = _cal(tmp_path)
    w = kcal.horizon_warning(date(2026, 12, 6), cal)
    # 기관별로 본다: BLS는 2027-04까지 있어 경고 없음. 연준·국가데이터처는 60일 안에 끝난다
    assert [x.split(" 일정")[0] for x in w] == ["미국 연준", "국내 국가데이터처"] and "2026-12-16" in w[1]


def test_real_calendar_file_is_official_only():
    cal = kcal.load()
    assert cal["checked_on"] == "2026-12-24"
    bok = [e["date_kst"] for e in cal["events"] if e["id"].startswith("bok-2027")]
    assert bok == ["2027-01-14", "2027-02-25", "2027-04-09", "2027-05-27", "2027-07-15", "2027-08-26", "2027-10-15", "2027-11-25"]
    w = kcal.horizon_warning(date(2026, 12, 24), cal)      # 한국은행 2027년 일정이 있어도 국가데이터처 빈자리는 알린다
    assert len(w) == 1 and "국가데이터처" in w[0]
    for e in cal["events"]:
        assert e["source_url"].startswith(("https://www.bok.or.kr/", "https://mods.go.kr/", "https://www.bls.gov/",
                                           "https://www.federalreserve.gov/")), e["id"]
    assert any(e["id"] == "bok-2026-11-26" for e in cal["events"])


def _fs(*facts: Fact) -> FactSheet:
    fs = FactSheet(week="2026-W49", data_date="2026-12-04")
    for f in facts:
        fs.add(f)
    return fs


def _inputs(**kw) -> compute.Inputs:
    import yaml

    root = Path(__file__).resolve().parents[1]
    series = yaml.safe_load((root / "config/series.yaml").read_text(encoding="utf-8"))
    sectors = yaml.safe_load((root / "config/sectors.yaml").read_text(encoding="utf-8"))
    return compute.Inputs(series, sectors, date(2026, 12, 4), "2026-W49", **kw)


def test_flow_facts_scale_and_sums():
    idx = pd.date_range("2025-11-01", "2026-10-01", freq="MS")
    vals = [1_000_000.0] * 11 + [-18_675_695.0]                               # 백만원
    r = SourceResult(ok=True, data=pd.DataFrame({"value": vals}, index=idx))
    inp = _inputs(flows={"F01": r})
    fs = FactSheet(week="2026-W49", data_date="2026-12-04")
    compute.flow_facts(fs, inp)
    f = fs.get("F01")
    assert f.value == pytest.approx(-18.7) and f.unit == "조원" and f.as_of == "2026-10"
    assert f.context["sum_3m"] == pytest.approx(-16.7) and f.context["sum_12m"] == pytest.approx(-7.7)
    assert f.context["direction"] == "순매도" and f.kind == "flow"
    assert f.released_this_week is False and f.release_basis == "발표일 미상"   # 발표일 모르면 신규로 세지 않는다
    assert fs.get("F02").kind == "missing"                                    # 받지 못한 투자자는 결측


def test_band_and_position():
    b = compute.band(pd.Series(range(1, 21), dtype=float))
    assert b["p50"] == pytest.approx(10.5) and b["p25"] < b["p75"]
    assert compute.band(pd.Series([1.0] * 7)) is None                          # 8개 분기 미만
    assert compute.band_position(25, b) == "밴드 최상단(90% 초과)"
    assert compute.band_position(10, b) == "밴드 중간(25~75%)"
    assert compute.band_position(0.5, b) == "밴드 최하단(10% 미만)"


def test_sector_opm_and_cycle():
    per = pd.period_range("2024Q1", "2026Q2", freq="Q")
    rows = []
    for i, p in enumerate(per):
        rows.append({"stock": "A", "period": p, "op": 10 + i, "revenue": 100})
        rows.append({"stock": "B", "period": p, "op": 5, "revenue": 100})
    rows.append({"stock": "A", "period": pd.Period("2026Q3"), "op": 50, "revenue": 100})   # B 없음 → 제외
    s = compute.sector_opm(pd.DataFrame(rows), ["A", "B"])
    assert str(s.index[-1]) == "2026Q2" and s.iloc[-1] == pytest.approx((19 + 5) / 200 * 100)
    c = compute.opm_cycle(s)
    assert c["chg_qoq"] == pytest.approx(0.5) and c["chg_yoy"] == pytest.approx(2.0)
    assert c["trend_2q"] == "상승" and c["from_peak"] == pytest.approx(0.0) and c["pct_rank"] == 1.0


def test_style_limits_hypothesis_and_hedges():
    text = ("[해석] A가 B를 이끈다는 것은 가설이다[M01].\n\n[해석] C도 가설이다[M02]. "
            "D는 확인되지 않았다[M02]. E는 오른다[M02].")
    issues = verify.style_issues(text)
    assert [i["sentence"].split("[M")[0] for i in issues] == ["[해석] C도 가설이다", "D는 확인되지 않았다"]
    assert verify.style_issues("[해석] 단정형 문장이다[M01]. 하나만 가설이다[M01].") == []


def test_deep_basis_and_per_primary():
    fs = _fs(Fact("D03", "반도체 섹터 PBR", 2.1, "배", "2026-12-04", "KRX·DART 가공", "deep", context={"band_pos": "밴드 중간(25~75%)"}),
             Fact("D04", "반도체 섹터 PER(4개 분기 합산)", 8.0, "배", "2026-12-04", "KRX·DART 가공", "deep"),
             Fact("D07", "반도체 섹터 영업이익률(분기)", 30.0, "%", "2026Q3", "DART 가공", "deep", context={"trend_2q": "상승"}))
    bad = "### 밸류에이션\n\n[해석] PER이 8.0배로 저평가다[D04]."
    types = [i["type"] for i in verify.deep_issues(bad, fs)]
    assert types.count("missing_basis") == 2 and "per_primary" in types
    good = ("[관찰] PBR 2.1배는 밴드 중간이다[D03]. 영업이익률은 30.0%다[D07]. "
            "PER 8.0배는 이익 정점에서 낮아지는 경향이 있어 보조로만 보면 낮은 편이다[D04].")
    assert verify.deep_issues(good, fs) == []
    para = verify.basis_paragraph(fs)
    assert "[D03]" in para and "[D07]" in para and verify.deep_issues(para, fs) == []


def test_forbidden_word_ignores_net_buying():
    fs = _fs(Fact("F01", "외국인 주식 순매수(월간)", -18.7, "조원", "2026-10", "ECOS", "flow"))
    cfg = {"forbidden_words": ["매수", "매도"]}
    assert not [i for i in verify.check_section("macro", "외국인은 18.7조원 순매도했다[F01].", fs, cfg).issues
                if i["type"] == "forbidden_word"]
    assert [i for i in verify.check_section("macro", "매수 관점이다.", fs, cfg).issues if i["type"] == "forbidden_word"]


def test_footnotes_one_marker_per_paragraph():
    fs = _fs(Fact("M08", "소비자물가 상승률", 2.7, "%", "2026-11", "ECOS", "macro"),
             Fact("M09", "근원물가 상승률", 2.1, "%", "2026-11", "ECOS", "macro"))
    h = Footnotes(fs).html("물가는 올랐다[M08][M09]. 다음 문장이다[M08].")
    assert h.count('class="ru-fn-btn"') == 1 and 'data-count="2">근거 2개</button>' in h
    assert "[M08]" not in h and "M08M09" not in h
    assert h.count('<ol class="ru-fn-list"') == 1 and h.count("<li>") == 2      # 문단 끝 목록은 중복 없이
    assert h.startswith("<p>") and "다음 문장이다" in h.split("</p>")[0]          # 문단이 쪼개지지 않음
    head = partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV=' aria-current="page"', CUR_APT="")
    foot = partial("site-footer.html", SOURCES="<p>ECOS</p>", DISCLAIMER="<p>면책</p>", GENERATED="<p>생성</p>")
    page = (head + '<header id="report-head"></header>' + "".join(
        f'<section id="{i}"></section>' for i in ("sec-review", "sec-macro", "sec-flows", "sec-sector", "sec-deep",
                                                  "sec-calendar", "sec-risk", "sec-limits", "sec-archive"))
            + h + foot)
    assert check_page(page) == []
    assert "raw evidence IDs in body text" in check_page(page.replace("올랐다", "올랐다 [M08]"))
    lede = page.replace("</footer>", '</footer><p class="ru-lede">결론<ol class="ru-fn-list"><li>x</li></ol></p>')
    assert "block element inside a paragraph (parser would split it)" in check_page(lede)
    bad_shell = page.replace('class="ru-brand"', 'class="ru-brand-x"')
    assert any("RV-16" in p for p in check_page(bad_shell))


def test_calendar_dates_in_event_facts_are_allowed():
    fs = _fs(Fact("E01", "다음 주 일정: FOMC 통화정책 결정(12/08~09일 회의)", "미국 동부 12/9(수) · 발표 시각 미기재", "",
                  "2026-12-09", "미국", "calendar"))
    assert verify.timing_issues("12월 8일부터 회의가 열린다[E01].", fs) == []
    assert verify.timing_issues("12월 15일에 회의가 열린다[E01].", fs)


def test_tidy_text_and_minus_check():
    from kraw.render import tidy_text
    out = tidy_text("<p>원/달러는 1321.0원, 수익률 -26.2%, 2026-12-04, 10Y-3Y</p><script>x=-1</script>")
    assert "1,321.0원" in out and "−26.2%" in out and "2026-12-04" in out and "10Y-3Y" in out and "x=-1" in out
    head = partial("site-header.html", CUR_HOME="", CUR_PF="", CUR_INV="", CUR_APT="")
    foot = partial("site-footer.html", SOURCES="<p>a</p>", DISCLAIMER="<p>b</p>", GENERATED="<p>c</p>")
    assert "ASCII hyphen used as minus sign in visible text" in check_page(head + "<p>수익률 -26.2%</p>" + foot)
    from kraw.render import tidy_plain
    assert tidy_plain("원/달러는 1321.0원, -1.6%") == "원/달러는 1,321.0원, −1.6%"


def test_rendered_style_frequency_per_section():
    from kraw.render import style_page_problems
    ok = '<section id="sec-macro"><p>단정이다. 다만 원인은 확인되지 않았다.</p></section>'
    assert style_page_problems(ok) == []
    bad = '<section id="sec-macro"><p>가설이다. 또 가설이다. 불확실하다.</p></section>'
    assert style_page_problems(bad) and "sec-macro" in style_page_problems(bad)[0]


def test_heatmap_rows_excess_levels_and_order():
    from kraw.render import heat_level, heat_rows
    fs = _fs()
    fs.extras["heatmap"] = [
        {"name": "코스피", "fid": "S01", "1w": 2.0, "1m": 1.0, "3m": 0.0, "ytd": 10.0, "z": None},
        {"name": "A", "fid": "S10", "1w": 1.0, "1m": 1.0, "3m": 25.0, "ytd": None, "z": -1.2},
        {"name": "B", "fid": "S11", "1w": 9.0, "1m": -5.0, "3m": 0.0, "ytd": 10.0, "z": 0.2},
    ]
    rows = heat_rows(fs)
    assert [r["name"] for r in rows] == ["코스피", "B", "A"]                    # 코스피 고정, 1주 초과수익 순
    b = rows[1]["cells"]
    assert (b[0]["lvl"], b[0]["ex"]) == ("up3", "+7.0%p") and b[1]["lvl"] == "dn2"
    assert rows[2]["cells"][2]["lvl"] == "up3" and rows[2]["cells"][3]["lvl"] == "flat"
    assert rows[0]["cells"][0]["lvl"] == "bench" and rows[0]["cells"][0]["ex"] is None
    # 기간 수익률 보기: 코스피 행도 자기 수익률로 색을 갖는다
    assert rows[0]["cells"][0]["rlvl"] == "up1" and b[0]["rlvl"] == "up3" and b[2]["rlvl"] == "flat"
    assert heat_level(0.5, (3, 6)) == "up1" and heat_level(-0.04, (3, 6)) == "flat"
    assert heat_level(-0.1, (3, 6)) == "dn1" and heat_level(-3.0, (3, 6)) == "dn2"


def test_chart_tooltips_carry_formatted_values():
    import json, re
    from kraw import charts
    s1 = charts.ser("반도체 PBR", "PBR", "배", 1, ["2026Q2", "2026Q3"], [1.5, 2.2])
    base = charts.flat("중앙값", "중앙", "배", 1, ["2026Q2", "2026Q3"], 1.3)
    h = charts.line_chart("c1", "t", "s", "src", [{"series": [s1], "baseline": base, "band": (1.1, 1.6)}])
    tips = json.loads(__import__("html").unescape(re.search(r'data-tips="([^"]+)"', h).group(1)))
    assert [t["t"] for t in tips] == ["2026년 2분기", "2026년 3분기"]
    assert tips[1]["r"] == [["반도체 PBR", "2.2배"], ["중앙값", "1.3배"], ["밴드(25~75%)", "1.1배 ~ 1.6배"]]
    assert 'class="tip-line"' in h and 'tabindex="0"' in h
    b = charts.bar_chart("c2", "t", "s", "src", "외국인 순매수", "조원", 1, [("2026-09", -21.5), ("2026-10", -18.7)])
    bt = json.loads(__import__("html").unescape(re.search(r'data-tips="([^"]+)"', b).group(1)))
    assert bt[-1] == {"x": bt[-1]["x"], "t": "2026년 10월", "r": [["외국인 순매수", "−18.7조원"]]}
