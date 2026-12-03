"""검증: 숫자 대조 · Fact ID 존재 · 금지어 · 길이. LLM 없이 코드로만 판정한다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .factsheet import FactSheet

ID_RE = re.compile(r"\[([MSDT]\d{2})\]")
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
            lead = re.match(r"^((?:\[[MSDT]\d{2}\])+)\s*(.*)$", p)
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


def check_section(name: str, text: str, fs: FactSheet, cfg: dict) -> SectionCheck:
    res = SectionCheck(name)
    ids = {f.id: f for f in fs.facts}
    for sent in sentences(text):
        cited = ID_RE.findall(sent)
        for fid in cited:
            if fid not in ids:
                res.issues.append({"type": "unknown_id", "sentence": sent, "detail": f"Fact Sheet에 없는 ID {fid}"})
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
        "sections": {c.section: {"ok": c.ok, "issues": c.issues, "numbers": f"{c.numbers_ok}/{c.numbers_checked}"} for c in checks},
    }
