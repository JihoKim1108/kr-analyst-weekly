"""Phase 3: verify · writer(모의 LLM) · thesis 추출 · 전체 dry-run."""
import json
import re

import pytest
import yaml

from kraw import verify, writer
from kraw.factsheet import Fact, FactSheet
from kraw.main import ROOT

CFG = yaml.safe_load((ROOT / "config/report.yaml").read_text(encoding="utf-8"))


def fs():
    return FactSheet("2026-W49", "2026-12-04", [
        Fact("M02", "국고채 3년", 2.71, "%", "2026-12-04", "ECOS", "macro", digits=2, context={"prev_week": 2.65, "chg_bp": 6}),
        Fact("M04", "장단기 스프레드(10Y−3Y)", 31, "bp", "2026-12-04", "ECOS", "macro", context={"prev_week": 34}),
        Fact("M05", "원/달러", 1392.5, "원", "2026-12-04", "ECOS", "macro", context={"chg_pct": -0.8}),
        Fact("S02", "코스피 상회 업종 수(주간)", 4, "개", "2026-12-04", "KRX 가공", "sector", context={"total": 17}),
    ])


def check(text, name="macro"):
    return verify.check_section(name, text, fs(), CFG)


def test_numbers_match_with_ids():
    c = check("[관찰] 국고채 3년물은 2.71%로 6bp 올랐다[M02]. 스프레드는 31bp로 좁혀졌다[M04].")
    assert c.ok and c.numbers_checked == 3


def test_number_mismatch_and_unsupported():
    c = check("국고채 3년물은 2.75%다[M02]. 원/달러는 1,400.0원이다.")
    types = [i["type"] for i in c.issues]
    assert types == ["number_mismatch", "unsupported_number"]


def test_rounding_tolerance_and_sign():
    assert check("원/달러는 1,392.5원으로 0.8% 내렸다[M05].").ok
    assert check("원/달러는 1,393원이다[M05].").ok  # 정수로 반올림해도 허용
    assert not check("원/달러는 1,394원이다[M05].").ok


def test_whitelist_dates_years_hs_periods():
    assert check("2026년 11월 기준, 12월 4일 발표, HS 8542, 3개월, 52주, W48, 10Y−3Y 모두 숫자 대조 제외다.").ok
    assert check("17개 업종 중 4개만 지수를 웃돌았다[S02].").ok
    assert check("국고채 3년이 3.00%를 넘어서면 부담이 커진다[M02].").ok  # 임계값
    assert not check("국고채 3년이 3.00%를 넘어서면 부담이 커진다.").ok  # 근거 ID 없는 임계값


def test_trailing_id_after_period_attaches():
    assert check("국고채 3년물은 2.71%다. [M02] 다음 문장.").ok


def test_unknown_id_forbidden_length_sentences():
    c = check("목표주가는 없다. 금리가 올랐다[M99].")
    assert {i["type"] for i in c.issues} == {"unknown_id", "forbidden_word"}
    c = verify.check_section("sector", "가. 나. 다. 라. 마. 바.", fs(), CFG)
    assert any(i["type"] == "too_many_sentences" for i in c.issues)
    c = verify.check_section("risk", "가" * 2000, fs(), CFG)
    assert any(i["type"] == "too_long" for i in c.issues)


def test_extract_thesis():
    g = ('{"sector":"semis","stance":"중립","claim":"c","upgrade":{"logic":"any","conditions":[{"fact_label":"x","op":">","threshold":0}]},'
         '"downgrade":{"logic":"all","conditions":[]}}')
    text, th = writer.extract_thesis(f"body\n\n```json\n{g}\n```")
    assert text == "body" and len(th) == 1 and th[0]["upgrade"]["conditions"][0]["op"] == ">"
    for bad in ('{"bad":1}', g.replace('"any"', '"or"'), g.replace('">"', '"~"'), "{oops}"):
        assert writer.extract_thesis(f"body\n\n```json\n{bad}\n```") == ("body", []), bad


def test_parse_issues():
    assert writer.parse_issues('설명 {"issues": [{"type": "vague", "quote": "q", "fix": "f"}]}')[0]["type"] == "vague"
    assert writer.parse_issues("not json") == []


class Scripted:
    """정해진 순서로 응답하는 LLM. 검증 실패 → 1회 재작성 흐름 확인용."""

    def __init__(self, answers):
        self.answers, self.prompts = list(answers), []

    def complete(self, system, user):
        self.prompts.append(user)
        return self.answers.pop(0)


def test_rewrite_once_on_verify_failure():
    w = Scripted(["## 매크로\n\n국고채는 9.99%다[M02].", "## 매크로\n\n국고채는 2.71%다[M02]."])
    c = Scripted(['{"issues": []}'])
    res = writer.WriteResult()
    sys_w = ["s"]
    text = writer._write_one("macro", "instr", fs(), CFG, w, c, sys_w, sys_w, res)
    assert "2.71" in text and res.checks[-1].ok and "코드 검증 오류" in w.prompts[1]


def test_critic_issues_trigger_revision():
    w = Scripted(["## 매크로\n\n금리가 올라 주가가 내렸다[M02].", "## 매크로\n\n금리와 주가가 함께 움직였다[M02]."])
    c = Scripted(['{"issues": [{"type": "causal_overreach", "quote": "금리가 올라", "fix": "상관으로"}]}'])
    res = writer.WriteResult()
    text = writer._write_one("macro", "instr", fs(), CFG, w, c, ["s"], ["s"], res)
    assert "함께" in text and res.critic_applied == 1


def test_dry_run_end_to_end(tmp_path, monkeypatch):
    """픽스처(합성 API)만으로 fetch→compute→write(모의 LLM)→verify→render 전체가 돈다."""
    from kraw import main

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    for k in main.KEYS[:4]:
        monkeypatch.delenv(k, raising=False)
    rc = main.main(["dry-run", "--out", str(tmp_path / "reports"), "--site", str(tmp_path / "site")])
    assert rc == 0
    wk = tmp_path / "reports" / "2026-W49"
    vr = json.loads((wk / "verify.json").read_text())
    assert vr["ok"] and vr["numbers_checked"] > 20
    f = json.loads((wk / "factsheet.json").read_text())
    assert {x["id"][0] for x in f["facts"]} >= {"M", "S", "D"}
    from kraw import thesis
    assert thesis.flat(thesis.load(wk / "thesis.json")) == []       # 의견을 쓰지 않는 회차
    html = (tmp_path / "site" / "index.html").read_text()
    for must in ("KRX OPEN API", "투자 권유가 아니다", 'class="ru-fn-btn"', "경제지표", "모의 데이터", "숫자 대조",
                 'id="sec-flows"', 'id="sec-calendar"', 'id="chart-pbr-band"', 'id="chart-opm"'):
        assert must in html, must
    from kraw.render import check_page
    assert check_page(html) == [] and 'id="sec-review"' not in html and "비우호" not in html
    assert json.loads((tmp_path / "site" / "latest.json").read_text())["date"] == "2026-12-04"
    ex = json.loads(re.search(r'id="xp-data" type="application/json">(.*?)</script>', (tmp_path / "site" / "explore.html").read_text(), re.S).group(1))
    assert len(ex["series"]) >= 34 and not any("KRX" in s["src"] for s in ex["series"])


def test_claude_cli_backend(monkeypatch):
    """구독 플랜 백엔드: claude -p 호출 형태, API 키 제거, 오류 처리."""
    import subprocess
    import types

    from kraw import writer

    seen = {}

    def fake_run(cmd, input, capture_output, text, cwd, env, timeout):
        seen.update(cmd=cmd, input=input, env=env, sys=open(cmd[cmd.index("--system-prompt-file") + 1]).read())
        return types.SimpleNamespace(returncode=0, stdout='{"is_error": false, "result": " 본문 "}', stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "should-not-leak")
    monkeypatch.setenv("LLM_BACKEND", "cli")
    llm = writer.make_llm("claude-opus-5-5")
    assert isinstance(llm, writer.ClaudeCLI)
    assert llm.complete(["A", "B"], "질문") == "본문"
    assert seen["cmd"][:4] == ["claude", "-p", "--model", "claude-opus-5-5"] and "--tools" in seen["cmd"]
    assert seen["input"] == "질문" and seen["sys"] == "A\n\nB" and "ANTHROPIC_API_KEY" not in seen["env"]

    monkeypatch.setattr(subprocess, "run", lambda *a, **k: types.SimpleNamespace(
        returncode=1, stdout='{"is_error": true, "result": "Failed to authenticate"}', stderr=""))
    with pytest.raises(RuntimeError, match="authenticate"):
        llm.complete(["A"], "q")
