"""1단계 발행 검사: 내부 표현 차단, 조건 결합 구조, 핵심 지표 누락 시 발행 보류."""
import json
import shutil
from datetime import datetime

import pytest
import requests
import yaml
from fake_api import TODAY, FakeSession

from kraw import hold, main, render, thesis, verify, writer
from kraw.factsheet import Fact, FactSheet
from kraw.sources import Http

CFG = {**yaml.safe_load((main.ROOT / "config/report.yaml").read_text(encoding="utf-8")), "opinion": True}    # 의견을 쓰던 회차의 검사
RS = {"claim": "a", "fact_label": "바스켓 상대수익률", "op": ">", "threshold": 0}
PB = {"claim": "b", "fact_label": "섹터 PBR", "op": "<", "threshold": 1.6}
EX = {"claim": "c", "fact_label": "메모리 수출 증가율", "op": "<", "threshold": 0}


def group(logic="any"):
    return thesis.parse_group({"sector": "semis", "stance": "중립", "claim": "x", "upgrade": {"logic": logic, "conditions": [RS, PB]},
                               "downgrade": {"logic": "any", "conditions": [EX]}})


def fs(logic="any"):
    f = FactSheet("2026-W51", "2026-12-18", [
        Fact("D02", "바스켓 상대수익률", -8.5, "%p", "2026-12-18", "KRX", "deep"),
        Fact("D03", "섹터 PBR", 2.1, "배", "2026-12-18", "KRX", "deep"),
        Fact("M14", "메모리 수출 증가율", 296.6, "%", "2026-11", "관세청", "macro"),
        Fact("T01", "지난주 판단 점검 1: a", -8.5, "%p", "2026-12-18", "D02", "thesis"),
        Fact("T02", "지난주 판단 점검 2: b", 2.1, "배", "2026-12-18", "D03", "thesis"),
        Fact("T03", "지난주 판단 점검 3: c", 296.6, "%", "2026-11", "M14", "thesis")])
    f.extras["prev_thesis"] = f.extras["thesis"] = [group(logic)]
    return f


# ── 내부 표현 ──
@pytest.mark.parametrize("bad", ["기여도는 (계산 필요).", "TODO 채우기.", "값은 TBD다.", "제목은 {{title}}다.", "공식 일정(E Fact)은 결측이다."])
def test_internal_text_fails_and_sentence_is_deleted(bad):
    text = f"## 매크로\n\n[관찰] 앞 문장이다. {bad} 뒤 문장이다."
    chk = verify.check_section("macro", text, fs(), CFG)
    assert [i["type"] for i in chk.issues] == ["internal_text"]
    out, repl = verify.apply_fallbacks(text, chk.issues, fs())
    assert "앞 문장이다." in out and "뒤 문장이다." in out and not verify.INTERNAL_RE.search(out) and repl


def test_prompt_no_longer_asks_for_placeholder():
    p = (main.ROOT / "prompts/analyst_system.md").read_text(encoding="utf-8")
    assert "계산 필요" not in p and "그 주장을 쓰지 않는다" in p


def test_check_page_rejects_internal_text(tmp_path):
    render.build_site(main.REPORTS, tmp_path, None, CFG)
    page = (tmp_path / "report.html").read_text(encoding="utf-8")
    assert render.check_page(page) == []
    assert any("internal text" in x for x in render.check_page(page.replace("</h1>", " (계산 필요)</h1>", 1)))


# ── 조건 구조 ──
def test_rule_sentences_come_from_structure():
    assert thesis.rule_sentence(group("any"), "upgrade", fs()) == "우호 검토: 바스켓 상대수익률이 0%p를 넘거나 섹터 PBR이 1.6배를 밑돌면"
    assert thesis.rule_sentence(group("all"), "upgrade", fs()) == "우호 검토: 바스켓 상대수익률이 0%p를 넘고 섹터 PBR이 1.6배를 밑돌면"
    assert thesis.rule_lines([group()], fs(), prev=True)[0].endswith("[T01][T02]")


def test_wrong_connective_is_caught_and_replaced():
    f = fs("any")
    text = "[해석] 지난주 판단은 상대수익률 회복과 PBR 부담 완화를 함께 요구했다[T01][T02]."
    chk = verify.check_section("review", text, f, CFG)
    assert [i["type"] for i in chk.issues] == ["logic_mismatch"]
    out, _ = verify.apply_fallbacks(text, chk.issues, f)
    assert "넘거나" in out and "함께 요구" not in out
    assert verify.check_section("review", out, f, CFG).ok
    # 결과를 세는 문장은 결합 조건이 아니다
    assert verify.check_section("review", "[관찰] 두 조건은 모두 미충족이다[T01][T02].", f, CFG).ok
    # 모두(all) 구조인데 '하나라도'라고 쓰면 잡는다
    bad = verify.check_section("deep:semis", "바스켓 상대수익률과 섹터 PBR 가운데 하나라도 바뀌면 올린다.", fs("all"), CFG)
    assert any(i["type"] == "logic_mismatch" for i in bad.issues)


def test_old_thesis_files_are_still_readable():
    raw = json.loads((main.REPORTS / "2026-W50/thesis.json").read_text(encoding="utf-8"))
    assert isinstance(raw, list)
    g = thesis.parse(raw)
    assert len(thesis.flat(g)) == len(raw) and thesis.flat(g)[1]["falsify"]["op"] == ">"
    assert thesis.rule_lines(g, None) == []          # 결합 방식이 없으면 지어내지 않는다
    new = thesis.load(main.REPORTS / "2026-W51/thesis.json")
    assert new[0]["upgrade"]["logic"] == "any" and len(thesis.flat(new)) == 3


def test_same_rule_in_summary_review_deep_and_checklist():
    f = fs()
    res = writer.WriteResult(sections={k: f"## {k}" for k in ("summary", "review", "deep:semis", "risk")}, thesis=[group()])
    writer.insert_rules(res, f)
    for k in res.sections:
        assert "바스켓 상대수익률이 0%p를 넘거나 섹터 PBR이 1.6배를 밑돌면" in res.sections[k], k
    assert len(render.summary_parts(res.sections["summary"])["rules"]) == 2


# ── 발행 보류 ──
def test_missing_core_threshold():
    f = FactSheet("2026-W51", "2026-12-18", [Fact(c["fact"], c["name"], 1.0, "", "2026-12", "x", "macro") for c in CFG["publish_gate"]["core"]])
    assert hold.missing_core(f, CFG) == []
    f.facts = f.facts[1:]
    assert hold.missing_core(f, CFG) == ["기준금리"]
    names = {c["name"] for c in CFG["publish_gate"]["core"]}
    assert {"기준금리", "국고채 3년", "국고채 10년", "원/달러", "소비자물가", "반도체 수출", "외국인 수급", "코스피"} == names


class Down(FakeSession):
    def __init__(self, *hosts):
        super().__init__(TODAY)
        self.hosts = hosts

    def get(self, url, params=None, headers=None, timeout=None):
        if any(h in url for h in self.hosts):
            raise requests.ConnectTimeout("timed out")
        return super().get(url, params, headers, timeout)


def _run(monkeypatch, tmp_path, session, *extra):
    monkeypatch.setattr(Http, "session", session)
    monkeypatch.setattr(Http, "sleep", staticmethod(lambda s: None))
    for k in main.KEYS[:4]:
        monkeypatch.setenv(k, "KEY")
    monkeypatch.setattr(main, "REPORTS", tmp_path / "reports")
    return main.main(["run", "--mock-llm", "--date", TODAY.isoformat(), "--out", str(tmp_path / "reports"),
                      "--site", str(tmp_path / "site"), *extra])


def test_source_outage_holds_and_keeps_previous_issue(monkeypatch, tmp_path):
    """W51 1판 재현: ECOS·관세청만 실패해도(KRX 정상) 새 회차를 내지 않고 직전 회차를 유지한다."""
    reports = tmp_path / "reports"
    shutil.copytree(main.ROOT / "reports/2026-W50", reports / "2026-W48")
    assert _run(monkeypatch, tmp_path, Down("ecos", "data.go.kr")) == main.HELD
    assert not (reports / "2026-W49/report.md").exists()
    h = json.loads((reports / "_hold.json").read_text(encoding="utf-8"))
    assert h["sources"] == ["ecos", "customs"] and "기준금리" in h["missing"] and "KEY" not in h["reason"]
    page = (tmp_path / "site/index.html").read_text(encoding="utf-8")
    assert "이번 주 발행 지연 (2026-W49)" in page and "한국은행 ECOS" in page and render.check_page(page) == []
    latest = json.loads((tmp_path / "site/latest.json").read_text(encoding="utf-8"))
    assert latest["label"].endswith("2026-W48") and latest["hold"]["week"] == "2026-W49"
    # 재시도에서 데이터가 오면 발행하고 안내를 지운다
    Http.reset()
    assert _run(monkeypatch, tmp_path, FakeSession(TODAY), "--if-missing") == 0
    assert not (reports / "_hold.json").exists()
    assert "발행 지연" not in (tmp_path / "site/index.html").read_text(encoding="utf-8")
    # 이미 발행된 주는 다시 만들지 않는다
    assert _run(monkeypatch, tmp_path, Down("ecos", "krx", "dart", "data.go.kr"), "--if-missing") == main.SKIPPED


def test_one_dead_source_is_enough(monkeypatch, tmp_path):
    assert _run(monkeypatch, tmp_path, Down("opendart")) == main.HELD


def test_hold_is_hidden_once_a_newer_issue_exists(tmp_path):
    hold.write(tmp_path, "2026-W51", TODAY, datetime(2026, 12, 19, 9), {"sources": [], "missing": [], "reason": "x"})
    assert hold.active(tmp_path, "2026-W50") and hold.active(tmp_path, "2026-W51") is None
