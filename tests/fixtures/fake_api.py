"""가짜 HTTP 세션 — dry-run과 통합 테스트용 합성(가상) 데이터.

실제 API와 같은 URL·응답 형식을 흉내 내지만 값은 결정적 난수로 만든 가상 수치다.
이 데이터로 만든 보고서에는 '모의 데이터' 배너가 붙는다.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import random
import zipfile
from datetime import date, timedelta
from urllib.parse import urlparse

TODAY = date(2026, 12, 4)  # 모의 데이터 기준일(금)

# (stat, item1) → (시작값, 월간 변동폭, 추세)
ECOS_LEVELS = {
    ("722Y001", "0101000"): (1.5, 0.0, 0.0),
    ("817Y002", "010200000"): (1.7, 0.04, 0.0),
    ("817Y002", "010210000"): (2.0, 0.04, 0.0),
    ("817Y002", "010300000"): (2.2, 0.04, 0.0),
    ("731Y001", "0000001"): (1180, 4, 0.2),
    ("731Y001", "0000002"): (1000, 4, -0.3),
    ("731Y001", "0000053"): (180, 0.6, 0.02),
    ("511Y003", "FMB"): (2.6, 0.08, 0.0),
    ("200Y102", "10211"): (2.5, 0.4, 0.0),
    ("901Y067", "I16E"): (100, 0.25, 0.0),
    ("901Y067", "I16D"): (100, 0.2, 0.0),
    ("901Y027", "I61BC"): (3.5, 0.1, -0.005),
    ("901Y027", "I61E"): (60.5, 0.1, 0.02),
    ("901Y027", "I61BA"): (26000, 40, 15),
    ("301Y013", "000000"): (7000, 900, 20),
    ("511Y002", "FME"): (100, 2, 0.0),
    ("512Y013", "C0000"): (72, 2, 0.0),
    ("901Y118", "T002"): (40000000, 1500000, 250000),
    ("901Y118", "T004"): (35000000, 1500000, 200000),
    # 투자자별 순매수(백만원): 0 근처에서 움직이는 가상 값
    ("901Y055", "S22CC"): (0, 4000000, 0.0),
    ("901Y055", "S22CA"): (0, 3000000, 0.0),
    ("901Y055", "S22CB"): (0, 3500000, 0.0),
    ("901Y055", "S22CF"): (0, 1500000, 0.0),
}


def _rng(*key) -> random.Random:
    return random.Random(int(hashlib.md5("|".join(map(str, key)).encode()).hexdigest()[:12], 16))


def _walk(key, n, base, step, trend, mean_revert=True):
    r, x, out = _rng(*key), base, []
    for i in range(n):
        x += trend + r.gauss(0, step) + (0.03 * (base - x) if mean_revert and trend == 0 else 0)
        out.append(x)
    return out


def _bdays(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


class _Resp:
    def __init__(self, status=200, text="", content=b"", js=None):
        self.status_code, self.text, self.content, self._js = status, text, content, js

    def json(self):
        return self._js if self._js is not None else json.loads(self.text)


class FakeSession:
    def __init__(self, today: date = TODAY):
        self.today = today
        self.calls = 0

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls += 1
        host, path = urlparse(url).netloc, urlparse(url).path
        if "ecos" in host:
            return self._ecos(path)
        if "krx" in host:
            return self._krx(path, params)
        if "opendart" in host:
            return self._dart(path, params)
        if "data.go.kr" in host:
            return self._customs(params)
        return _Resp(404, "not found")

    # ── ECOS ──
    def _ecos(self, path):
        p = path.split("/")
        i = p.index("StatisticSearch")
        stat, cycle, frm, to, items = p[i + 6], p[i + 7], p[i + 8], p[i + 9], p[i + 10:]
        key = (stat, items[0])
        base, step, trend = ECOS_LEVELS.get(key, (100, 0.4, 0.25))
        start = date(2010, 1, 1)
        months = (self.today.year - 2010) * 12 + self.today.month
        lag = 0 if cycle == "D" else (1 if stat in ("901Y009", "901Y010", "511Y002", "511Y003", "512Y013", "901Y062") else 2)
        rows = []
        if cycle == "D":
            days = list(_bdays(start, self.today - timedelta(days=0)))
            if stat == "722Y001":
                vals = [max(0.5, round(base + 1.75 * math.sin(i / 700), 2) // 0.25 * 0.25) for i in range(len(days))]
            else:
                vals = _walk(key, len(days), base, step / 4.5, trend / 21)
            for d, v in zip(days, vals):
                t = d.strftime("%Y%m%d")
                if frm <= t <= to:
                    rows.append((t, v))
        else:
            vals = _walk(key, months - lag, base, step, trend)
            for k, v in enumerate(vals):
                y, m = 2010 + k // 12, k % 12 + 1
                if cycle == "Q":
                    if m % 3:
                        continue
                    t = f"{y}Q{m // 3}"
                else:
                    t = f"{y}{m:02d}"
                if frm <= t <= to:
                    rows.append((t, v))
        if not rows:
            return _Resp(js={"RESULT": {"CODE": "INFO-200", "MESSAGE": "해당하는 데이터가 없습니다."}})
        dg = 3 if base < 10 else 1
        return _Resp(js={"StatisticSearch": {"list_total_count": len(rows), "row": [
            {"STAT_CODE": stat, "STAT_NAME": "모의", "ITEM_CODE1": items[0], "ITEM_NAME1": "모의", "UNIT_NAME": "",
             "TIME": t, "DATA_VALUE": f"{v:.{dg}f}"} for t, v in rows]}})

    # ── KRX ──
    _idx_cache: dict = {}

    def _series(self, name, base, step, drift):
        if name not in self._idx_cache:
            days = list(_bdays(date(2010, 1, 4), self.today))
            r, x, vals = _rng("krx", name), base, {}
            for d in days:
                x *= math.exp(drift + r.gauss(0, step))
                vals[d] = x
            self._idx_cache[name] = vals
        return self._idx_cache[name]

    def _krx(self, path, params):
        d = date(int(params["basDd"][:4]), int(params["basDd"][4:6]), int(params["basDd"][6:]))
        if d > self.today or d.weekday() >= 5 or (d.month == 1 and d.day == 1):
            return _Resp(js={"OutBlock_1": []})
        if path.endswith("kospi_dd_trd"):
            import yaml  # 섹터명은 config에서 — 응답 흉내
            from pathlib import Path

            cfg = yaml.safe_load((Path(__file__).parents[2] / "config/sectors.yaml").read_text())
            names = [cfg["benchmark"]["krx_name"], "코스피 200"] + [s["krx_name"] for s in cfg["sectors"]]
            rows = []
            for n in names:
                drift = 0.0004 if n in ("전기·전자", "증권") else 0.0001
                v = self._series(n, 2000, 0.011, drift)[d]
                rows.append({"BAS_DD": params["basDd"], "IDX_CLSS": "KOSPI", "IDX_NM": n, "CLSPRC_IDX": f"{v:,.2f}",
                             "CMPPREVDD_IDX": "0", "FLUC_RT": "0", "ACC_TRDVAL": "0", "MKTCAP": "0"})
            return _Resp(js={"OutBlock_1": rows})
        stocks = {"005930": (3.0e14, 0.016), "000660": (6.0e13, 0.022), "042700": (2.0e12, 0.03), "000990": (1.5e12, 0.02),
                  "005380": (4.0e13, 0.015)}
        rows = []
        for code, (cap, vol) in stocks.items():
            v = self._series(code, cap, vol, 0.0005)[d]
            rows.append({"BAS_DD": params["basDd"], "ISU_CD": f"KR7{code}003", "ISU_NM": f"모의{code}", "MKT_NM": "KOSPI",
                         "TDD_CLSPRC": f"{v / 1e9:,.0f}", "MKTCAP": f"{v:.0f}", "LIST_SHRS": "1000000000"})
        return _Resp(js={"OutBlock_1": rows})

    # ── DART ──
    CORPS = {"005930": "00126380", "000660": "00164779", "042700": "00161383", "000990": "00119701"}

    def _dart(self, path, params):
        if path.endswith("corpCode.xml"):
            xml = "<result>" + "".join(
                f"<list><corp_code>{c}</corp_code><corp_name>모의</corp_name><stock_code>{s}</stock_code></list>"
                for s, c in self.CORPS.items()) + "<list><corp_code>99999999</corp_code><stock_code> </stock_code></list></result>"
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("CORPCODE.xml", xml)
            return _Resp(content=buf.getvalue())
        year, rc = int(params["bsns_year"]), params["reprt_code"]
        q = {"11013": 1, "11012": 2, "11014": 3, "11011": 4}[rc]
        q_end = date(year, q * 3, 28)
        if (self.today - q_end).days < (90 if q == 4 else 45):
            return _Resp(js={"status": "013", "message": "조회된 데이타가 없습니다."})
        inv = {v: k for k, v in self.CORPS.items()}
        rows = []
        for corp in params["corp_code"].split(","):
            stock = inv[corp]
            scale = {"005930": 7e13, "000660": 1.5e13, "042700": 1.5e11, "000990": 3e11}[stock]

            def qv(yy, qq, k):
                cyc = 1 + 0.35 * math.sin((yy * 4 + qq) / 3.0 + len(stock))
                return scale * cyc * (1.04 ** (yy - 2015)) * k

            margin = {"005930": 0.12, "000660": 0.25, "042700": 0.3, "000990": 0.15}[stock]
            vals = {"매출액": lambda yy, qq: qv(yy, qq, 1), "영업이익": lambda yy, qq: qv(yy, qq, margin) * (1.3 if qq % 2 else 0.8),
                    "당기순이익(손실)": lambda yy, qq: qv(yy, qq, margin * 0.8) * (1.3 if qq % 2 else 0.8)}
            for acc, fn in vals.items():
                cum = sum(fn(year, k) for k in range(1, q + 1))
                rows.append({"bsns_year": str(year), "stock_code": stock, "reprt_code": rc, "account_nm": acc, "fs_div": "CFS",
                             "sj_div": "IS", "thstrm_amount": f"{(cum if q == 4 else fn(year, q)):,.0f}",
                             "thstrm_add_amount": "" if q == 4 else f"{cum:,.0f}"})
            eq = scale * 5 * (1.06 ** (year - 2015 + q / 4))
            rows.append({"bsns_year": str(year), "stock_code": stock, "reprt_code": rc, "account_nm": "자본총계", "fs_div": "CFS",
                         "sj_div": "BS", "thstrm_amount": f"{eq:,.0f}"})
            rows.append({"bsns_year": str(year), "stock_code": stock, "reprt_code": rc, "account_nm": "자본총계", "fs_div": "OFS",
                         "sj_div": "BS", "thstrm_amount": "1"})
        return _Resp(js={"status": "000", "message": "정상", "list": rows})

    # ── 관세청 ──
    def _customs(self, params):
        hs = params["hsSgn"]
        s, e = params["strtYymm"], params["endYymm"]
        last = date(self.today.year, self.today.month, 1) - timedelta(days=1)
        if self.today.day < 15:
            last = date(last.year, last.month, 1) - timedelta(days=1)
        items = []
        y, m = int(s[:4]), int(s[4:])
        tot_v = tot_w = 0.0
        while (y, m) <= (int(e[:4]), int(e[4:])) and (y, m) <= (last.year, last.month):
            k = (y - 2010) * 12 + m
            base = 6e9 if hs == "8542" else 3.5e9
            cyc = 1 + 0.45 * math.sin(k / 9.0)
            v = base * cyc * (1.05 ** (y - 2015)) * (1 + _rng(hs, y, m).gauss(0, 0.04))
            price = 900 * (1 + 0.3 * math.sin(k / 9.0 - 0.5)) * (1.03 ** (y - 2015))
            w = v / price
            tot_v, tot_w = tot_v + v, tot_w + w
            items.append(f"<item><balPayments>0</balPayments><expDlr>{v:.0f}</expDlr><expWgt>{w:.0f}</expWgt><hsCd>{hs}</hsCd>"
                         f"<impDlr>0</impDlr><impWgt>0</impWgt><statKor>모의</statKor><year>{y}.{m:02d}</year></item>")
            y, m = (y, m + 1) if m < 12 else (y + 1, 1)
        items.append(f"<item><expDlr>{tot_v:.0f}</expDlr><expWgt>{tot_w:.0f}</expWgt><hsCd>-</hsCd><year>총계</year></item>")
        xml = ("<response><header><resultCode>00</resultCode><resultMsg>NORMAL SERVICE.</resultMsg></header>"
               f"<body><items>{''.join(items)}</items></body></response>")
        return _Resp(text=xml)
