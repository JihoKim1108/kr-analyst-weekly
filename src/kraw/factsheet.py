"""Fact Sheet — LLM이 쓰는 모든 숫자의 출처.

공개 저장소에 커밋되므로 KRX 원시값(지수 레벨, 주가, 거래대금, 시가총액 원값)을 담지 않는다.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# 반올림 규칙(단위 → 소수 자리). Fact.digits가 있으면 그것이 우선.
DIGITS = {"%": 1, "%p": 1, "배": 1, "bp": 0, "억$": 1, "원": 1, "개": 0, "만명": 1, "": 1}


def rnd(v: Any, d: int) -> Any:
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, d) + 0.0  # −0.0 → 0.0
    return v


NEW_SINCE_LAST = "직전 회차 이후 갱신"  # 이번 회차에 새 값이 들어왔다
NO_NEW = "새 발표 없음"               # 지난 회차와 같은 값이다


@dataclass
class Fact:
    id: str
    label: str
    value: float | str | None
    unit: str
    as_of: str | None
    source: str
    kind: str  # macro | sector | deep | thesis | flow | calendar | missing
    released_this_week: bool = False
    digits: int | None = None
    context: dict[str, Any] = field(default_factory=dict)
    # 시점(RV-01): 관측 기준일과 발표·결정일을 구분한다. as_of는 표시용(관측 기간)으로 유지.
    obs_date: str | None = None        # 관측 기준일(YYYY-MM-DD 또는 YYYY-MM)
    released_at: str | None = None     # 발표·결정일(YYYY-MM-DD). 모르면 None
    release_basis: str = ""            # 결정일 | 관측일(일별 시장 데이터) | 공식 발표 일정 | 직전 회차 이후 갱신 | 새 발표 없음 | 발표일 미상

    def __post_init__(self):
        d = self.digits if self.digits is not None else DIGITS.get(self.unit, 1)
        self.digits = d
        self.value = rnd(self.value, d)
        self.context = {k: rnd(v, d if k not in ("pct_rank", "z", "pos52") else 2) for k, v in self.context.items()}
        if self.value is None and self.kind != "thesis":
            self.kind = "missing"

    def numbers(self) -> list[float]:
        """verify가 본문 숫자와 대조할 후보값(값·context·라벨 속 숫자)."""
        vals = [self.value, *self.context.values(), self.label]
        out = []
        for v in vals:
            if isinstance(v, bool) or v is None:
                continue
            if isinstance(v, (int, float)):
                out.append(float(v))
            elif isinstance(v, str):
                out += [float(x.replace(",", "")) for x in re.findall(r"-?\d[\d,]*\.?\d*", v)]
        return out


@dataclass
class FactSheet:
    week: str
    data_date: str
    facts: list[Fact] = field(default_factory=list)
    sources: dict[str, str] = field(default_factory=dict)  # 소스 → "ok" | 오류 메시지
    extras: dict[str, Any] = field(default_factory=dict)  # 렌더용 파생값(히트맵·차트) — 원시값 금지

    def add(self, f: Fact) -> Fact:
        if any(x.id == f.id for x in self.facts):
            raise ValueError(f"중복 Fact ID {f.id}")
        self.facts.append(f)
        return f

    def get(self, fid: str) -> Fact | None:
        return next((f for f in self.facts if f.id == fid), None)

    def by_label(self, label: str) -> Fact | None:
        return next((f for f in self.facts if f.label == label), None)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=1)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "FactSheet":
        d = json.loads(path.read_text(encoding="utf-8"))
        facts = [Fact(**f) for f in d.pop("facts")]
        return cls(facts=facts, **d)

    def for_prompt(self, prefixes: str = "MSDTFE") -> str:
        """LLM에 넘기는 사실 목록(한 줄에 하나). 발표·결정일과 이번 주 신규 여부를 함께 준다."""
        wk = self.extras.get("week_range") or {}
        lines = []
        if wk:
            lines.append(f"(보고서 주간: {wk.get('start')} ~ {wk.get('end')}. '이번 주' = 이 기간, '지난주' = 그 직전 주)")
        for f in self.facts:
            if f.id[0] not in prefixes:
                continue
            if f.kind == "missing":
                lines.append(f"[{f.id}] {f.label}: 결측 (출처 {f.source})")
                continue
            ctx = ", ".join(f"{k}={v}" for k, v in f.context.items())
            rel = ""
            if f.released_at:
                rel = f", {'결정' if f.release_basis == '결정일' else '발표'} {f.released_at}"
            elif f.kind == "macro" and f.release_basis:
                rel = f", {f.release_basis}"
            new = " · 이번 주 신규" if f.released_this_week else (" · 이번 주 이전 발표" if f.kind == "macro" else "")
            lines.append(f"[{f.id}] {f.label}: {f.value}{f.unit} (기준 {f.as_of}{rel}, {f.source}{new}){' {' + ctx + '}' if ctx else ''}")
        return "\n".join(lines)
