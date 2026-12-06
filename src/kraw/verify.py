"""검증: 숫자 대조 · Fact ID 존재 · 금지어 · 길이. LLM 없이 코드로만 판정한다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from datetime import date

from .factsheet import FactSheet

ID_RE = re.compile(r"\[([MSDTFE]\d{2})\]")
TAG_RE = re.compile(r"\[(관찰|해석|전망|주식 함의)\]")
NUM_RE = re.compile(r"(?<![\w.])[-−+]?\d[\d,]*(?:\.\d+)?")
# 화이트리스트: 날짜·연도·분기·HS 코드·기간 표현
DATE_RE = re.compile(r"\d{4}\s*[-./년]\s*\d{1,2}\s*(?:[-./월]\s*\d{1,2}\s*일?)?월?|\d{4}\s*Q\d|\d{1,2}월\s*\d{1,2}일|W\d{2}|\d{4}년")
HS_RE = re.compile(r"HS\s*\d+")
TIME_UNITS = ("년", "월", "일", "주", "개월", "분기", "영업일", "거래일", "번째", "위", "차", "개 분기", "Y")
THRESH_WORDS = ("상회", "하회", "넘", "아래", "위로", "이상", "이하", "미만", "초과", "밑돌", "웃돌", "회복하", "돌파")


@dataclass
class SectionCheck:
    section: str
    numbers_checked: int = 0
    numbers_ok: int = 0
    issues: list[dict] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = re.sub(r"^(?:\d+\.|[-*])\s+", "", line.strip())  # 목록 기호 제거
        if not line:
            continue
        parts = re.split(r"(?<=[.!?])\s+", line)
        for p in parts:
            # "올랐다. [M02]"처럼 문장 뒤로 밀린 각주는 앞 문장에 붙인다
            lead = re.match(r"^((?:\[[MSDTFE]\d{2}\])+)\s*(.*)$", p)
            if lead and out:
                out[-1] += lead.group(1)
                p = lead.group(2)
            if p:
                out.append(p)
    return out


def _numbers(sentence: str) -> list[tuple[str, bool]]:
    """(숫자 문자열, 임계값 표현 여부). 화이트리스트는 제외."""
    s = ID_RE.sub(" ", TAG_RE.sub(" ", sentence)).replace("**", "")
    s = HS_RE.sub(" ", DATE_RE.sub(" ", s))
    out = []
    for m in NUM_RE.finditer(s):
        tok, after, before = m.group(), s[m.end(): m.end() + 14], s[max(0, m.start() - 1): m.start()]
        if (re.match(r"[A-Za-z]", after[:1]) and not after.startswith("bp")) or re.match(r"[A-Za-z]", before):
            continue
        rest = after.lstrip()
        if any(rest.startswith(u) for u in TIME_UNITS) and not rest.startswith("위로"):
            continue
        v = float(tok.replace(",", "").replace("−", "-"))
        if v == 0:
            continue
        out.append((tok, any(w in after for w in THRESH_WORDS)))
    return out


def _matches(tok: str, candidates: list[float]) -> bool:
    v = abs(float(tok.replace(",", "").replace("−", "-").lstrip("+")))
    d = len(tok.split(".")[1]) if "." in tok else 0
    tol = 0.5 * 10 ** (-d) + 1e-9
    return any(abs(v - abs(c)) <= tol for c in candidates)


# ───────────── 시점 검사 (RV-02): 숫자 대조와 별개로 날짜·상대 시점을 발표일과 대조 ─────────────
MD_RE = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")
ISO_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
SLASH_RE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])")
THIS_WEEK_RE = re.compile(r"이번\s*주|금주|(?:인상|인하|동결|결정)\s*주에|이번 주간")
LAST_WEEK_RE = re.compile(r"지난\s*주|전주")
SAME_WEEK_RE = re.compile(r"같은\s*주|동시에")
NEGATION_RE = re.compile(r"없다|없었다|없고|없으며|아니다|않았다|않는다|없음")
COMPARE_RE = re.compile(r"에서|대비|보다|비교")


def _week_of(d: str) -> tuple[int, int] | None:
    try:
        y, w, _ = date.fromisoformat(d[:10]).isocalendar()
        return y, w
    except ValueError:
        return None


def timing_issues(sentence: str, fs: FactSheet) -> list[str]:
    """서술 속 날짜와 '이번 주/지난주/같은 주' 표현이 인용한 Fact의 발표·결정일과 모순되는지 검사한다."""
    ids = {f.id: f for f in fs.facts}
    cited = [ids[x] for x in ID_RE.findall(sentence) if x in ids]
    dated = [f for f in cited if f.released_at]
    if not cited:
        return []
    out: list[str] = []
    year = int(fs.data_date[:4])
    allowed: set[str] = {fs.data_date}
    for f in cited:
        for d in (f.released_at, f.obs_date, f.as_of):
            if d and len(d) >= 10:
                allowed.add(d[:10])
        if f.context.get("decided_on"):
            allowed.add(str(f.context["decided_on"]))
    body = ID_RE.sub(" ", sentence)
    found: list[str] = []
    for m in ISO_RE.finditer(body):
        found.append(m.group(0))
    for rx in (MD_RE, SLASH_RE):
        for m in rx.finditer(body):
            mo, da = int(m.group(1)), int(m.group(2))
            if 1 <= mo <= 12 and 1 <= da <= 31:
                y = year - 1 if mo == 12 and fs.data_date[5:7] == "01" else year
                found.append(f"{y}-{mo:02d}-{da:02d}")
    for d in found:
        if d not in allowed:
            out.append(f"날짜 {d}가 인용한 Fact의 발표·결정일/관측일({', '.join(sorted(a for a in allowed if a != fs.data_date)) or '없음'})과 맞지 않음")
    if dated and THIS_WEEK_RE.search(body) and not NEGATION_RE.search(body):
        if not any(f.released_this_week for f in dated):
            out.append("'이번 주' 표현이지만 인용한 Fact는 모두 이번 주 이전에 발표·결정됨("
                       + ", ".join(f"{f.id} {f.released_at}" for f in dated) + ")")
    if dated and LAST_WEEK_RE.search(body) and not THIS_WEEK_RE.search(body) and not COMPARE_RE.search(body):
        if all(f.released_this_week for f in dated):
            out.append("'지난주' 표현이지만 인용한 Fact는 모두 이번 주에 발표됨")
    if SAME_WEEK_RE.search(body):
        weeks = {_week_of(f.released_at) for f in dated} - {None}
        if len(weeks) > 1:
            out.append("'같은 주' 표현이지만 인용한 Fact의 발표 주가 다름("
                       + ", ".join(f"{f.id} {f.released_at}" for f in dated) + ")")
    return out


def check_section(name: str, text: str, fs: FactSheet, cfg: dict) -> SectionCheck:
    res = SectionCheck(name)
    ids = {f.id: f for f in fs.facts}
    for sent in sentences(text):
        cited = ID_RE.findall(sent)
        for fid in cited:
            if fid not in ids:
                res.issues.append({"type": "unknown_id", "sentence": sent, "detail": f"Fact Sheet에 없는 ID {fid}"})
        for t in timing_issues(sent, fs):
            res.issues.append({"type": "timing", "sentence": sent, "detail": t})
        cands = [x for fid in cited if fid in ids for x in ids[fid].numbers()]
        for tok, is_thresh in _numbers(sent):
            res.numbers_checked += 1
            if _matches(tok, cands) or (is_thresh and cited):
                res.numbers_ok += 1
            elif is_thresh:
                res.issues.append({"type": "threshold_without_id", "sentence": sent, "detail": f"임계값 {tok}에 근거 Fact ID 없음"})
            elif not cited:
                res.issues.append({"type": "unsupported_number", "sentence": sent, "detail": f"숫자 {tok}에 Fact ID 없음"})
            else:
                res.issues.append({"type": "number_mismatch", "sentence": sent,
                                   "detail": f"숫자 {tok}가 {', '.join(cited)}의 값과 맞지 않음"})
    for w in cfg.get("forbidden_words", []):
        if w in text:
            res.issues.append({"type": "forbidden_word", "sentence": w, "detail": f"금지어 '{w}'"})
    limit = cfg.get("length_limits", {}).get(name.split(":")[0])
    body = ID_RE.sub("", text)
    if limit and len(body) > limit:
        res.issues.append({"type": "too_long", "sentence": "", "detail": f"{len(body)}자 > 상한 {limit}자"})
    if name == "sector":
        n = len([s for s in sentences(text) if not s.startswith("#")])
        if n > cfg.get("sector_max_sentences", 5):
            res.issues.append({"type": "too_many_sentences", "sentence": "", "detail": f"{n}문장 > 5문장"})
    return res


def summarize(checks: list[SectionCheck]) -> dict:
    return {
        "ok": all(c.ok for c in checks),
        "numbers_checked": sum(c.numbers_checked for c in checks),
        "numbers_ok": sum(c.numbers_ok for c in checks),
        "unknown_ids": sum(1 for c in checks for i in c.issues if i["type"] == "unknown_id"),
        "forbidden": sum(1 for c in checks for i in c.issues if i["type"] == "forbidden_word"),
        "timing": sum(1 for c in checks for i in c.issues if i["type"] == "timing"),
        "sections": {c.section: {"ok": c.ok, "issues": c.issues, "numbers": f"{c.numbers_ok}/{c.numbers_checked}"} for c in checks},
    }


# ───────────── 결정적 대체 문장: 재작성 후에도 남은 문장 단위 문제 ─────────────
SENTENCE_ISSUES = {"unknown_id", "number_mismatch", "unsupported_number", "threshold_without_id", "timing"}


def _fmt_fact(f) -> str:
    v = f.value
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        sign = "−" if v < 0 else ""
        return f"{sign}{abs(v):,.{f.digits}f}{f.unit if f.unit not in ('', '개') else ('개' if f.unit == '개' else '')}"
    return str(v)


def fallback_sentence(sentence: str, fs: FactSheet) -> str:
    """인용한 Fact만으로 코드가 만드는 문장. 인용이 없으면 빈 문자열(문장 삭제)."""
    ids = {f.id: f for f in fs.facts}
    cited = [ids[x] for x in dict.fromkeys(ID_RE.findall(sentence)) if x in ids and ids[x].kind != "missing"]
    if not cited:
        return ""
    parts = []
    for f in cited[:2]:
        when = f"기준 {f.as_of}" + (f", {'결정' if f.release_basis == '결정일' else '발표'} {f.released_at}" if f.released_at and f.kind == "macro" else "")
        parts.append(f"{f.label} {_fmt_fact(f)}({when})")
    tag = TAG_RE.match(sentence.strip())
    lead = f"[{tag.group(1)}] " if tag else ""
    return lead + ", ".join(parts) + "다" + "".join(f"[{f.id}]" for f in cited[:2]) + "."


def apply_fallbacks(text: str, issues: list[dict], fs: FactSheet) -> tuple[str, list[dict]]:
    replaced = []
    for i in issues:
        if i["type"] not in SENTENCE_ISSUES or not i.get("sentence"):
            continue
        sent = i["sentence"]
        target = sent if sent in text else re.sub(r"(?:\[[MSDTFE]\d{2}\])+$", "", sent).strip()
        if not target or target not in text:
            continue
        rep = fallback_sentence(sent, fs)
        if target != sent and rep:
            rep = re.sub(r"(?:\[[MSDTFE]\d{2}\])+\.$", ".", rep)  # 원문 뒤에 남은 각주를 재사용
        text = text.replace(target, rep, 1)
        replaced.append({"type": i["type"], "detail": i["detail"], "replacement": rep or "(삭제)"})
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text, replaced
