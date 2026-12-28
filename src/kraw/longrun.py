"""장기 월자료: ECOS에서 받아 비중 규칙과 과거 검증에 쓴다. 코스피 지수 자체는 저장하지 않고 월 등락률만 남긴다."""
from __future__ import annotations

import csv
import os
from datetime import date
from pathlib import Path

import pandas as pd

from .sources import ecos

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "data" / "decision" / "korea_monthly.csv"
START = date(1995, 1, 1)

# 이름: (통계표, 주기, 항목)
SERIES = {
    "kospi": ("802Y001", "D", ["0001000"]),
    "foreign": ("802Y001", "D", ["0030000"]),
    "div": ("901Y014", "M", ["1100000"]),
    "per": ("901Y014", "M", ["1110000"]),
    "ktb3": ("817Y002", "D", ["010200000"]),
    "ktb10": ("817Y002", "D", ["010210000"]),
    "cd91": ("817Y002", "D", ["010502000"]),
    "usd": ("731Y001", "D", ["0000001"]),
    "chip_price": ("402Y014", "M", ["30911AA", "D"]),
    "chip_export": ("403Y001", "M", ["30911AA"]),
}


def fetch(end: date, key: str | None = None) -> tuple[pd.DataFrame, dict[str, str]]:
    """월별 표와 실패 사유. 일별 자료는 월말·월평균·월합계로 바꾼다."""
    key = key or os.environ.get("ECOS_API_KEY", "")
    cols, err = {}, {}
    for name, (stat, cyc, items) in SERIES.items():
        r = ecos.fetch(key, stat, cyc, items, START, end)
        if not r.ok:
            err[name] = r.error or "실패"
            continue
        s = r.data["value"]
        m = s.groupby(s.index.to_period("M"))
        if name == "kospi":
            cols["kospi_r"] = m.last().pct_change() * 100
            cols["kospi_avg_r"] = m.mean().pct_change() * 100
        elif name == "usd":
            cols["usd"], cols["usd_avg"] = m.last(), m.mean()
        elif name == "foreign":
            cols["foreign"] = m.sum()
        elif name in ("ktb3", "ktb10", "cd91"):
            cols[name], cols[name + "_avg"] = m.last(), m.mean()
        else:
            cols[name] = m.last()
    df = pd.DataFrame(cols).sort_index()
    df.index = df.index.astype(str)
    return df, err


def save(df: pd.DataFrame, path: Path = PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.round(4).to_csv(path, index_label="ym", quoting=csv.QUOTE_MINIMAL)


def load(path: Path = PATH) -> pd.DataFrame:
    return pd.read_csv(path, index_col="ym")
