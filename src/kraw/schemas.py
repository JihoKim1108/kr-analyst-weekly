"""각 소스 응답의 '계약'. 필드명이 바뀌면 ValidationError → '스키마 위반'으로 명확히 실패한다."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import pandas as pd
from pydantic import BaseModel, ConfigDict, ValidationError


@dataclass
class SourceResult:
    ok: bool
    data: pd.DataFrame | None = None
    error: str | None = None
    as_of: date | None = None

    @classmethod
    def fail(cls, msg: str) -> "SourceResult":
        return cls(ok=False, data=None, error=msg)


class _Row(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EcosRow(_Row):
    STAT_CODE: str
    ITEM_CODE1: str
    TIME: str
    DATA_VALUE: str | None


class KrxIndexRow(_Row):
    BAS_DD: str
    IDX_NM: str
    CLSPRC_IDX: str


class KrxStockRow(_Row):
    BAS_DD: str
    ISU_CD: str
    ISU_NM: str
    TDD_CLSPRC: str
    MKTCAP: str


class DartRow(_Row):
    bsns_year: str
    stock_code: str | None = None
    reprt_code: str
    account_nm: str
    fs_div: str
    sj_div: str
    thstrm_amount: str | None = None
    thstrm_add_amount: str | None = None


class CustomsItem(_Row):
    year: str
    hsCd: str | None = None
    expDlr: str
    expWgt: str


def validate_rows(model: type[_Row], rows: list[dict[str, Any]]) -> list[_Row]:
    """모든 행을 검증한다. 하나라도 어긋나면 ValueError('스키마 위반 ...')."""
    out = []
    for i, r in enumerate(rows):
        try:
            out.append(model.model_validate(r))
        except ValidationError as e:
            fields = ", ".join(".".join(map(str, err["loc"])) for err in e.errors())
            raise ValueError(f"스키마 위반({model.__name__}, 행 {i}): {fields}") from None
    return out


def to_num(s: str | None) -> float | None:
    if s is None:
        return None
    s = str(s).replace(",", "").strip()
    if s in ("", "-", "N/A"):
        return None
    try:
        return float(s)
    except ValueError:
        return None
