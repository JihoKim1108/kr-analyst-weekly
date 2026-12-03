"""OpenDART — corpCode.xml(고유번호), fnlttMultiAcnt(다중회사 주요계정)."""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile

import pandas as pd

from ..schemas import DartRow, SourceResult, to_num, validate_rows
from . import http_get

BASE = "https://opendart.fss.or.kr/api"
REPORTS = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}  # 1분기, 반기, 3분기, 사업보고서
ACCOUNTS = {"매출액": "revenue", "영업이익": "op", "당기순이익": "ni", "당기순이익(손실)": "ni", "자본총계": "equity"}


def corp_codes(key: str) -> dict[str, str]:
    """종목코드 → DART 고유번호. 종목코드를 하드코딩하지 않고 매 실행 공식 파일에서 찾는다."""
    r = http_get(f"{BASE}/corpCode.xml", params={"crtfc_key": key})
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        root = ET.fromstring(z.read(z.namelist()[0]))
    return {
        el.findtext("stock_code").strip(): el.findtext("corp_code")
        for el in root.iter("list")
        if (el.findtext("stock_code") or "").strip()
    }


def parse(payload: dict) -> list[DartRow]:
    status = payload.get("status")
    if status == "013":  # 조회된 데이터 없음
        return []
    if status != "000":
        raise RuntimeError(f"DART {status}: {payload.get('message')}")
    return validate_rows(DartRow, payload.get("list", []))


def tidy(rows: list[DartRow]) -> pd.DataFrame:
    """행 → (stock, year, q, account, cum, q_amt). 연결(CFS) 우선, 없으면 별도(OFS)."""
    recs = []
    for r in rows:
        acc = ACCOUNTS.get(r.account_nm.strip())
        if not acc or (acc == "equity") != (r.sj_div == "BS"):
            continue
        q = REPORTS[r.reprt_code]
        amt, add = to_num(r.thstrm_amount), to_num(r.thstrm_add_amount)
        # 손익: 누적(add)이 있으면 그것이 연초 누적, thstrm은 3개월. 사업보고서는 thstrm이 연간 누적.
        cum = add if add is not None else (amt if q in (1, 4) else None)
        q_amt = amt if (add is not None or q == 1) else None
        recs.append(dict(stock=r.stock_code, year=int(r.bsns_year), q=q, acc=acc, fs=r.fs_div, cum=cum, q_amt=q_amt, bal=amt))
    df = pd.DataFrame(recs)
    if df.empty:
        return df
    df["pri"] = (df["fs"] != "CFS").astype(int)
    return df.sort_values("pri").drop_duplicates(["stock", "year", "q", "acc"]).drop(columns=["pri", "fs"])


def quarterly(df: pd.DataFrame) -> pd.DataFrame:
    """분기 단독 손익(3개월)과 분기말 자본. 4분기 = 연간 − 3분기 누적."""
    out = []
    for (stock, year), g in df.groupby(["stock", "year"]):
        row = {}
        for acc in ("revenue", "op", "ni"):
            s = g[g.acc == acc].set_index("q")
            cum = s["cum"].to_dict() if not s.empty else {}
            qa = s["q_amt"].to_dict() if not s.empty else {}
            for q in (1, 2, 3, 4):
                v = qa.get(q)
                if v is None or pd.isna(v):
                    a, b = cum.get(q), (cum.get(q - 1) if q > 1 else 0.0)
                    v = a - b if a is not None and b is not None and not pd.isna(a) and not pd.isna(b) else None
                row.setdefault(q, {})[acc] = v
        eq = g[g.acc == "equity"].set_index("q")["bal"].to_dict()
        for q in (1, 2, 3, 4):
            row.setdefault(q, {})["equity"] = eq.get(q)
            out.append(dict(stock=stock, year=year, q=q, **row[q]))
    res = pd.DataFrame(out)
    res = res.dropna(subset=["revenue", "op", "ni", "equity"], how="all")
    res["period"] = pd.PeriodIndex.from_fields(year=res["year"], quarter=res["q"], freq="Q")
    return res.sort_values(["stock", "period"]).reset_index(drop=True)


def fetch(key: str, stock_codes: list[str], years: list[int]) -> SourceResult:
    if not key:
        return SourceResult.fail("DART_API_KEY 없음")
    try:
        cmap = corp_codes(key)
        missing = [c for c in stock_codes if c not in cmap]
        corps = [cmap[c] for c in stock_codes if c in cmap]
        if not corps:
            return SourceResult.fail(f"DART: 종목코드 매핑 실패 {missing}")
        rows: list[DartRow] = []
        for y in years:
            for rc in REPORTS:
                payload = http_get(
                    f"{BASE}/fnlttMultiAcnt.json",
                    params={"crtfc_key": key, "corp_code": ",".join(corps), "bsns_year": str(y), "reprt_code": rc},
                ).json()
                rows += parse(payload)
        df = tidy(rows)
        if df.empty:
            return SourceResult.fail("DART: 빈 응답")
        q = quarterly(df)
        res = SourceResult(ok=True, data=q, as_of=q["period"].max().end_time.date())
        if missing:
            res.error = f"매핑 실패 종목 {missing}"
        return res
    except Exception as e:  # noqa: BLE001
        return SourceResult.fail(f"DART: {e}".replace(key, "***"))
