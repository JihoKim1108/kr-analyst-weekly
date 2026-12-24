"""W51 재발 방지: ECOS·관세청 서버에 연결이 안 될 때 — 빨리 포기하고, 잠시 뒤 한 번 더, 결과는 경고로 남긴다."""
import requests
from fake_api import TODAY, FakeSession

from kraw import main
from kraw.sources import Http


class Flaky(FakeSession):
    """ECOS·관세청 호스트가 처음 `fail_until`번째 sleep(재시도 대기) 전까지 연결 불가."""

    def __init__(self, recover: bool):
        super().__init__(TODAY)
        self.recover, self.waited, self.public_calls = recover, False, 0

    def get(self, url, params=None, headers=None, timeout=None):
        if "ecos" in url or "data.go.kr" in url:
            self.public_calls += 1
            if not (self.recover and self.waited):
                raise requests.ConnectTimeout("timed out (connect timeout=20)")
        return super().get(url, params, headers, timeout)


def _run(monkeypatch, recover: bool):
    s = Flaky(recover)
    sleeps = []

    def sleep(x):
        sleeps.append(x)
        if x >= 60:
            s.waited = True

    monkeypatch.setattr(Http, "session", s)
    monkeypatch.setattr(Http, "sleep", staticmethod(sleep))
    monkeypatch.setenv("KRAW_RETRY_WAIT", "120")
    for k in ("ECOS_API_KEY", "KRX_API_KEY", "DART_API_KEY", "DATA_GO_KR_KEY"):
        monkeypatch.setenv(k, "KEY")
    series, sectors, report = main.load_cfg()
    logs = []
    inp = main.fetch_all(series, sectors, report, TODAY, log=logs.append)
    return s, sleeps, inp, logs


def test_host_down_then_recovers(monkeypatch):
    s, sleeps, inp, logs = _run(monkeypatch, recover=True)
    assert 120 in sleeps
    assert all(r.ok for r in inp.ecos.values()) and all(r.ok for r in inp.customs.values())
    assert all(r.ok for r in inp.flows.values())
    assert inp.fetch_warning is None
    assert any("모두 성공" in line for line in logs)


def test_host_down_stays_down_fails_fast_and_warns(monkeypatch):
    s, sleeps, inp, logs = _run(monkeypatch, recover=False)
    n_jobs = len(inp.ecos) + len(inp.customs) + len(inp.flows)
    # 패스마다 호스트 2개 × 3회만 실제 시도(나머지는 즉시 건너뜀). 예전에는 작업마다 3회였다.
    assert s.public_calls == 2 * 3 * 2 < n_jobs * 3
    assert not any(r.ok for r in inp.ecos.values())
    assert inp.fetch_warning and "ECOS" in inp.fetch_warning and "관세청" in inp.fetch_warning
    assert "KEY" not in inp.fetch_warning
    assert "ecos.bok.or.kr" in inp.fetch_warning


def test_explorer_rebuild_retries(monkeypatch):
    """site_only(render --explorer)도 같은 재시도를 거친다(12-24 재배포 때 관세청만 빠진 사례)."""
    s = Flaky(recover=True)
    sleeps = []

    def sleep(x):
        sleeps.append(x)
        if x >= 60:
            s.waited = True

    monkeypatch.setattr(Http, "session", s)
    monkeypatch.setattr(Http, "sleep", staticmethod(sleep))
    monkeypatch.setenv("KRAW_RETRY_WAIT", "90")
    for k in ("ECOS_API_KEY", "DATA_GO_KR_KEY"):
        monkeypatch.setenv(k, "KEY")
    series, sectors, _ = main.load_cfg()
    from kraw import compute

    inp = compute.Inputs(series, sectors, TODAY, "2026-W49")
    failed = main.retry_public(inp, main.fetch_public(inp, log=lambda *_: None), log=lambda *_: None)
    assert not failed and 90 in sleeps and all(r.ok for r in inp.customs.values())
