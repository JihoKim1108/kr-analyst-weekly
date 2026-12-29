"""검증: 숫자 대조 · Fact ID 존재 · 금지어 · 길이. LLM 없이 코드로만 판정한다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from datetime import date

from . import reach, thesis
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


def _dates_in(text: str, data_date: str) -> list[str]:
    year = int(data_date[:4])
    found = [m.group(0) for m in ISO_RE.finditer(text)]
    for rx in (MD_RE, SLASH_RE):
        for m in rx.finditer(text):
            mo, da = int(m.group(1)), int(m.group(2))
            if 1 <= mo <= 12 and 1 <= da <= 31:
                y = year - 1 if mo == 12 and data_date[5:7] == "01" else year
                y = y + 1 if mo == 1 and data_date[5:7] == "12" else y
                found.append(f"{y}-{mo:02d}-{da:02d}")
    return found


def timing_issues(sentence: str, fs: FactSheet) -> list[str]:
    """서술 속 날짜와 '이번 주/지난주/같은 주' 표현이 인용한 Fact의 발표·결정일과 모순되는지 검사한다."""
    ids = {f.id: f for f in fs.facts}
    cited = [ids[x] for x in ID_RE.findall(sentence) if x in ids]
    dated = [f for f in cited if f.released_at]
    if not cited:
        return []
    out: list[str] = []
    allowed: set[str] = {fs.data_date}
    for f in cited:
        for d in (f.released_at, f.obs_date, f.as_of):
            if d and len(d) >= 10:
                allowed.add(d[:10])
        if f.context.get("decided_on"):
            allowed.add(str(f.context["decided_on"]))
    for f in cited:  # 일정 Fact: 라벨·값에 적힌 날짜(회의 기간 등)도 그 일정의 날짜다
        if f.kind == "calendar":
            allowed |= set(_dates_in(f"{f.label} {f.value}", fs.data_date))
    body = ID_RE.sub(" ", sentence)
    found = _dates_in(body, fs.data_date)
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


# ───────────── 문체(RV-14)와 밸류에이션 근거 구조(RV-11) ─────────────
HYPO_RE = re.compile(r"가설")
HEDGE_RE = re.compile(r"가설|불확실|단정(?:하기|할 수)\s*(?:어렵|없)|확인(?:되지 않|할 수 없|하지 못)|알 수 없|단언(?:하기|할 수)")
PER_JUDGE_RE = re.compile(r"저평가|고평가|싸다|싸게|비싸|부담|매력|할인|할증|낮은 편|높은 편")
PER_CAVEAT_RE = re.compile(r"보조|정점|사이클|이익 고점|고점")


def style_issues(text: str) -> list[dict]:
    """'가설'은 섹션당 1회, 불확실성 고지 문장은 섹션당 1개까지. 초과분 문장을 돌려준다."""
    out, hypo, hedge = [], 0, 0
    for sent in sentences(text):
        if sent.startswith("#"):
            continue
        h = len(HYPO_RE.findall(sent))
        g = bool(HEDGE_RE.search(sent))
        over_h = h > 0 and hypo + h > 1
        over_g = g and hedge >= 1
        hypo += h
        hedge += g
        if over_h or over_g:
            out.append({"type": "style", "sentence": sent,
                        "detail": "'가설'은 섹션당 1회" if over_h else "불확실성 고지는 섹션당 1회"})
    return out


def deep_basis_ids(fs: FactSheet) -> tuple[list[str], str | None]:
    """심층 판단의 필수 근거(PBR 밴드 D03, 영업이익률 사이클 D07)와 보조 지표(PER D04) ID."""
    need = [fid for fid in ("D03", "D07") if (f := fs.get(fid)) is not None and f.kind != "missing"]
    return need, ("D04" if fs.get("D04") is not None else None)


def deep_issues(text: str, fs: FactSheet) -> list[dict]:
    out = []
    cited = set(ID_RE.findall(text))
    need, per = deep_basis_ids(fs)
    for fid in need:
        if fid not in cited:
            out.append({"type": "missing_basis", "sentence": "",
                        "detail": f"밸류에이션 판단 근거 {fid}({fs.get(fid).label})를 인용하지 않음"})
    if per:
        for sent in sentences(text):
            if per in ID_RE.findall(sent) and PER_JUDGE_RE.search(sent) and not PER_CAVEAT_RE.search(sent):
                out.append({"type": "per_primary", "sentence": sent,
                            "detail": "PER을 주 판단 근거로 씀(보조 지표이며 이익 정점에서 낮아지는 경향을 함께 밝혀야 함)"})
    return out


# 내부 표현: 독자에게 보이면 안 되는 미완성 표시·파이프라인 용어. 재작성 후에도 남으면 그 문장을 지운다.
INTERNAL_RE = re.compile(r"계산\s*필요|TODO|TBD|FIXME|\{\{|\}\}|(?<![A-Za-z])[MSDTFE] Fact|Fact Sheet|Fact ID", re.I)


def internal_issues(text: str) -> list[dict]:
    return [{"type": "internal_text", "sentence": s, "detail": f"내부 표현 '{m.group(0)}'", "replacement": ""}
            for s in sentences(text) if (m := INTERNAL_RE.search(s))]


def strip_internal(text: str) -> str:
    """마지막 안전장치: 내부 표현이 남은 문장을 지운다."""
    for i in internal_issues(text):
        text = text.replace(i["sentence"], "", 1) if i["sentence"] in text else text
    return "\n".join("" if INTERNAL_RE.search(ln) else ln for ln in text.splitlines())


# ───────────── 큰 그림 검사(K-020) ─────────────
NEC_RE = re.compile(r"충분\s*조건")


def _num_text(v: float, d: int, unit: str) -> str:
    return ("−" if v < 0 else "") + f"{abs(v):,.{d}f}{unit}"


def kospi_line(fs: FactSheet) -> str:
    """요약에 반드시 들어갈 코스피 1주·3개월·연초 이후 수익률 문장."""
    f = fs.get("S01")
    if f is None or f.kind == "missing":
        return ""
    parts = [f"{lab} {_num_text(v, f.digits, '%')}" for lab, v in (("1주", f.value), ("3개월", f.context.get("3m")), ("연초 이후", f.context.get("ytd"))) if v is not None]
    return f"코스피 수익률은 {', '.join(parts)}다[S01]."


def leaders_line(fs: FactSheet) -> str:
    """섹터 문단에 반드시 들어갈 주간 수익률 1위·최하위 업종 문장."""
    a, b = fs.get("S05"), fs.get("S06")
    if a is None or b is None or "missing" in (a.kind, b.kind):
        return ""
    return (f"주간 수익률 1위 업종은 {a.context['name']}({_num_text(a.value, 1, '%')}), "
            f"최하위 업종은 {b.context['name']}({_num_text(b.value, 1, '%')})다[S05][S06].")


def big_picture_issues(name: str, text: str, fs: FactSheet) -> list[dict]:
    if name == "summary" and (line := kospi_line(fs)):
        f, toks = fs.get("S01"), []
        for s in sentences(text):
            if "S01" in ID_RE.findall(s):
                toks += [t for t, _ in _numbers(s)]
        want = [v for v in (f.value, f.context.get("3m"), f.context.get("ytd")) if v is not None]
        if not all(round(v, f.digits) == 0 or any(_matches(t, [v]) for t in toks) for v in want):
            return [{"type": "missing_market", "sentence": "", "detail": "요약에 코스피 1주·3개월·연초 이후 수익률(S01)이 함께 없음", "insert": line}]
    if name == "sector" and (line := leaders_line(fs)):
        body = [s for s in sentences(text) if not s.startswith("#")]
        miss = [fid for fid in ("S05", "S06") if not any(fs.get(fid).context["name"] in s and fid in ID_RE.findall(s) for s in body)]
        if miss:
            return [{"type": "missing_leaders", "sentence": "", "detail": f"주간 수익률 1위·최하위 업종({', '.join(miss)})이 본문에 없음", "insert": line}]
    return []


def nec_suff_issues(text: str, used: int) -> list[dict]:
    """'필요조건 … 충분조건' 문형은 보고서 전체에서 1회까지(used = 앞 섹션에서 쓴 횟수)."""
    hits = [s for s in sentences(text) if NEC_RE.search(s)]
    return [{"type": "nec_suff", "sentence": s, "detail": "'필요조건·충분조건' 문형은 보고서 전체에서 1회까지"} for s in hits[max(0, 1 - used):]]


def insert_required(text: str, line: str) -> str:
    """빠진 필수 문장을 첫 본문 문단(목록이면 첫 항목)의 맨 앞에 넣는다."""
    out, done = [], False
    for ln in text.splitlines():
        if not done and ln.strip() and not ln.startswith("#"):
            m = re.match(r"^((?:[-*]\s+)?(?:\[(?:관찰|해석|전망|주식 함의)\]\s*)?)(.*)$", ln)
            ln, done = m.group(1) + line + " " + m.group(2), True
        out.append(ln)
    return "\n".join(out) if done else text.rstrip() + "\n\n[관찰] " + line


OPINION_RE = re.compile(r"비우호|우호|중립|비중\s*(?:확대|축소|유지)|반증\s*조건|(?:판단|시각)을\s*(?:바꾼|거둔|거두|유지한|유지하)")


def opinion_issues(text: str) -> list[dict]:
    """사실만 전하는 보고서에 의견이 섞이면 다시 쓰게 한다."""
    return [{"type": "opinion", "sentence": s, "detail": "의견·비중·판단 조건은 쓰지 않는다(사실만)"} for s in sentences(text) if OPINION_RE.search(s)]


def check_section(name: str, text: str, fs: FactSheet, cfg: dict, nec_used: int = 0) -> SectionCheck:
    res = SectionCheck(name)
    res.issues += big_picture_issues(name, text, fs)
    res.issues += nec_suff_issues(text, nec_used)
    if name.startswith("deep") and cfg.get("opinion", True):
        res.issues += reach.group_issues(fs.extras.get("thesis") or [], fs)
    if not cfg.get("opinion", True):
        res.issues += opinion_issues(text)
    res.issues += internal_issues(text)
    prev = name == "review"
    res.issues += thesis.logic_issues(text, fs.extras.get("prev_thesis" if prev else "thesis") or [], fs, sentences, prev=prev)
    ids = {f.id: f for f in fs.facts}
    res.issues += style_issues(text)
    if name.startswith("deep"):
        res.issues += deep_issues(text, fs)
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
        # '순매수·순매도'(수급 용어)는 매매 의견이 아니다
        if re.search(("(?<!순)" if w in ("매수", "매도") else "") + re.escape(w), text):
            res.issues.append({"type": "forbidden_word", "sentence": w, "detail": f"금지어 '{w}'"})
    limit = cfg.get("length_limits", {}).get(name.split(":")[0])
    body = ID_RE.sub("", text)
    if limit and len(body) > limit:
        res.issues.append({"type": "too_long", "sentence": "", "detail": f"{len(body)}자 > 상한 {limit}자"})
    if name == "sector":
        own = leaders_line(fs)    # 코드가 넣은 필수 문장은 세지 않는다
        n = len([s for s in sentences(text) if not s.startswith("#") and (not own or own not in s)])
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
        "internal": sum(1 for c in checks for i in c.issues if i["type"] == "internal_text"),
        "logic": sum(1 for c in checks for i in c.issues if i["type"] == "logic_mismatch"),
        "style": sum(1 for c in checks for i in c.issues if i["type"] == "style"),
        "sections": {c.section: {"ok": c.ok, "issues": c.issues, "numbers": f"{c.numbers_ok}/{c.numbers_checked}"} for c in checks},
    }


# ───────────── 결정적 대체 문장: 재작성 후에도 남은 문장 단위 문제 ─────────────
SENTENCE_ISSUES = {"unknown_id", "number_mismatch", "unsupported_number", "threshold_without_id", "timing",
                   "style", "per_primary", "internal_text", "logic_mismatch", "nec_suff"}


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
        rep = i["replacement"] if "replacement" in i else fallback_sentence(sent, fs)
        if target != sent and rep:
            rep = re.sub(r"(?:\[[MSDTFE]\d{2}\])+\.$", ".", rep)  # 원문 뒤에 남은 각주를 재사용
        text = text.replace(target, rep, 1)
        replaced.append({"type": i["type"], "detail": i["detail"], "replacement": rep or "(삭제)"})
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text, replaced


def basis_paragraph(fs: FactSheet) -> str:
    """재작성 후에도 밸류에이션 근거(D03·D07)를 인용하지 않았을 때 코드가 덧붙이는 문단(RV-11)."""
    parts = []
    pb, op = fs.get("D03"), fs.get("D07")
    if pb is not None and pb.kind != "missing":
        pos = pb.context.get("band_pos")
        parts.append(f"{pb.label}는 {_fmt_fact(pb)}로 분기말 PBR 분포에서 {pos or '위치 산출 불가'}다[{pb.id}].")
    if op is not None and op.kind != "missing":
        parts.append(f"{op.label}은 {op.as_of} {_fmt_fact(op)}로 최근 2개 분기 흐름은 {op.context.get('trend_2q', '산출 불가')}이다[{op.id}].")
    return ("[관찰] " + " ".join(parts)) if parts else ""
