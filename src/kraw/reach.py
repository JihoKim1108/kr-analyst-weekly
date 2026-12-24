"""반증 조건이 신호로 쓸 만한지 판정한다(K-019).

조건마다 현재 값과 임계값의 거리를 재고, 최근 24개월 동안 그 지표가 실제로 움직인 폭과 비교한다.
- 다음 발표(한 번)에 닿을 수 있는가: 한 번의 최대 변동 ≥ 거리
- 3개월 안에 닿을 수 있는가: 3개월 최대 변동 ≥ 거리. 24개월 동안 한 번도 없던 폭이면 거부한다.
- 이미 충족된 조건은 바뀔 것이 없어 신호가 아니다.
원시값은 저장하지 않고 변동폭만 fs.extras["reach"][라벨]에 둔다.
"""
from __future__ import annotations

import operator

import pandas as pd

OPS = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}
STEP = {"W": ("주", 105, 13), "M": ("월", 25, 3), "Q": ("분기", 9, 1)}   # 주기 → (이름, 24개월 관측 수, 3개월 관측 수)


def add(fs, label: str, s: pd.Series, cycle: str) -> None:
    """지표의 최근 24개월 시계열 → 한 번·3개월 최대 상승·하락폭."""
    name, n, h = STEP[cycle]
    v = s.dropna().astype(float).iloc[-n:]
    if len(v) < h + 4:
        return
    one, far = v.diff().dropna(), pd.concat([v.diff(k) for k in range(1, h + 1)]).dropna()
    fs.extras.setdefault("reach", {})[label] = {
        "step": name, "n": len(v), "up1": round(max(one.max(), 0), 2), "down1": round(max(-one.min(), 0), 2),
        "up3m": round(max(far.max(), 0), 2), "down3m": round(max(-far.min(), 0), 2)}


def judge(c: dict, fs) -> dict | None:
    """조건 하나의 판정. 변동폭 자료가 아예 없는 Fact Sheet(예전 회차)면 None.
    state: ok | met(이미 충족) | far(닿을 수 없음) | unknown(변동폭을 모름)"""
    table = fs.extras.get("reach")
    if table is None:
        return None
    f, r = fs.by_label(c["fact_label"]), table.get(c["fact_label"])
    if f is None or r is None or not isinstance(f.value, (int, float)):
        return {"state": "unknown", "why": "과거 변동폭을 계산할 수 없는 지표"}
    way = "down" if c["op"].startswith("<") else "up"
    dist = round(abs(f.value - c["threshold"]), 4)
    out = {"distance": dist, "max1": r[way + "1"], "max3m": r[way + "3m"], "step": r["step"], "next": r[way + "1"] >= dist}
    if OPS[c["op"]](f.value, c["threshold"]):
        return {**out, "state": "met", "why": "이미 충족돼 있어 바뀔 신호가 아님"}
    if r[way + "3m"] < dist:
        return {**out, "state": "far", "why": f"거리 {dist:g}{f.unit}가 최근 24개월의 3개월 최대 변동 {r[way + '3m']:g}{f.unit}보다 커서 닿을 수 없음"}
    return {**out, "state": "ok", "why": ""}


def key(c: dict) -> tuple:
    return c["fact_label"], c["op"], round(float(c["threshold"]), 4)


def streak(c: dict, history: list[list]) -> int:
    """이 조건이 이번까지 몇 회 연속인가. history: 직전 회차부터 거꾸로, 회차마다 조건 키 목록."""
    n = 1
    for keys in history:
        if key(c) not in {tuple(k) for k in keys}:
            break
        n += 1
    return n


def problems(c: dict, fs) -> list[str]:
    j = judge(c, fs)
    out = [j["why"]] if j and j["state"] != "ok" else []
    n = streak(c, fs.extras.get("thesis_history") or [])
    if n >= 3 and not c.get("keep_reason"):
        out.append(f"같은 조건이 {n}회 연속인데 유지 이유(keep_reason)가 없음")
    return out


def group_issues(groups: list[dict], fs) -> list[dict]:
    return [{"type": "weak_condition", "sentence": "", "detail": f"조건 '{c['fact_label']} {c['op']} {c['threshold']:g}': {p}"}
            for g in groups if not g.get("legacy") for d in ("upgrade", "downgrade") for c in g[d]["conditions"] for p in problems(c, fs)]


def usable(defaults: list[dict], fs) -> list[dict]:
    """기본 후보 중 지금 신호로 쓸 수 있는 것만."""
    return [x for x in defaults if not problems(x, fs)]


def repair(g: dict, defaults: list[dict], fs) -> tuple[dict, list[str]]:
    """재작성 뒤에도 남은 약한 조건을 빼고, 한 방향이 비면 기본 후보로 채운다. (새 판단, 바꾼 내역)"""
    out, log = dict(g), []
    for d in ("upgrade", "downgrade"):
        keep = [c for c in g[d]["conditions"] if not problems(c, fs)]
        log += [f"삭제 {c['fact_label']} {c['op']} {c['threshold']:g}" for c in g[d]["conditions"] if c not in keep]
        if g[d]["conditions"] and not keep:
            keep = [{"claim": x.get("claim", ""), "fact_label": x["fact_label"], "op": x["op"], "threshold": float(x["threshold"])}
                    for x in usable(defaults, fs) if x.get("direction") == d][:2]
            log += [f"추가 {c['fact_label']} {c['op']} {c['threshold']:g}" for c in keep]
        out[d] = {**g[d], "conditions": keep}
    if not out["upgrade"]["conditions"] and not out["downgrade"]["conditions"]:
        return g, []          # 바꿀 후보가 없으면 원래 조건을 두고 검증 경고로 남긴다
    return out, log


def menu(fs) -> str:
    """프롬프트용: 조건으로 쓸 수 있는 지표와 3개월 안에 닿을 수 있는 범위."""
    rows = []
    for label, r in (fs.extras.get("reach") or {}).items():
        f = fs.by_label(label)
        if f is None or not isinstance(f.value, (int, float)):
            continue
        rows.append(f"- {label}: 현재 {f.value:g}{f.unit}, 닿을 수 있는 범위 {f.value - r['down3m']:.{f.digits}f} ~ {f.value + r['up3m']:.{f.digits}f}{f.unit}")
    return "\n".join(rows)
