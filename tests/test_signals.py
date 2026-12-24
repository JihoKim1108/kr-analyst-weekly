"""2단계: 반증 조건의 거리·반복 검사, 큰 그림 검사, PBR 분해, 일정 창."""
import json
from datetime import date

import pandas as pd
import pytest
import yaml

from kraw import compute, main, reach, render, thesis, verify, writer
from kraw.factsheet import Fact, FactSheet

CFG = yaml.safe_load((main.ROOT / "config/report.yaml").read_text(encoding="utf-8"))
SECT = yaml.safe_load((main.ROOT / "config/sectors.yaml").read_text(encoding="utf-8"))
# 2026-11까지 공개된 메모리(HS 854232) 수출 증가율·단가 대용치 증가율(사이트 탐색기 값)
MEM = [65.9, 51.2, 40.1, 5.0, -8.7, 16.1, 17.7, 28.4, 16.7, 30.3, 40.9, 34.9, 42.9, 57.7, 69.8, 154.1, 234.6, 210.1, 261.6, 240.1, 252.8, 270.4, 289.3, 302.2, 286.3, 296.6]
UNIT = [116.5, 78.0, 81.8, 26.7, -2.7, -5.1, 5.5, -2.8, 0.1, -0.6, 8.7, 6.2, -2.2, 32.8, 35.0, 92.5, 194.8, 175.6, 220.2, 255.1, 266.8, 277.4, 252.4, 225.5, 194.5, 192.3]
GAP, RUN = "메모리 수출 증가율의 직전 3개월 평균 대비 차이", "메모리 단가 대용치 증가율 연속 하락 기간"


def ser(v):
    return pd.Series(v, index=pd.date_range(end="2026-11-01", periods=len(v), freq="MS"), dtype=float)


def fs():
    f = FactSheet("2026-W52", "2026-12-25")
    f.extras["reach"] = {}
    f.add(Fact("M14", "메모리(HS 854232) 수출 증가율", MEM[-1], "%", "2026-11", "관세청", "macro"))
    reach.add(f, "메모리(HS 854232) 수출 증가율", ser(MEM), "M")
    compute._export_turn(f, "D08", "D09", "메모리", ser(MEM), ser(UNIT), False)
    f.add(Fact("D02", "반도체 바스켓 3개월 상대수익률", -8.5, "%p", "2026-12-25", "KRX", "deep"))
    reach.add(f, "반도체 바스켓 3개월 상대수익률", pd.Series([10.0, 4, -2, -8, -3, 3, 9, 5, -1, -6, -12, -10, -5, 0, 4, -3, -9, -8.5]), "W")
    f.add(Fact("S01", "코스피 주간 수익률", 1.7, "%", "2026-12-25", "KRX", "sector", context={"1m": 5.8, "3m": -25.3, "ytd": 22.2}))
    f.add(Fact("S05", "주간 수익률 1위 업종: 의료·정밀기기", 11.6, "%", "2026-12-25", "KRX", "sector", context={"name": "의료·정밀기기", "rel_1w": 9.9}))
    f.add(Fact("S06", "주간 수익률 최하위 업종: 섬유·의류", -4.2, "%", "2026-12-25", "KRX", "sector", context={"name": "섬유·의류", "rel_1w": -5.9}))
    return f


def c(label, op, thr, **kw):
    return {"claim": "", "fact_label": label, "op": op, "threshold": float(thr), **kw}


# ── 거리와 도달 가능성 ──
def test_memory_export_below_zero_is_rejected_as_unreachable():
    j = reach.judge(c("메모리(HS 854232) 수출 증가율", "<", 0), fs())
    assert j["state"] == "far" and j["distance"] == 296.6 and j["max3m"] < 100 and not j["next"]


def test_direction_change_facts_and_judgement():
    f = fs()
    assert f.get("D08").value == pytest.approx(296.6 - (289.3 + 302.2 + 286.3) / 3, abs=0.05)
    assert f.get("D09").value == 4                                    # 277.4 → 252.4 → 225.5 → 194.5 → 192.3
    assert reach.judge(c(GAP, "<", -20), f)["state"] == "ok"
    assert reach.judge(c(RUN, ">=", 2), f)["state"] == "met"          # 이미 꺾인 상태라 새 신호가 아니다
    assert reach.judge(c("없는 지표", ">", 1), f)["state"] == "unknown"
    # 예시였던 −50%p는 24개월 동안 한 번도 없던 값이다
    gap = (ser(MEM) - ser(MEM).shift(1).rolling(3).mean()).dropna()
    assert gap.min() > -50 and (gap <= -20).any()


def test_same_condition_three_times_needs_reason():
    f = fs()
    k = list(reach.key(c("반도체 바스켓 3개월 상대수익률", ">", 0)))
    f.extras["thesis_history"] = [[k], [k]]
    assert any("3회 연속" in p for p in reach.problems(c("반도체 바스켓 3개월 상대수익률", ">", 0), f))
    assert not reach.problems(c("반도체 바스켓 3개월 상대수익률", ">", 0, keep_reason="상대 부진이 이어진다"), f)
    assert not reach.problems(c("반도체 바스켓 3개월 상대수익률", ">", 1), f)      # 임계값을 바꾸면 새 조건
    f.extras["thesis_history"] = [[k], [], [k]]
    assert not reach.problems(c("반도체 바스켓 3개월 상대수익률", ">", 0), f)      # 연속이 끊기면 다시 센다


def test_published_conditions_are_counted_across_old_and_new_formats():
    h = main.condition_history("2026-W52")
    assert ("메모리(HS 854232) 수출 증가율", "<", 0.0) in h[0]
    assert reach.streak(c("반도체 바스켓 3개월 상대수익률", ">", 0), h) >= 3


def test_repair_replaces_weak_conditions():
    f = fs()
    g = thesis.parse_group({"sector": "semis", "stance": "중립", "claim": "x",
                            "upgrade": {"logic": "any", "conditions": [c("반도체 바스켓 3개월 상대수익률", ">", 0)]},
                            "downgrade": {"logic": "any", "conditions": [c("메모리(HS 854232) 수출 증가율", "<", 0)]}})
    assert [i["type"] for i in reach.group_issues([g], f)] == ["weak_condition"]
    new, log = reach.repair(g, SECT["deep"][0]["falsify_defaults"], f)
    assert [x["fact_label"] for x in new["downgrade"]["conditions"]] == [GAP] and len(log) == 2
    assert new["upgrade"] == g["upgrade"] and not reach.group_issues([new], f)


def test_defaults_have_direction_and_published_labels_exist(tmp_path):
    rc = main.main(["dry-run", "--mock-llm", "--out", str(tmp_path / "r"), "--site", str(tmp_path / "s")])
    assert rc == 0
    f = FactSheet.load(tmp_path / "r/2026-W49/factsheet.json")
    for x in SECT["deep"][0]["falsify_defaults"]:
        assert x["direction"] in thesis.DIRECTIONS and f.by_label(x["fact_label"]) is not None, x
        assert x["fact_label"] in f.extras["reach"], x
    d16 = f.get("D16")
    assert d16.context["cap_part"] + d16.context["equity_part"] == pytest.approx(d16.value, abs=0.11)
    page = (tmp_path / "s/index.html").read_text(encoding="utf-8")
    assert 'id="chart-pbr-bridge"' in page and "다음 발표에 닿을 수 있나" in page
    assert render.check_page(page) == []


# ── 큰 그림 ──
def test_summary_must_carry_kospi_1w_3m_ytd():
    f = fs()
    bad = "# 제목\n\n- [관찰] 코스피는 주간 1.7% 올랐다[S01].\n- 둘.\n- 셋.\n\n결론: 중립이다."
    chk = verify.check_section("summary", bad, f, CFG)
    assert [i["type"] for i in chk.issues] == ["missing_market"]
    out = verify.insert_required(bad, chk.issues[0]["insert"])
    assert "- [관찰] 코스피 수익률은 1주 1.7%, 3개월 −25.3%, 연초 이후 22.2%다[S01]. 코스피는" in out
    assert verify.check_section("summary", out, f, CFG).ok


def test_sector_must_name_weekly_best_and_worst():
    f = fs()
    chk = verify.check_section("sector", "## 섹터\n\n[관찰] 기계·장비가 z-score 최고다.", f, CFG)
    assert [i["type"] for i in chk.issues] == ["missing_leaders"]
    ok = "## 섹터\n\n[관찰] 주간 1위는 의료·정밀기기로 11.6%, 최하위는 섬유·의류로 −4.2%다[S05][S06]."
    assert verify.check_section("sector", ok, f, CFG).ok
    five = "## 섹터\n\n[관찰] 하나다. 둘이다. 셋이다. 넷이다. 다섯이다."
    assert verify.check_section("sector", verify.insert_required(five, verify.leaders_line(f)), f, CFG).ok


def test_necessary_sufficient_pattern_once_per_report():
    s = "[해석] 수출은 필요조건이지만 충분조건은 아니다."
    assert verify.check_section("macro", s, fs(), CFG).ok
    assert [i["type"] for i in verify.check_section("deep:semis", s, FactSheet("w", "2026-12-25"), CFG, nec_used=1).issues] == ["nec_suff"]
    assert len(verify.nec_suff_issues(s + " 이익도 필요조건이지만 충분조건은 아니다.", 0)) == 1


def test_bridge_parts_sum_to_change():
    cap, eq = compute.bridge(6.0, 2.1, 0.55, 0.55 * 6.0 / 2.1)
    assert cap + eq == pytest.approx(-3.9) and cap < 0 and eq < 0


# ── 일정 창 ──
def test_calendar_window_starts_at_publish_date():
    sect = {"benchmark": {"krx_name": "코스피"}, "sectors": [], "deep": []}
    from kraw import calendar as kcal
    inp = compute.Inputs({"series": []}, sect, date(2026, 12, 18), "2026-W51", calendar=kcal.load()["events"], publish_date=date(2026, 12, 24))
    f = FactSheet("2026-W51", "2026-12-18")
    compute.calendar_facts(f, inp)
    assert [e["date_kst"] for e in f.extras["calendar"]["upcoming"]] == ["2026-12-30", "2026-12-31"]
    inp.publish_date = date(2027, 1, 16)
    f = FactSheet("2027-W02", "2027-01-15")
    compute.calendar_facts(f, inp)
    ev, is_next, _ = render.calendar_vm(f, {})
    assert is_next == (not f.extras["calendar"]["upcoming"]) and len(ev) >= 1


def test_published_week_shows_events_from_publish_date(tmp_path):
    render.build_site(main.REPORTS, tmp_path, None, CFG)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    sec = page[page.index('id="sec-calendar"'):page.index('id="sec-risk"')]
    assert "산업활동동향" in sec and "소비자물가동향" in sec and "일정 파일에 있는 공식 발표가 없습니다" not in sec
