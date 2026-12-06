"""공식 발표 일정(RV-06, B3): config/calendar.yaml을 읽고 다음 7일 일정을 고른다.

국내 일정은 원천의 한국 시각, 미국 일정은 원천의 미국 동부시각으로 적혀 있고 한국 시각은 여기서
zoneinfo로 서머타임을 반영해 계산한다. 숫자 예상치(컨센서스)는 다루지 않는다."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

ROOT = Path(__file__).resolve().parents[2]
ET = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")
WD = "월화수목금토일"
HORIZON_WARN_DAYS = 60


def _when(d: date, hhmm: str | None, tz) -> tuple[str, str | None, str]:
    """(date_kst, time_kst, 표시 문자열)."""
    if not hhmm:
        if tz is KST:
            return d.isoformat(), None, f"{d.month}/{d.day}({WD[d.weekday()]}) · 발표 시각 미기재"
        return d.isoformat(), None, f"미국 동부 {d.month}/{d.day}({WD[d.weekday()]}) · 발표 시각 미기재"
    hh, mm = str(hhmm).split(":")
    k = datetime(d.year, d.month, d.day, int(hh), int(mm), tzinfo=tz).astimezone(KST)
    return k.date().isoformat(), k.strftime("%H:%M"), f"{k.month}/{k.day}({WD[k.weekday()]}) {k:%H:%M} KST"


def load(path: Path | None = None) -> dict[str, Any]:
    data = yaml.safe_load((path or ROOT / "config" / "calendar.yaml").read_text(encoding="utf-8"))
    for e in data["events"]:
        if e.get("date_kst"):
            d, tz, t = date.fromisoformat(str(e["date_kst"])), KST, e.get("time_kst")
        else:
            d, tz, t = date.fromisoformat(str(e["date_et"])), ET, e.get("time_et")
        e["date_kst"], e["time_kst"], e["when_ko"] = _when(d, t, tz)
        e["sort_key"] = d.isoformat() if not t else f"{e['date_kst']} {e['time_kst']}"
    data["events"].sort(key=lambda e: e["sort_key"])
    return data


def upcoming(asof: date, cal: dict[str, Any], days: int = 7) -> list[dict[str, Any]]:
    """한국 날짜가 (asof, asof + days] 안인 일정."""
    lo, hi = asof.isoformat(), (asof + timedelta(days=days)).isoformat()
    return [e for e in cal["events"] if lo < e["date_kst"] <= hi]


def with_prior_values(events: list[dict[str, Any]], fs) -> list[dict[str, Any]]:
    """관련 Fact의 직전 값(코드가 포맷한 값)을 붙인다."""
    from .render import fmt

    out = []
    for e in events:
        prior = []
        for fid in e.get("related_anchor_ids") or []:
            f = fs.get(fid)
            if f is not None and f.kind != "missing":
                prior.append({"fid": fid, "label": f.label, "display": fmt(f), "as_of": f.as_of})
        out.append({**e, "prior": prior})
    return out


def horizon_warning(asof: date, cal: dict[str, Any]) -> list[str]:
    """범위(국내·미국)별 마지막 날짜가 60일 이내면 경고 문장."""
    out = []
    for scope in ("국내", "미국"):
        ds = [e["date_kst"] for e in cal["events"] if e.get("scope") == scope]
        if not ds:
            continue
        left = (date.fromisoformat(max(ds)) - asof).days
        if left <= HORIZON_WARN_DAYS:
            out.append(f"{scope} 일정 파일(config/calendar.yaml)의 마지막 날짜 {max(ds)}까지 {left}일 남음 — "
                       "공식 기관 페이지에서 다음 일정을 확인해 추가해야 한다")
    return out


def last_dates(cal: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for e in cal["events"]:
        s = e.get("scope", "")
        out[s] = max(out.get(s, ""), e["date_kst"])
    return out
