import json
import sys
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"
sys.path.insert(0, str(FIX))


class Resp:
    def __init__(self, status=200, text="", content=b""):
        self.status_code, self.text, self.content = status, text, content

    def json(self):
        return json.loads(self.text)


class Stub:
    """정해진 응답을 순서대로(또는 마지막 것을 반복) 돌려주는 세션. 네트워크 없음."""

    def __init__(self, *responses):
        self.responses, self.urls = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.urls.append((url, params, headers))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def fixture(name: str, status: int = 200) -> Resp:
    return Resp(status, (FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def stub(monkeypatch):
    from kraw.sources import Http

    def install(*responses):
        s = Stub(*responses)
        monkeypatch.setattr(Http, "session", s)
        monkeypatch.setattr(Http, "sleep", staticmethod(lambda x: None))
        return s

    return install


@pytest.fixture(autouse=True)
def _reset_host_breaker(monkeypatch, tmp_path):
    """호스트 차단 표시(Http.down)가 테스트 사이에 남지 않게 한다."""
    from kraw.sources import Http

    from kraw import main

    monkeypatch.setattr(main, "EXPLORER", tmp_path / "explorer.json")     # 레포의 지난 값 파일을 건드리지 않는다
    Http.reset()
    yield
    Http.reset()


@pytest.fixture(autouse=True)
def _no_fred(monkeypatch):
    """테스트는 네트워크 없이 돈다. 저장된 미국 금리를 쓴다."""
    from kraw import indicators
    monkeypatch.setattr(indicators, "fetch_us", lambda *a, **k: None)
