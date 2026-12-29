"""LLM 작성(섹션별 호출) + 비평 패스. 숫자는 코드가, 해석은 LLM이."""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import reach, thesis
from .factsheet import FactSheet
from .verify import NEC_RE, SectionCheck, apply_fallbacks, basis_paragraph, check_section, insert_required, strip_internal

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


class LLM:
    """Anthropic Messages API. 거부(refusal) 시 서버 측 fallback, 시스템 프롬프트(+Fact Sheet)는 캐시."""

    def __init__(self, model: str, max_tokens: int = 16000):
        import anthropic

        self.model, self.max_tokens = model, max_tokens
        self.client = anthropic.Anthropic()
        self.calls = 0

    def complete(self, system: list[str], user: str) -> str:
        import anthropic

        blocks = [{"type": "text", "text": t} for t in system]
        blocks[-1]["cache_control"] = {"type": "ephemeral"}
        kw = dict(model=self.model, max_tokens=self.max_tokens, system=blocks,
                  messages=[{"role": "user", "content": user}], output_config={"effort": "high"})
        self.calls += 1
        try:
            with self.client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw) as s:
                msg = s.get_final_message()
        except anthropic.BadRequestError as e:  # 모델이 fallback을 지원하지 않으면 그대로 재시도
            if "fallback" not in str(e).lower():
                raise
            with self.client.messages.stream(**kw) as s:
                msg = s.get_final_message()
        if msg.stop_reason == "refusal":
            raise RuntimeError(f"LLM 거부: {getattr(msg, 'stop_details', None)}")
        return "".join(b.text for b in msg.content if b.type == "text").strip()


class ClaudeCLI:
    """Claude 구독 플랜(Pro/Max)으로 호출: Claude Code CLI 헤드리스 모드(`claude -p`).
    CI에서는 `claude setup-token`으로 만든 CLAUDE_CODE_OAUTH_TOKEN으로 인증한다. 도구·MCP·세션 저장은 끈다."""

    def __init__(self, model: str, max_tokens: int = 16000):
        self.model, self.max_tokens, self.calls = model, max_tokens, 0

    def complete(self, system: list[str], user: str) -> str:
        import json as _json
        import subprocess
        import tempfile

        self.calls += 1
        env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}  # API 키가 있으면 CLI가 그쪽으로 과금한다
        with tempfile.TemporaryDirectory() as d:
            sp = Path(d) / "system.md"
            sp.write_text("\n\n".join(system), encoding="utf-8")
            cmd = ["claude", "-p", "--model", self.model, "--system-prompt-file", str(sp), "--tools", "",
                   "--output-format", "json", "--no-session-persistence", "--strict-mcp-config", "--effort", "high"]
            r = subprocess.run(cmd, input=user, capture_output=True, text=True, cwd=d, env=env, timeout=1800)
        try:
            out = _json.loads(r.stdout)
        except ValueError:
            raise RuntimeError(f"claude CLI 실패(exit {r.returncode}): {(r.stderr or r.stdout)[-500:]}") from None
        if out.get("is_error") or r.returncode != 0:
            raise RuntimeError(f"claude CLI 오류: {str(out.get('result'))[:500]}")
        return str(out.get("result", "")).strip()


def make_llm(model: str, max_tokens: int = 16000):
    """LLM_BACKEND=api|cli. 기본(auto): ANTHROPIC_API_KEY가 있으면 API, 없으면 구독 플랜(claude CLI)."""
    backend = os.environ.get("LLM_BACKEND", "auto")
    if backend == "api" or (backend == "auto" and os.environ.get("ANTHROPIC_API_KEY")):
        return LLM(model, max_tokens)
    return ClaudeCLI(model, max_tokens)


def llm_available() -> str | None:
    """사용 가능한 백엔드 이름, 없으면 None."""
    import shutil

    backend = os.environ.get("LLM_BACKEND", "auto")
    if backend != "cli" and os.environ.get("ANTHROPIC_API_KEY"):
        return "api"
    if backend != "api" and shutil.which("claude"):
        return "cli"
    return None


@dataclass
class WriteResult:
    sections: dict[str, str] = field(default_factory=dict)  # key → markdown
    thesis: list[dict] = field(default_factory=list)  # thesis.parse_group 꼴
    checks: list[SectionCheck] = field(default_factory=list)
    critic_applied: int = 0
    log: list[str] = field(default_factory=list)
    replaced: list[dict] = field(default_factory=list)  # 결정적 대체 문장 내역(verify.json에만 기록)


def _prompt(name: str, **kw) -> str:
    text = (PROMPTS / f"{name}.md").read_text(encoding="utf-8")
    for k, v in kw.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def extract_thesis(md: str) -> tuple[str, list[dict]]:
    """심층 본문 뒤의 JSON 블록 → (본문, 판단 목록). 형식이 틀리면 빈 목록."""
    m = re.search(r"```json\s*([\[{].*?[\]}])\s*```", md, re.S)
    if not m:
        return md.strip(), []
    try:
        raw = json.loads(m.group(1))
    except json.JSONDecodeError:
        raw = {}
    raw = raw if isinstance(raw, list) else [raw]
    return (md[: m.start()] + md[m.end():]).strip(), [g for g in map(thesis.parse_group, raw) if g]


def parse_issues(text: str) -> list[dict]:
    m = re.search(r"\{.*\}", text, re.S)
    try:
        return json.loads(m.group(0)).get("issues", []) if m else []
    except json.JSONDecodeError:
        return []


def write_report(fs: FactSheet, cfg: dict, sectors_cfg: dict, writer, critic) -> WriteResult:
    res = WriteResult()
    facts = "# Fact Sheet (이번 주, {} 기준)\n{}".format(fs.data_date, fs.for_prompt())
    if not cfg.get("opinion", True):
        return _write_facts(res, fs, cfg, sectors_cfg, writer, critic, facts)
    sys_w = [_prompt("analyst_system"), facts]
    sys_c = [_prompt("critic"), facts]
    plan = [("review", _prompt("section_review")), ("macro", _prompt("section_macro")), ("sector", _prompt("section_sector"))]
    for d in sectors_cfg["deep"]:
        plan.append((f"deep:{d['key']}", _prompt("section_deep", sector_name=d["name"], sector_key=d["key"],
                                                 falsify_defaults=_defaults_note(d.get("falsify_defaults", []), fs),
                                                 condition_menu=reach.menu(fs) or "(변동폭 자료 없음)")))
    fs.extras["falsify_defaults"] = {f"deep:{d['key']}": d.get("falsify_defaults", []) for d in sectors_cfg["deep"]}
    plan.append(("risk", _prompt("section_risk")))
    for key, instr in plan:
        if key == "risk":
            instr += _rules_note(res.thesis, fs)
        res.sections[key] = _write_one(key, instr, fs, cfg, writer, critic, sys_w, sys_c, res)
        if key.startswith("deep"):
            fs.extras["thesis"] = res.thesis   # 이후 섹션의 결합어 검사와 렌더가 쓴다
    body = "\n\n".join(res.sections.values())
    instr = _prompt("section_summary") + _rules_note(res.thesis, fs) + "\n\n# 다른 섹션 본문\n" + body
    res.sections = {"summary": _write_one("summary", instr, fs, cfg, writer, critic, sys_w, sys_c, res), **res.sections}
    insert_rules(res, fs)
    return res


def _write_facts(res: WriteResult, fs: FactSheet, cfg: dict, sectors_cfg: dict, writer, critic, facts: str) -> WriteResult:
    """사실만 전하는 보고서: 섹터 의견, 반증 조건, 지난주 판단 점검이 없다."""
    extra = _prompt("facts_only")
    sys_w = [_prompt("analyst_system") + "\n\n" + extra, facts]
    sys_c = [_prompt("critic") + "\n\nmissing_falsifier는 찾지 않는다. 이 보고서는 의견을 내지 않는다. 우호·중립·비우호 같은 의견이나 비중 제안이 있으면 unsupported_claim으로 적는다.", facts]
    plan = [("macro", _prompt("section_macro")), ("sector", _prompt("section_sector"))]
    plan += [(f"deep:{d['key']}", _prompt("section_deep_facts", sector_name=d["name"])) for d in sectors_cfg["deep"]]
    plan.append(("risk", _prompt("section_risk")))
    for key, instr in plan:
        res.sections[key] = _write_one(key, instr, fs, cfg, writer, critic, sys_w, sys_c, res)
    instr = _prompt("section_summary_facts") + "\n\n# 다른 섹션 본문\n" + "\n\n".join(res.sections.values())
    res.sections = {"summary": _write_one("summary", instr, fs, cfg, writer, critic, sys_w, sys_c, res), **res.sections}
    return res


def _defaults_note(defaults: list[dict], fs: FactSheet) -> str:
    """지금 신호로 쓸 수 있는 기본 후보만 방향별로 적는다."""
    ok, out = reach.usable(defaults, fs), []
    for d, ko in (("downgrade", "하향"), ("upgrade", "상향")):
        xs = [f"{x['fact_label']} {x['op']} {x['threshold']}" for x in ok if x.get("direction") == d]
        out.append(f"기본 반증 조건 후보({ko}): " + ("; ".join(xs) or "없음"))
    return "\n".join(out)


def _rules_note(groups: list[dict], fs: FactSheet) -> str:
    lines = thesis.rule_lines(groups, fs)
    return "\n\n# 시각이 바뀌는 조건(코드가 구조에서 만든 문장. 코드가 본문에 붙이므로 다시 풀어 쓰지 않는다)\n" + "\n".join(f"- {x}" for x in lines) if lines else ""


def insert_rules(res: WriteResult, fs: FactSheet) -> None:
    """조건 문장은 LLM이 아니라 구조(thesis)에서 만들어 결론·점검·심층·체크리스트에 같은 문장으로 넣는다."""
    now = thesis.rule_lines(res.thesis, fs)
    prev = thesis.rule_lines(fs.extras.get("prev_thesis") or [], fs, prev=True)
    block = lambda head, xs: "\n\n" + f"[전망] {head} " + " ".join(f"{x}." for x in xs) if xs else ""  # noqa: E731
    if prev and "review" in res.sections:
        res.sections["review"] = res.sections["review"].rstrip() + block("직전 회차가 정한 조건은 다음과 같다.", prev)
    for k in res.sections:
        if k.startswith("deep") or k == "risk":
            res.sections[k] = res.sections[k].rstrip() + block("시각이 바뀌는 조건은 다음과 같다.", now)
    if now:
        res.sections["summary"] = res.sections["summary"].rstrip() + "\n" + "\n".join(f"조건: {x}" for x in now)


def _write_one(key, instr, fs, cfg, writer, critic, sys_w, sys_c, res: WriteResult) -> str:
    draft = writer.complete(sys_w, instr)
    issues = parse_issues(critic.complete(sys_c, f"# 검토할 섹션: {key}\n\n{draft}"))
    if issues:
        res.critic_applied += len(issues)
        res.log.append(f"{key}: 비평 {len(issues)}건 반영")
        draft = writer.complete(sys_w, f"{instr}\n\n# 초안\n{draft}\n\n# 검토 의견(JSON)\n{json.dumps(issues, ensure_ascii=False)}\n\n"
                                       "검토 의견을 반영해 섹션 전체를 다시 써라. 형식 규칙은 그대로 지킨다.")
    deep = key.startswith("deep")
    text, th = extract_thesis(draft) if deep else (draft, [])

    def check() -> SectionCheck:
        if deep:
            fs.extras["thesis"] = th
        used = sum(len(NEC_RE.findall(x)) for x in res.sections.values())
        c = check_section(key, text, fs, cfg, nec_used=used)
        if deep and not th and cfg.get("opinion", True):
            c.issues.append({"type": "missing_thesis", "sentence": "", "detail": "조건 JSON 블록이 없거나 형식이 틀림"})
        return c

    chk = check()
    if not chk.ok:
        res.log.append(f"{key}: 검증 실패 {len(chk.issues)}건 → 1회 재작성")
        errs = "\n".join(f"- {i['detail']} :: {i['sentence'][:120]}" for i in chk.issues)
        draft = writer.complete(sys_w, f"{instr}\n\n# 초안\n{draft}\n\n# 코드 검증 오류\n{errs}\n\n"
                                       "오류를 모두 고쳐 섹션 전체를 다시 써라. 맞는 Fact ID를 달거나, 근거 없는 숫자는 지운다.")
        text, th2 = extract_thesis(draft) if deep else (draft, [])
        th = th2 or th
        chk = check()
        if not chk.ok:
            text, repl = apply_fallbacks(text, chk.issues, fs)
            if repl:
                res.replaced += [{"section": key, **r} for r in repl]
                res.log.append(f"{key}: 재작성 후에도 남은 문장 {len(repl)}건 → Fact 기반 대체 문장")
                chk = check()
            for i in [i for i in chk.issues if i.get("insert")]:
                text = insert_required(text, i["insert"])
                res.replaced.append({"section": key, "type": i["type"], "detail": i["detail"], "replacement": i["insert"]})
                res.log.append(f"{key}: {i['detail']} → 코드 문장 추가")
                chk = check()
            if any(i["type"] == "weak_condition" for i in chk.issues):
                fixed = [reach.repair(g, (fs.extras.get("falsify_defaults") or {}).get(key, []), fs) for g in th]
                if any(lg for _, lg in fixed):
                    th = [g for g, _ in fixed]
                    res.replaced.append({"section": key, "type": "weak_condition", "detail": "신호가 되지 못하는 조건 교체",
                                         "replacement": "; ".join(x for _, lg in fixed for x in lg)})
                    res.log.append(f"{key}: 신호가 되지 못하는 조건 교체 — " + "; ".join(x for _, lg in fixed for x in lg))
                    chk = check()
            if any(i["type"] == "missing_basis" for i in chk.issues) and (para := basis_paragraph(fs)):
                text = insert_before(text, "### 매크로 연결" if cfg.get("opinion", True) else "### 다른 지표와의 관계", para)
                res.replaced.append({"section": key, "type": "missing_basis", "detail": "밸류에이션 근거 문단 추가",
                                     "replacement": para})
                res.log.append(f"{key}: 밸류에이션 근거(D03·D07) 누락 → 코드 문단 추가")
                chk = check()
            if not chk.ok:
                res.log.append(f"{key}: 재작성 후에도 검증 경고 {len(chk.issues)}건")
    if chk.issues and any(i["type"] == "internal_text" for i in chk.issues):
        text = strip_internal(text)
        chk = check()
    res.checks.append(chk)
    res.thesis += th
    return text


def insert_before(text: str, heading: str, para: str) -> str:
    i = text.find(heading)
    return (text[:i] + para + "\n\n" + text[i:]) if i >= 0 else (text.rstrip() + "\n\n" + para)


def models() -> tuple[str, str]:
    import yaml

    cfg = yaml.safe_load((PROMPTS.parent / "config/report.yaml").read_text(encoding="utf-8"))
    return os.environ.get("WRITER_MODEL") or cfg["models"]["writer"], os.environ.get("CRITIC_MODEL") or cfg["models"]["critic"]
