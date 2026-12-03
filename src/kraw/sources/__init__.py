"""HTTP 공통: 재시도 3회(지수 백오프), 타임아웃 20초. 어댑터는 예외를 밖으로 던지지 않는다."""
from __future__ import annotations

import time

import requests

TIMEOUT = 20
RETRIES = 3


class Http:
    """교체 가능한 세션(dry-run·테스트는 가짜 세션을 넣는다)."""

    session = requests.Session()
    sleep = staticmethod(time.sleep)


def http_get(url: str, params: dict | None = None, headers: dict | None = None) -> requests.Response:
    """성공 응답을 돌려주거나 마지막 오류를 RuntimeError로 올린다(어댑터가 잡아 SourceResult로 바꾼다)."""
    last = None
    for attempt in range(RETRIES):
        try:
            r = Http.session.get(url, params=params, headers=headers, timeout=TIMEOUT)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code in (400, 401, 403, 404):
                break  # 인증·요청 오류는 재시도해도 같다
        except requests.RequestException as e:
            last = f"{type(e).__name__}: {e}"
        Http.sleep(2**attempt)
    raise RuntimeError(last or "unknown HTTP error")
