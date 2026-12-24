"""HTTP 공통: 재시도 3회(지수 백오프), 타임아웃 20초. 어댑터는 예외를 밖으로 던지지 않는다.

호스트 차단기: 한 호스트에서 3회 모두 연결 단계(ConnectTimeout·ConnectionError)로 실패하면
그 호스트를 '연결 불가'로 표시하고, 이후 같은 호스트 요청은 기다리지 않고 바로 실패시킨다.
(W51: ECOS·관세청 서버에 연결이 안 되자 시리즈마다 1분씩 기다려 fetch만 55분이 걸렸다.)
`Http.reset()`으로 표시를 지우고 다시 시도할 수 있다.
"""
from __future__ import annotations

import time
from urllib.parse import urlparse

import requests

TIMEOUT = 20
RETRIES = 3


class Http:
    """교체 가능한 세션(dry-run·테스트는 가짜 세션을 넣는다)."""

    session = requests.Session()
    sleep = staticmethod(time.sleep)
    down: dict[str, str] = {}  # host → 마지막 연결 오류 종류(URL에 키가 있을 수 있어 메시지는 저장하지 않는다)

    @classmethod
    def reset(cls) -> None:
        cls.down = {}


class HostDown(RuntimeError):
    """호스트에 연결하지 못함(시간 초과·연결 거부). 키·요청 오류와 구분한다."""


def http_get(url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
    """성공 응답을 돌려주거나 마지막 오류를 RuntimeError로 올린다(어댑터가 잡아 SourceResult로 바꾼다)."""
    host = urlparse(url).netloc
    if host in Http.down:
        raise HostDown(f"{host} 연결 불가 — 앞선 요청이 연결 단계에서 실패해 건너뜀")
    last, kind, conn_only = None, "", True
    for attempt in range(RETRIES):
        try:
            r = Http.session.get(url, params=params, headers=headers, timeout=TIMEOUT)
            conn_only = False
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code in (400, 401, 403, 404):
                break  # 인증·요청 오류는 재시도해도 같다
        except requests.ConnectionError as e:  # ConnectTimeout 포함 — 서버에 닿지 못함
            last, kind = f"{type(e).__name__}: {e}", type(e).__name__
        except requests.RequestException as e:  # ReadTimeout 등: 연결은 됐음
            last, conn_only = f"{type(e).__name__}: {e}", False
        if attempt < RETRIES - 1:
            Http.sleep(2**attempt)
    if conn_only and last:
        Http.down[host] = kind
        raise HostDown(last)
    raise RuntimeError(last or "unknown HTTP error")
