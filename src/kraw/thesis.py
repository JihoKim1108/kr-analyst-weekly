"""판단의 조건 구조(thesis.json). 결론·점검·심층·체크리스트의 조건 문장은 모두 여기서 만든다.

v2: {"version": 2, "theses": [{"sector", "stance", "claim",
      "upgrade":   {"logic": "any"|"all", "conditions": [{"claim", "fact_label", "op", "threshold"}]},
      "downgrade": {...}}]}
v1(2026-W51 1·2판까지): [{"sector", "stance", "claim", "falsify": {...}}] — 결합 방식과 방향이 없어 조건을 따로따로만 읽는다.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

OPS = ("<", "<=", ">", ">=")
DIRECTIONS = ("upgrade", "downgrade")
STEPS = ["비우호", "중립", "우호"]
ID_RE = re.compile(r"\[([MSDTFE]\d{2})\]")


def _cond(c) -> dict | None:
    if not isinstance(c, dict) or not c.get("fact_label") or c.get("op") not in OPS:
        return None
    try:
        thr = float(c["threshold"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"claim": str(c.get("claim") or ""), "fact_label": str(c["fact_label"]), "op": c["op"], "threshold": thr,
            **({"keep_reason": str(c["keep_reason"])} if c.get("keep_reason") else {})}


def parse_group(t) -> dict | None:
    """v2 판단 하나. 조건이 하나도 없거나 형식이 틀리면 None."""
    if not isinstance(t, dict) or t.get("stance") not in STEPS:
        return None
    out = {"sector": t.get("sector", ""), "stance": t["stance"], "claim": str(t.get("claim") or "")}
    n = 0
    for d in DIRECTIONS:
        g = t.get(d) or {}
        conds = [_cond(c) for c in (g.get("conditions") or [])] if isinstance(g, dict) else [None]
        logic = g.get("logic", "any") if isinstance(g, dict) else None
        if None in conds or logic not in ("any", "all"):
            return None
        out[d] = {"logic": logic, "conditions": conds}
        n += len(conds)
    return out if n else None


def parse(raw) -> list[dict]:
    """파일 내용 → 판단 목록. v1은 {"legacy": True, "conditions": [...]} 꼴로 읽는다."""
    if isinstance(raw, dict):
        return [g for g in (parse_group(t) for t in raw.get("theses", [])) if g]
    out: list[dict] = []
    for t in raw or []:
        c = _cond({**(t.get("falsify") or {}), "claim": t.get("claim", "")}) if isinstance(t, dict) else None
        if c is None:
            continue
        g = next((x for x in out if x["sector"] == t.get("sector") and x["stance"] == t.get("stance")), None)
        if g is None:
            g = {"sector": t.get("sector", ""), "stance": t.get("stance", ""), "claim": "", "legacy": True, "conditions": []}
            out.append(g)
        g["conditions"].append(c)
    return out


def load(path: Path) -> list[dict]:
    return parse(json.loads(path.read_text(encoding="utf-8"))) if path.exists() else []


def dump(groups: list[dict]) -> str:
    return json.dumps({"version": 2, "theses": groups}, ensure_ascii=False, indent=1)


def flat(groups: list[dict]) -> list[dict]:
    """점검용: 조건마다 한 줄. 순서가 T Fact 번호가 된다."""
    out = []
    for g in groups:
        rows = [(None, None, c) for c in g["conditions"]] if g.get("legacy") else \
               [(d, g[d]["logic"], c) for d in DIRECTIONS for c in g[d]["conditions"]]
        for d, logic, c in rows:
            out.append({"sector": g["sector"], "stance": g["stance"], "claim": c["claim"] or g["claim"], "direction": d,
                        "logic": logic, "falsify": {k: c[k] for k in ("fact_label", "op", "threshold")},
                        **({"keep_reason": c["keep_reason"]} if c.get("keep_reason") else {})})
    return out


def target(stance: str, direction: str) -> str | None:
    """조건이 충족되면 검토할 시각."""
    i = STEPS.index(stance) + (1 if direction == "upgrade" else -1)
    return STEPS[i] if 0 <= i < len(STEPS) else None


def _final(word: str) -> bool:
    ch = word.rstrip(")").rstrip()[-1:]
    if "가" <= ch <= "힣":
        return bool((ord(ch) - 0xAC00) % 28)
    return ch.lower() in "lmnr" or ch in "013678"


def _num(v: float, digits: int, unit: str) -> str:
    s = f"{abs(v):,.{digits}f}" if v != int(v) else f"{abs(v):,.0f}"
    return ("−" if v < 0 else "") + s + unit


_VERB = {">": ("넘으면", "넘거나", "넘고"), "<": ("밑돌면", "밑돌거나", "밑돌고"),
         ">=": ("이상이면", "이상이거나", "이상이고"), "<=": ("이하면", "이하거나", "이하고")}


def _phrase(c: dict, fs, form: int) -> str:
    f = fs.by_label(c["fact_label"]) if fs is not None else None
    v = _num(c["threshold"], f.digits if f is not None else 1, f.unit if f is not None else "")
    subj = c["fact_label"] + ("이" if _final(c["fact_label"]) else "가")
    if c["op"] in (">", "<"):
        v += "을" if _final(v.replace("%p", "프로").replace("%", "로")) else "를"
        return f"{subj} {v} {_VERB[c['op']][form]}"
    return f"{subj} {v} {_VERB[c['op']][form]}"


def rule_sentence(g: dict, direction: str, fs=None) -> str:
    """구조에서 나온 조건 문장. 예: '우호 검토: A가 0%p를 넘거나 B가 1.6배를 밑돌면'."""
    to = target(g["stance"], direction) if not g.get("legacy") else None
    conds = [] if g.get("legacy") else g[direction]["conditions"]
    if not conds or to is None:
        return ""
    link = 1 if g[direction]["logic"] == "any" else 2
    parts = [_phrase(c, fs, link) for c in conds[:-1]] + [_phrase(conds[-1], fs, 0)]
    return f"{to} 검토: " + " ".join(parts)


def rule_lines(groups: list[dict], fs, prev: bool = False) -> list[str]:
    """근거 ID가 붙은 조건 문장. prev=True면 지난 회차 판단이라 T Fact를, 아니면 해당 지표 Fact를 단다."""
    return [s for _, _, s in _rules_with_ids(groups, fs, prev)]


# 조건을 묶는 말. '모두 미충족'처럼 결과를 세는 말은 빼고, 조건을 요구하는 말만 본다.
ALL_RE = re.compile(r"(?:함께|모두|동시에|둘 다|셋 다)[^.]{0,20}?(?:요구|필요|충족(?:되면|돼야|되어야|해야|될 때)|만족|넘어야|회복돼야|확인돼야)")
ANY_RE = re.compile(r"하나라도|중 하나|가운데 하나|또는|(?:넘|밑돌|내려가|오르|이상이|이하)거나")


def logic_issues(text: str, groups: list[dict], fs, sentences, prev: bool = False) -> list[dict]:
    """본문이 구조와 다른 결합어를 쓰는지 본다. 같은 방향의 조건을 둘 이상 말하는 문장만 대상이다."""
    out, k, rules = [], 0, []
    for g in groups:
        if g.get("legacy"):
            k += len(g["conditions"])
            continue
        for d in DIRECTIONS:
            keys = []
            for c in g[d]["conditions"]:
                k += 1
                f = fs.by_label(c["fact_label"])
                ids = {f"T{k:02d}"} if prev else ({f.id} if f is not None else set())
                keys.append((c["fact_label"], ids))
            if len(keys) >= 2:
                rules.append((g, d, keys))
    lines = {}
    for sent in sentences(text):
        cited = set(ID_RE.findall(sent))
        for g, d, keys in rules:
            if sum(1 for lab, ids in keys if lab in sent or ids & cited) < 2:
                continue
            logic = g[d]["logic"]
            bad = ALL_RE.search(sent) if logic == "any" else ANY_RE.search(sent)
            if not bad:
                continue
            if not lines:
                lines = {(id(g2), d2): s for g2, d2, s in _rules_with_ids(groups, fs, prev)}
            tag = re.match(r"^\[(관찰|해석|전망|주식 함의)\]\s*", sent)
            rep = lines.get((id(g), d), "")
            out.append({"type": "logic_mismatch", "sentence": sent,
                        "detail": f"조건 결합이 구조(logic={logic})와 다름: '{bad.group(0)}'",
                        "replacement": (tag.group(0) if tag else "") + rep + "." if rep else ""})
            break
    return out


def _rules_with_ids(groups, fs, prev):
    k = 0
    for g in groups:
        if g.get("legacy"):
            k += len(g["conditions"])
            continue
        for d in DIRECTIONS:
            ids = []
            for c in g[d]["conditions"]:
                k += 1
                f = fs.get(f"T{k:02d}") if prev else fs.by_label(c["fact_label"])
                if f is not None:
                    ids.append(f.id)
            s = rule_sentence(g, d, fs)
            if s:
                yield g, d, s + "".join(f"[{i}]" for i in dict.fromkeys(ids))
