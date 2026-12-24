"""발행 보류: 핵심 지표가 비면 결측인 채로 내보내지 않고 직전 회차를 유지한다(2026-W51 1판 재발 방지)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

FILE = "_hold.json"
SOURCE_NAMES = {"ecos": "한국은행 ECOS", "customs": "관세청", "krx": "한국거래소", "dart": "금융감독원 DART"}


def failed_sources(inp) -> list[str]:
    """통째로 실패한 소스."""
    out = []
    if not any(r.ok for r in inp.ecos.values()):
        out.append("ecos")
    if not any(r.ok for r in inp.customs.values()):
        out.append("customs")
    if not (inp.krx_idx and inp.krx_idx.ok) or not (inp.krx_stk and inp.krx_stk.ok):
        out.append("krx")
    if not (inp.dart and inp.dart.ok):
        out.append("dart")
    return out


def missing_core(fs, cfg: dict) -> list[str]:
    """비어 있는 핵심 지표 이름(config/report.yaml publish_gate.core)."""
    out = []
    for c in cfg["publish_gate"]["core"]:
        f = fs.get(c["fact"])
        if f is None or f.kind == "missing" or f.value is None:
            out.append(c["name"])
    return out


def reasons(inp, fs, cfg: dict) -> dict | None:
    gate = cfg["publish_gate"]
    src = [s for s in failed_sources(inp) if s in gate["sources"]]
    miss = missing_core(fs, cfg)
    if not src and len(miss) < gate["max_missing"]:
        return None
    parts = []
    if src:
        parts.append("·".join(SOURCE_NAMES[s] for s in src) + " 자료를 받지 못했습니다")
    if miss:
        parts.append(f"핵심 지표 {len(miss)}개가 비었습니다({', '.join(miss)})")
    return {"sources": src, "missing": miss, "reason": ". ".join(parts) + "."}


def write(reports: Path, week: str, dd: date, now: datetime, why: dict) -> None:
    prev = read(reports) or {}
    tries = prev.get("attempts", 0) + 1 if prev.get("week") == week else 1
    reports.mkdir(parents=True, exist_ok=True)
    (reports / FILE).write_text(json.dumps({"week": week, "data_date": dd.isoformat(), "at": now.strftime("%Y-%m-%d %H:%M KST"),
                                            "attempts": tries, **why}, ensure_ascii=False, indent=1), encoding="utf-8")


def read(reports: Path) -> dict | None:
    p = reports / FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def active(reports: Path, latest_week: str | None) -> dict | None:
    """최신 회차보다 뒤인 주의 보류만 화면에 띄운다."""
    h = read(reports)
    return h if h and (latest_week is None or h["week"] > latest_week) else None


def clear(reports: Path) -> None:
    (reports / FILE).unlink(missing_ok=True)
