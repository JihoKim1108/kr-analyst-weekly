"""3단계 화면: 첫 화면 순서, 근거 묶기, 조건 한 표, 접기, 탐색기 분리."""
import html
import json
import re

import pytest

from kraw import brief, indicators, render

W51 = render.ROOT / "reports" / "2026-W51"
CFG = {"disclaimer": "투자 권유가 아니다."}
EXP = {"start": "2016-01", "n": 3, "cats": ["무역"], "series": [
    {"id": "semi", "c": 0, "n": "반도체 수출 증가율", "u": "%", "d": 1, "s": "관세청", "note": "", "v": [1.0, -2.7, 3.0]}]}


@pytest.fixture(scope="module")
def page():
    return render.build_page(W51, EXP, CFG, [], latest=True)


def test_first_screen_order(page):
    ids = ['class="ru-title"', 'class="ru-answer"', 'id="head-facts"', 'id="changes"', "시각이 바뀌는 조건", 'id="kp-title"', 'id="sec-review"']
    pos = [page.index(x) for x in ids]
    assert pos == sorted(pos)
    head = page[page.index('id="report-head"'):page.index("</header>", page.index('id="report-head"'))]
    assert "반도체 시각은 중립이다." in head and "코스피 1주" in head and "코스피 3개월" in head
    assert "결론 원문" in head and "우호를 검토하고" in head       # 이미 발행한 문장은 지우지 않고 접어 둔다


def test_correction_is_one_line_and_expandable(page):
    m = re.search(r'<details class="kr-more kr-corr" id="correction"><summary>(.*?)</summary>(.*?)</details>', page, re.S)
    assert m and len(m.group(1)) < 60 and "세 문장을 고쳤습니다" in m.group(2)


def test_one_marker_per_paragraph_keeps_every_reference(page):
    md = render.md_to_sections((W51 / "report.md").read_text(encoding="utf-8"))
    ids = set(render.ID_RE.findall(" ".join(md.values())))
    shown = set(re.findall(r'<span class="ru-fn-id">([A-Z]\d{2})</span>', page))
    assert ids <= shown
    for p in re.findall(r"<p>(.*?)</p>", page, re.S):
        assert p.count("ru-fn-btn") <= 1


def test_every_paragraph_survives_folding(page):
    md = render.md_to_sections((W51 / "report.md").read_text(encoding="utf-8"))
    vis = re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", re.sub(r'<span class="ru-gloss">.*?</span>', "", page))))
    for k in ("macro", "sector", "deep:semis", "review", "risk"):
        for para in re.split(r"\n\s*\n", md[k]):
            if para.startswith(("#", "시각:", "1.")):
                continue
            text = re.sub(r"\s+", "", render.tidy_plain(render.plain(para)))
            assert text[:40] in vis, para[:60]


def test_conditions_live_in_one_table(page):
    assert page.count("<th>조건</th>") == 1
    rows = page[page.index('id="sec-review"'):page.index('id="sec-macro"')]
    assert rows.count('data-label="조건까지"') == 3 and "0% 미만" in rows


def test_dropped_condition_is_still_reported():
    fs = render.FactSheet.load(W51 / "factsheet.json")
    rows = brief.check_rows(fs, [], render.fmt, render.num, render.reach_text)
    assert len(rows) == 3 and all("지난주 조건" in r["keep"] for r in rows)


def test_stance_change_is_named(tmp_path):
    fs = render.FactSheet.load(W51 / "factsheet.json")
    ch = brief.changes(fs, W51, "우호", "반도체", render.num)
    assert ch[0]["text"] == "중립 → 우호"


def test_heatmap_phone_view_shows_ends(page):
    body = page[page.index('class="ru-table kr-heat"'):]
    body = body[body.index("<tbody>"):body.index("</tbody>")]
    rows = re.findall(r"<tr.*?</tr>", body, re.S)
    assert sum('class="ru-mid"' not in r for r in rows) == 11       # 코스피 + 위 5 + 아래 5
    assert 'ru-opt' in rows[0]


def test_bar_links_point_at_sections_on_the_page(page):
    nav = page.split('class="ru-bar"')[1].split("</nav>")[0]
    ids = re.findall(r'href="#([^"]+)"', nav)
    assert nav.count('aria-current="page"') == 1 and len(ids) >= 5 and all(f'id="{i}"' in page for i in ids)


def test_explorer_moved_to_its_own_page():
    p = indicators.payload(indicators.saved(), "2026-11")
    ids = {x["id"] for x in p["series"]}
    assert all(set(q["ids"]) <= ids for x in p["sets"] for q in x["panels"])          # 묶음이 없는 지표를 가리키지 않는다
    assert p["sets"][0]["id"] == "main" and [q["ids"] for q in p["sets"][0]["panels"]] == [["kospi"], ["ex", "semi"]]
    k = next(x for x in p["series"] if x["id"] == "kospi")
    assert k["u"] == "%" and k["v"][-1] is None and k["v"][-2] is not None            # 지수는 싣지 않고, 덜 끝난 달은 뺀다
    assert render.check_explorer(render.explorer_page(indicators.dump(p), CFG)) == []


def test_terms_are_explained_once():
    h = brief.gloss("<body><h2>PBR</h2><p>PBR은 낮다. PBR이다.</p><p>PBR</p></body>")
    assert h.count("ru-gloss") == 1 and "<h2>PBR</h2>" in h


def test_latest_json_has_card_facts():
    d = render.latest_json(W51)
    assert [f["label"] for f in d["facts"]] == ["코스피 1주", "코스피 3개월"] and d["facts"][1]["value"] == "▼ −25.3%"
    assert d["change"] == "반도체 시각 중립 그대로" and json.dumps(d, ensure_ascii=False)
