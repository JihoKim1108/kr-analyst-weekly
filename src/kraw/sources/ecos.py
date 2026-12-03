"""한국은행 ECOS Open API — StatisticSearch / StatisticItemList."""
from __future__ import annotations

from datetime import date

import pandas as pd

from ..schemas import EcosRow, SourceResult, to_num, validate_rows
from . import http_get

BASE = "https://ecos.bok.or.kr/api"


def _fmt(d: date, cycle: str) -> str:
    if cycle == "D":
        return d.strftime("%Y%m%d")
    if cycle == "M":
        return d.strftime("%Y%m")
    if cycle == "Q":
        return f"{d.year}Q{(d.month - 1) // 3 + 1}"
    return str(d.year)


def _parse_time(t: str, cycle: str) -> pd.Timestamp:
    if cycle == "D":
        return pd.Timestamp(t[:4] + "-" + t[4:6] + "-" + t[6:8])
    if cycle == "M":
        return pd.Timestamp(t[:4] + "-" + t[4:6] + "-01")
    if cycle == "Q":  # 분기 말 월로 표시
        return pd.Timestamp(f"{t[:4]}-{int(t[-1]) * 3:02d}-01")
    return pd.Timestamp(f"{t}-12-01")


def parse(payload: dict, cycle: str) -> SourceResult:
    if "RESULT" in payload:  # 오류 또는 데이터 없음
        code, msg = payload["RESULT"].get("CODE"), payload["RESULT"].get("MESSAGE")
        return SourceResult.fail(f"ECOS {code}: {msg}" if code != "INFO-200" else "빈 응답(데이터 없음)")
    if "StatisticSearch" not in payload:
        return SourceResult.fail("스키마 위반: StatisticSearch 키 없음")
    try:
        rows = validate_rows(EcosRow, payload["StatisticSearch"].get("row", []))
    except ValueError as e:
        return SourceResult.fail(str(e))
    if not rows:
        return SourceResult.fail("빈 응답")
    df = pd.DataFrame(
        {"value": [to_num(r.DATA_VALUE) for r in rows]},
        index=pd.DatetimeIndex([_parse_time(r.TIME, cycle) for r in rows], name="t"),
    ).sort_index()
    df = df[~df.index.duplicated(keep="last")].dropna()
    if df.empty:
        return SourceResult.fail("스키마 위반: DATA_VALUE가 모두 숫자가 아님")
    return SourceResult(ok=True, data=df, as_of=df.index[-1].date())


def fetch(key: str, stat: str, cycle: str, items: list[str], start: date, end: date) -> SourceResult:
    if not key:
        return SourceResult.fail("ECOS_API_KEY 없음")
    url = f"{BASE}/StatisticSearch/{key}/json/kr/1/100000/{stat}/{cycle}/{_fmt(start, cycle)}/{_fmt(end, cycle)}/" + "/".join(items)
    try:
        return parse(http_get(url).json(), cycle)
    except Exception as e:  # noqa: BLE001 — 어댑터는 예외를 밖으로 던지지 않는다
        return SourceResult.fail(f"ECOS {stat}: {e}".replace(key, "***"))


def item_list(key: str, stat: str) -> list[dict]:
    """doctor용: 통계표의 항목 목록."""
    url = f"{BASE}/StatisticItemList/{key}/json/kr/1/1000/{stat}"
    try:
        return http_get(url).json().get("StatisticItemList", {}).get("row", [])
    except Exception:  # noqa: BLE001
        return []
