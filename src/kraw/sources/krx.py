"""KRX OPEN API — KOSPI 시리즈 일별시세정보, 유가증권 일별매매정보.

라이선스: 원천값은 메모리에서만 쓴다. 이 모듈의 결과를 파일로 저장하지 않는다.
인증: 요청 헤더 AUTH_KEY (OPEN API 서비스 상세 페이지에서 확인).
엔드포인트 경로·응답 필드명은 인증키가 없어 실제 응답으로 확인하지 못했다 → doctor가 검증.
"""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from ..schemas import KrxIndexRow, KrxStockRow, SourceResult, to_num, validate_rows
from . import http_get

BASE = "https://data-dbg.krx.co.kr/svc/apis"
INDEX_PATH = "idx/kospi_dd_trd"
STOCK_PATH = "sto/stk_bydd_trd"


def _call(key: str, path: str, d: date) -> list[dict]:
    r = http_get(f"{BASE}/{path}", params={"basDd": d.strftime("%Y%m%d")}, headers={"AUTH_KEY": key})
    payload = r.json()
    if "OutBlock_1" not in payload:
        raise ValueError(f"스키마 위반: OutBlock_1 없음 ({str(payload)[:120]})")
    return payload["OutBlock_1"] or []


def parse_index(rows: list[dict]) -> pd.DataFrame:
    recs = validate_rows(KrxIndexRow, rows)
    return pd.DataFrame({"name": [r.IDX_NM.strip() for r in recs], "close": [to_num(r.CLSPRC_IDX) for r in recs]})


def _short(code: str) -> str:
    code = code.strip()
    return code[3:9] if len(code) == 12 else code  # ISIN(KR7005930003) → 005930


def parse_stock(rows: list[dict]) -> pd.DataFrame:
    recs = validate_rows(KrxStockRow, rows)
    return pd.DataFrame(
        {
            "code": [_short(r.ISU_CD) for r in recs],
            "name": [r.ISU_NM for r in recs],
            "close": [to_num(r.TDD_CLSPRC) for r in recs],
            "mktcap": [to_num(r.MKTCAP) for r in recs],
        }
    )


def _day(key: str, path: str, target: date, parser) -> tuple[date, pd.DataFrame] | None:
    """target 이전 가장 가까운 거래일(최대 7일 소급)의 데이터."""
    for back in range(8):
        d = target - timedelta(days=back)
        if d.weekday() >= 5:
            continue
        rows = _call(key, path, d)
        if rows:
            return d, parser(rows)
    return None


def fetch_panel(key: str, targets: list[date], kind: str = "index") -> SourceResult:
    """여러 목표일의 횡단면을 받아 long 형식(date, name|code, ...)으로 반환."""
    if not key:
        return SourceResult.fail("KRX_API_KEY 없음")
    path, parser = (INDEX_PATH, parse_index) if kind == "index" else (STOCK_PATH, parse_stock)
    frames, seen = [], set()
    try:
        for t in sorted(set(targets)):
            got = _day(key, path, t, parser)
            if got is None or got[0] in seen:
                continue
            seen.add(got[0])
            frames.append(got[1].assign(date=pd.Timestamp(got[0])))
    except Exception as e:  # noqa: BLE001
        return SourceResult.fail(f"KRX {kind}: {e}".replace(key, "***"))
    if not frames:
        return SourceResult.fail(f"KRX {kind}: 빈 응답")
    df = pd.concat(frames, ignore_index=True)
    return SourceResult(ok=True, data=df, as_of=df["date"].max().date())


def index_names(key: str, d: date) -> list[str]:
    """doctor·sectors 명령용: 해당일 응답의 지수명 전체."""
    got = _day(key, INDEX_PATH, d, parse_index)
    return sorted(got[1]["name"].tolist()) if got else []
