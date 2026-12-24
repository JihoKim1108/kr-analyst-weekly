"""Phase 1: 소스 어댑터 — 정상 / 빈 응답 / 스키마 위반 / HTTP 오류. 네트워크 없음."""
import io
import json
import zipfile
from datetime import date

from conftest import Resp, fixture

from kraw.sources import customs, dart, ecos, krx

D0, D1 = date(2026, 1, 1), date(2026, 12, 3)


# ── ECOS (실제 응답 녹화) ──
def test_ecos_daily_ok(stub):
    s = stub(fixture("ecos_daily_ktb3.json"))
    r = ecos.fetch("KEY", "817Y002", "D", ["010200000"], D0, D1)
    assert r.ok and r.as_of == date(2026, 12, 3)
    assert r.data["value"].iloc[-1] == 3.766
    assert "/817Y002/D/20260101/20261203/010200000" in s.urls[0][0]


def test_ecos_monthly_and_two_items(stub):
    stub(fixture("ecos_monthly_cpi.json"))
    r = ecos.fetch("KEY", "901Y009", "M", ["0"], D0, D1)
    assert r.ok and len(r.data) == 10 and str(r.data.index[0].date()) == "2026-02-01"
    stub(fixture("ecos_monthly_unemp_sa.json"))
    r = ecos.fetch("KEY", "901Y027", "M", ["I61BC", "I28B"], D0, D1)
    assert r.ok and len(r.data) == 2 and r.data["value"].tolist() == [2.6, 2.5]  # 2026-09, 10 계절조정 실업률


def test_ecos_empty(stub):
    stub(fixture("ecos_empty.json"))
    r = ecos.fetch("KEY", "901Y009", "M", ["0"], D0, D1)
    assert not r.ok and "빈 응답" in r.error


def test_ecos_bad_key(stub):
    stub(fixture("ecos_badkey.json"))
    r = ecos.fetch("SECRET", "901Y009", "M", ["0"], D0, D1)
    assert not r.ok and "INFO-100" in r.error and "SECRET" not in r.error


def test_ecos_schema_violation(stub):
    payload = json.loads(fixture("ecos_monthly_cpi.json").text)
    for row in payload["StatisticSearch"]["row"]:
        row.pop("DATA_VALUE")
        row["VALUE"] = "1"
    stub(Resp(200, json.dumps(payload)))
    r = ecos.fetch("KEY", "901Y009", "M", ["0"], D0, D1)
    assert not r.ok and "스키마 위반" in r.error and "DATA_VALUE" in r.error


def test_ecos_http_error_retries(stub):
    s = stub(Resp(500, "boom"))
    r = ecos.fetch("KEY", "901Y009", "M", ["0"], D0, D1)
    assert not r.ok and "HTTP 500" in r.error and len(s.urls) == 3


def test_ecos_quarter_time():
    r = ecos.parse({"StatisticSearch": {"row": [{"STAT_CODE": "200Y102", "ITEM_CODE1": "10211", "TIME": "2026Q3", "DATA_VALUE": "3.4"}]}}, "Q")
    assert str(r.data.index[0].date()) == "2026-09-01"


# ── KRX ──
def test_krx_index_ok(stub):
    s = stub(fixture("krx_index.json"))
    r = krx.fetch_panel("KEY", [date(2026, 11, 27)], "index")
    assert r.ok and set(r.data["name"]) == {"코스피", "전기·전자"}
    assert r.data.set_index("name").loc["코스피", "close"] == 2512.34
    assert s.urls[0][2] == {"AUTH_KEY": "KEY"} and s.urls[0][1] == {"basDd": "20261127"}


def test_krx_stock_isin_to_short(stub):
    stub(fixture("krx_stock.json"))
    r = krx.fetch_panel("KEY", [date(2026, 11, 27)], "stock")
    assert set(r.data["code"]) == {"005930", "000660"}


def test_krx_holiday_steps_back(stub):
    s = stub(Resp(200, '{"OutBlock_1": []}'), fixture("krx_index.json"))
    r = krx.fetch_panel("KEY", [date(2026, 11, 27)], "index")
    assert r.ok and [u[1]["basDd"] for u in s.urls] == ["20261127", "20261126"]


def test_krx_empty_all(stub):
    stub(Resp(200, '{"OutBlock_1": []}'))
    assert not krx.fetch_panel("KEY", [date(2026, 11, 27)], "index").ok


def test_krx_schema_violation(stub):
    stub(Resp(200, fixture("krx_index.json").text.replace("CLSPRC_IDX", "CLOSE")))
    r = krx.fetch_panel("KEY", [date(2026, 11, 27)], "index")
    assert not r.ok and "스키마 위반" in r.error and "CLSPRC_IDX" in r.error


def test_krx_http_401(stub):
    stub(fixture("krx_error.json", 401))
    r = krx.fetch_panel("SECRET", [date(2026, 11, 27)], "index")
    assert not r.ok and "401" in r.error and "SECRET" not in r.error


def test_krx_no_key():
    assert "KRX_API_KEY 없음" in krx.fetch_panel("", [date(2026, 11, 27)]).error


# ── DART ──
def _corp_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("CORPCODE.xml", "<result><list><corp_code>00126380</corp_code><stock_code>005930</stock_code></list>"
                                   "<list><corp_code>1</corp_code><stock_code> </stock_code></list></result>")
    return Resp(200, content=buf.getvalue())


def test_dart_ok_prefers_consolidated(stub):
    stub(_corp_zip(), fixture("dart_multi.json"), fixture("dart_nodata.json"))
    r = dart.fetch("KEY", ["005930"], [2025])
    assert r.ok
    q3 = r.data[(r.data.q == 3)].iloc[0]
    assert q3["revenue"] == 300 and q3["equity"] == 5000  # CFS 우선, 3개월 금액


def test_dart_quarter_from_cumulative():
    rows = dart.parse({"status": "000", "list": [
        {"bsns_year": "2025", "stock_code": "A", "reprt_code": "11013", "account_nm": "영업이익", "fs_div": "CFS", "sj_div": "IS", "thstrm_amount": "10"},
        {"bsns_year": "2025", "stock_code": "A", "reprt_code": "11012", "account_nm": "영업이익", "fs_div": "CFS", "sj_div": "IS", "thstrm_amount": "15", "thstrm_add_amount": "25"},
        {"bsns_year": "2025", "stock_code": "A", "reprt_code": "11014", "account_nm": "영업이익", "fs_div": "CFS", "sj_div": "IS", "thstrm_amount": "20", "thstrm_add_amount": "45"},
        {"bsns_year": "2025", "stock_code": "A", "reprt_code": "11011", "account_nm": "영업이익", "fs_div": "CFS", "sj_div": "IS", "thstrm_amount": "70"},
    ]})
    q = dart.quarterly(dart.tidy(rows))
    assert q["op"].tolist() == [10, 15, 20, 25]  # 4분기 = 연간 70 − 3분기 누적 45


def test_dart_unmapped_and_badkey(stub):
    stub(_corp_zip())
    assert "매핑 실패" in dart.fetch("KEY", ["999999"], [2025]).error
    stub(_corp_zip(), fixture("dart_badkey.json"))
    r = dart.fetch("KEY", ["005930"], [2025])
    assert not r.ok and "010" in r.error


def test_dart_schema_violation(stub):
    stub(_corp_zip(), Resp(200, fixture("dart_multi.json").text.replace("account_nm", "acct")))
    r = dart.fetch("KEY", ["005930"], [2025])
    assert not r.ok and "스키마 위반" in r.error


def test_dart_http_error(stub):
    stub(Resp(503, "down"))
    assert "HTTP 503" in dart.fetch("KEY", ["005930"], [2025]).error


# ── 관세청 ──
def test_customs_ok_skips_total(stub):
    s = stub(fixture("customs_ok.xml"))
    r = customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 2, 28))
    assert r.ok and r.data["value"].tolist() == [1000, 1200] and r.data["weight"].tolist() == [10, 10]
    assert s.urls[0][1]["hsSgn"] == "8542" and s.urls[0][1]["strtYymm"] == "202601"


def test_customs_sums_leaf_codes(stub):
    stub(fixture("customs_leaf.xml"))
    r = customs.fetch("KEY", "854232", date(2026, 1, 1), date(2026, 1, 31))
    assert r.data["value"].iloc[0] == 1000 and r.data["weight"].iloc[0] == 5


def test_customs_chunks_one_year():
    ch = list(customs._chunks(date(2015, 1, 1), date(2016, 3, 1)))
    assert ch == [("201501", "201512"), ("201601", "201603")]


def test_customs_schema_badkey_http(stub):
    stub(fixture("customs_schema.xml"))
    assert "스키마 위반" in customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 1, 31)).error
    stub(fixture("customs_badkey.xml"))
    assert "등록되지 않은" in customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 1, 31)).error
    stub(Resp(403, "forbidden"))
    assert "HTTP 403" in customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 1, 31)).error


def test_customs_empty(stub):
    stub(Resp(200, "<response><header><resultCode>00</resultCode></header><body><items></items></body></response>"))
    assert not customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 1, 31)).ok


# ── 호스트 차단기(W51: ECOS·관세청 연결 시간 초과로 fetch 55분) ──
class _Down:
    """연결 단계에서 늘 실패하는 세션. 호출 수를 센다."""

    def __init__(self, exc):
        self.exc, self.calls = exc, 0

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls += 1
        raise self.exc


def test_connect_timeout_trips_host_and_skips_rest(monkeypatch):
    import requests

    from kraw.sources import Http

    s = _Down(requests.ConnectTimeout("Connection to ecos.bok.or.kr timed out"))
    monkeypatch.setattr(Http, "session", s)
    monkeypatch.setattr(Http, "sleep", staticmethod(lambda x: None))
    Http.reset()
    r1 = ecos.fetch("SECRET", "901Y009", "M", ["0"], D0, D1)
    r2 = ecos.fetch("SECRET", "817Y002", "D", ["010200000"], D0, D1)
    assert not r1.ok and not r2.ok and "SECRET" not in r1.error + r2.error
    assert s.calls == 3  # 첫 시리즈만 3회 시도, 둘째는 바로 실패
    assert "건너뜀" in r2.error and "ecos.bok.or.kr" in Http.down
    Http.reset()
    ecos.fetch("SECRET", "901Y009", "M", ["0"], D0, D1)
    assert s.calls == 6  # reset 뒤에는 다시 시도


def test_read_timeout_does_not_trip_host(monkeypatch):
    import requests

    from kraw.sources import Http

    s = _Down(requests.ReadTimeout("read timed out"))
    monkeypatch.setattr(Http, "session", s)
    monkeypatch.setattr(Http, "sleep", staticmethod(lambda x: None))
    Http.reset()
    customs.fetch("KEY", "8542", date(2026, 1, 1), date(2026, 6, 1))
    assert not Http.down and s.calls == 3


def test_http_error_does_not_trip_host(stub):
    from kraw.sources import Http

    Http.reset()
    stub(Resp(500, "boom"))
    ecos.fetch("KEY", "901Y009", "M", ["0"], D0, D1)
    assert not Http.down
