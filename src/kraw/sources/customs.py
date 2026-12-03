"""공공데이터포털 관세청 품목별 수출입실적(Itemtrade) — XML 응답.

조회기간은 1년 이내 → 12개월 단위로 나눠 호출. 월 1회, 익월 중순 갱신(확정치).
응답 필드: year(YYYY.MM), hsCd, statKor, expDlr(달러), expWgt(kg), impDlr, impWgt, balPayments.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

import pandas as pd

from ..schemas import CustomsItem, SourceResult, to_num, validate_rows
from . import http_get

URL = "https://apis.data.go.kr/1220000/Itemtrade/getItemtradeList"


def parse_xml(text: str, hs: str) -> pd.DataFrame:
    root = ET.fromstring(text)
    code = root.findtext(".//resultCode") or root.findtext(".//returnReasonCode")
    if code not in (None, "00"):
        msg = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg")
        raise RuntimeError(f"관세청 {code}: {msg}")
    items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
    recs = validate_rows(CustomsItem, items)
    rows = [r for r in recs if r.year[:4].isdigit()]  # '총계' 행 제외
    exact = [r for r in rows if (r.hsCd or "") == hs]
    use = exact or [r for r in rows if (r.hsCd or "").startswith(hs)] or rows
    df = pd.DataFrame(
        {
            "t": [pd.Timestamp(r.year.replace(".", "-") + "-01") for r in use],
            "value": [to_num(r.expDlr) for r in use],
            "weight": [to_num(r.expWgt) for r in use],
        }
    )
    return df.groupby("t").sum(min_count=1)


def _chunks(start: date, end: date):
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        ey, em = (y, m + 11) if m + 11 <= 12 else (y + 1, m - 1)
        if (ey, em) > (end.year, end.month):
            ey, em = end.year, end.month
        yield f"{y}{m:02d}", f"{ey}{em:02d}"
        y, m = (ey, em + 1) if em < 12 else (ey + 1, 1)


def fetch(key: str, hs: str, start: date, end: date) -> SourceResult:
    if not key:
        return SourceResult.fail("DATA_GO_KR_KEY 없음")
    try:
        frames = []
        for s, e in _chunks(start, end):
            r = http_get(URL, params={"serviceKey": key, "strtYymm": s, "endYymm": e, "hsSgn": hs})
            frames.append(parse_xml(r.text, hs))
        df = pd.concat(frames).sort_index()
        df = df[~df.index.duplicated(keep="last")].dropna(subset=["value"])
        if df.empty:
            return SourceResult.fail(f"관세청 HS {hs}: 빈 응답")
        return SourceResult(ok=True, data=df, as_of=df.index[-1].date())
    except Exception as e:  # noqa: BLE001
        return SourceResult.fail(f"관세청 HS {hs}: {e}".replace(key, "***"))
