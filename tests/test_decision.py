"""이번 달 비중: 규칙, 시점, AI 반대 의견 검사, 첫 화면."""
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest
import yaml

from kraw import decide, decision_page, longrun, main, render
from kraw import decide_backtest as bt
from kraw.factsheet import FactSheet

CFG = yaml.safe_load((main.ROOT / "config/report.yaml").read_text(encoding="utf-8"))
KR, US = longrun.load(), decide.load_us()
W52 = main.REPORTS / "2026-W52"


def test_weights_add_up_and_halve_below_average():
    d = decide.build(KR, US, date(2026, 12, 24))
    assert sum(d["target"].values()) == pytest.approx(100, abs=0.11) and sum(d["base"].values()) == pytest.approx(100, abs=0.11)
    for a in ("kr", "us", "bond", "gold"):
        assert d["target"][a] == pytest.approx(d["base"][a] / (2 if d["gap"][a] < 0 else 1), abs=0.06)


def test_decision_ignores_the_unfinished_month():
    assert decide.last_complete(date(2026, 12, 24)) == "2026-11" and decide.last_complete(date(2026, 12, 31)) == "2026-12"
    assert decide.last_complete(date(2026, 1, 30)) == "2026-01"          # 31일이 토요일: 30일 금요일로 그 달이 끝난다
    x = KR.copy()
    x.loc["2026-12", ["kospi_r", "kospi_avg_r"]] = 80.0
    assert decide.build(x, US, date(2026, 12, 24))["target"] == decide.build(KR, US, date(2026, 12, 24))["target"]


def test_flip_distance_really_flips():
    k = bt.month_end(KR)["kr"]
    f = decide.flip(k)
    last = (1 + k.iloc[-1]) * (1 + f["move"] / 100) - 1
    y = k.copy()
    y.iloc[-1] = last + (0.002 if f["below"] else -0.002)
    assert decide.flip(y)["below"] != f["below"]


def test_simulation_has_no_look_ahead():
    d = bt.monthly_avg(KR, US)
    full = bt.simulate(d, bt.mix_rule(tilt=True), 1, 0.002)
    cut = bt.simulate(d.iloc[:-24], bt.mix_rule(tilt=True), 1, 0.002)
    assert np.allclose(full.loc[cut.index], cut)


def test_published_backtest_matches_the_code():
    saved = json.loads(decide.TEST_PATH.read_text(encoding="utf-8"))
    assert saved["r1"]["passed"] and saved["mix"]["passed"] and saved["mix"]["tilt"]["passed"] and not saved["chip"]["passed"]
    a, b = saved["span"]
    d = bt.monthly_avg(KR, US)
    r = bt.simulate(d[d.index <= b], bt.mix_rule(tilt=True), 1, 0.002)
    assert bt.stats(r, d["cash"])["cagr"] == pytest.approx(saved["mix"]["table"]["tilt"]["전체"]["cagr"], abs=0.002)


def test_contra_drops_unknown_numbers_and_trading_words():
    raw = json.dumps({"objections": [{"title": "가", "detail": "비중 12%는 낮습니다."}, {"title": "나", "detail": "99.9%입니다."},
                                     {"title": "다", "detail": "지금 매수할 때입니다."}]}, ensure_ascii=False)
    got = decide.parse_contra("앞말 " + raw, "한국 주식 비중 12%")
    assert [x["title"] for x in got["objections"]] == ["가"] and got["dropped"] == 2


def test_chip_share_counts_preferred_shares():
    t = pd.Timestamp("2026-12-24")
    s = pd.DataFrame({"code": ["005930", "005935", "000660", "105560"], "mktcap": [40.0, 5, 15, 40], "date": [t] * 4})
    assert decide.chip_share(s) == 60.0


def test_report_is_the_first_screen_and_decision_goes_to_portfolio(tmp_path):
    render.build_site(main.REPORTS, tmp_path, None, CFG)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert render.check_page(page) == [] and 'data-xp="main"' in page
    assert 'url=index.html' in (tmp_path / "report.html").read_text(encoding="utf-8")          # 옛 주소
    pub = json.loads((tmp_path / "decision.json").read_text(encoding="utf-8"))
    assert sum(pub["target"].values()) == pytest.approx(100, abs=0.11) and len(pub["episodes"]) == 4
    assert pub["title"] and len(pub["steps"]) == 3 and len(pub["flips"]) == 3 and "손실 중" in pub["loss"] and pub["facts"][0]["label"] == "한국 주식"
    assert json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))["facts"][0]["label"] == "코스피 1주"


def test_decision_text_handles_the_opposite_case():
    d = decide.read(main.REPORTS)
    d = {**d, "gap": {k: 3.0 for k in d["gap"]}, "target": d["base"], "flip": {"gap": 3.0, "move": -3.2, "below": False},
         "r12": {"kr": 1.0, "us": 9.0}, "kr_share": 20, "contra": None}
    pub = decision_page.public(d, W52)
    assert "원래 몫대로" in pub["title"] and "내리면" in pub["flips"][0]["title"] and pub["objections"] == []
    assert FactSheet.load(W52 / "factsheet.json").week == "2026-W52"


def test_pages_link_to_each_other_and_anchors_exist(tmp_path):
    render.build_site(main.REPORTS, tmp_path, None, CFG)
    import re
    pages = {p.name: p.read_text(encoding="utf-8") for p in tmp_path.glob("*.html")}
    assert set(pages) == {"index.html", "report.html", "explore.html", "performance.html", "history.html", "decisions.html"}
    assert decision_page.check(pages["performance.html"], "performance") == [] and "계산한 값" in pages["decisions.html"]
    for name, page in pages.items():
        if name == "report.html":
            continue
        nav = page.split('class="ru-bar"')[1].split("</nav>")[0]
        assert nav.count('aria-current="page"') == 1, name
        assert ('class="ru-market"' in nav) == (name not in ("performance.html", "decisions.html")), name
        for href in re.findall(r'href="((?:[a-z]+\.html)?(?:\?[^"#]*)?#?[a-z-]*)"', page.split("<main")[1]) + re.findall(r'href="([^"]+)"', nav):
            f, _, i = href.partition("#")
            f = f.partition("?")[0] or name
            assert f.startswith("https://jihokim1108.github.io/") or f in pages and (not i or f'id="{i}"' in pages[f]), (name, href)


def test_facts_only_report_shows_no_leftover_stance():
    from kraw import brief
    ch = brief.changes(FactSheet.load(W52 / "factsheet.json"), W52, "", "반도체", render.num)
    assert ch and not any("시각" in c["label"] for c in ch)


def test_facts_only_report_rejects_opinions():
    from kraw.verify import opinion_issues
    assert opinion_issues("반도체 시각은 중립이다.") and opinion_issues("이 판단을 거둔다.") and not opinion_issues("코스피는 1.9% 올랐다.")


def test_explorer_keeps_the_last_value(tmp_path):
    from kraw.compute import keep_last
    p = tmp_path / "e.json"
    keep_last({"start": "2016-01", "n": 2, "series": [{"id": "a", "v": [1, 2], "note": "", "err": None}]}, p)
    e = keep_last({"start": "2016-01", "n": 3, "series": [{"id": "a", "v": None, "note": "월평균", "err": "빈 응답"}]}, p)
    assert e["series"][0]["v"] == [1, 2, None] and "지난 값" in e["series"][0]["note"]
