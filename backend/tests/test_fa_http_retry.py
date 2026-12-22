"""Retry policy for provider 429 answers (KNOWN_ISSUES PROD-02, 2026-12-20).

Open-Meteo's free tier answered production with HTTP 429, ``Retry-After: 55074`` and "Daily API request
limit exceeded". The helper retried it twice more, spending two more calls of an exhausted quota and about
3 s of the user's time. The responses below are hand-written doubles, not recorded provider data.
"""

import pytest

from app.fieldanalysis.providers import http
from app.fieldanalysis.providers.http import ProviderError, get_json


class FakeResponse:
    def __init__(self, status, headers=None, body=b"{}"):
        self.status_code = status
        self.headers = headers or {}
        self._body = body

        class Raw:
            def __init__(self, b):
                self.b = b

            def read(self, n, decode_content=True):
                return self.b[:n]

        self.raw = Raw(body)


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def request(self, *a, **k):
        self.calls += 1
        return self.responses.pop(0)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(http.time, "sleep", lambda s: None)


ALLOWED = frozenset({"api.example.org"})
URL = "https://api.example.org/v1"


def test_daily_quota_429_is_not_retried():
    s = FakeSession([FakeResponse(429, {"Retry-After": "55074"})] * 3)
    with pytest.raises(ProviderError) as e:
        get_json(URL, provider="p", allowed=ALLOWED, session=s)
    assert e.value.code == "rate_limited"
    assert s.calls == 1


def test_short_429_is_still_retried_and_can_succeed():
    s = FakeSession([FakeResponse(429, {"Retry-After": "1"}), FakeResponse(200, body=b'{"ok": true}')])
    assert get_json(URL, provider="p", allowed=ALLOWED, session=s) == {"ok": True}
    assert s.calls == 2


def test_429_without_retry_after_keeps_the_bounded_retries():
    s = FakeSession([FakeResponse(429)] * 3)
    with pytest.raises(ProviderError) as e:
        get_json(URL, provider="p", allowed=ALLOWED, session=s, retries=2)
    assert e.value.code == "rate_limited"
    assert s.calls == 3


@pytest.mark.parametrize("value", ["Wed, 21 Oct 2026 07:28:00 GMT", "soon", ""])
def test_non_numeric_retry_after_is_treated_as_absent(value):
    s = FakeSession([FakeResponse(429, {"Retry-After": value})] * 3)
    with pytest.raises(ProviderError):
        get_json(URL, provider="p", allowed=ALLOWED, session=s, retries=2)
    assert s.calls == 3


def test_short_retry_after_is_honoured_before_retrying(monkeypatch):
    """Review R2 (fresh-thread review of 4adfe44): a Retry-After of 8 s was retried after 1 s."""
    slept = []
    monkeypatch.setattr(http.time, "sleep", lambda s: slept.append(s))
    s = FakeSession([FakeResponse(429, {"Retry-After": "8"}), FakeResponse(200, body=b'{"ok": true}')])
    assert get_json(URL, provider="p", allowed=ALLOWED, session=s) == {"ok": True}
    assert slept == [8.0]


def test_backoff_still_used_when_longer_than_retry_after(monkeypatch):
    slept = []
    monkeypatch.setattr(http.time, "sleep", lambda s: slept.append(s))
    s = FakeSession([FakeResponse(429, {"Retry-After": "0"}), FakeResponse(429, {"Retry-After": "1"}), FakeResponse(200)])
    get_json(URL, provider="p", allowed=ALLOWED, session=s)
    assert slept == [1.0, 2.0]


def test_nan_retry_after_falls_back_to_backoff(monkeypatch):
    slept = []
    monkeypatch.setattr(http.time, "sleep", lambda s: slept.append(s))
    s = FakeSession([FakeResponse(429, {"Retry-After": "nan"}), FakeResponse(200)])
    get_json(URL, provider="p", allowed=ALLOWED, session=s)
    assert slept == [1.0]


def test_redirect_to_another_host_is_refused():
    """Review of PR #29 (F2): requests followed redirects to any host, so ALLOWED_HOSTS held only for the
    first URL. A 302 from an allowed host to another host must be refused before it is requested."""
    s = FakeSession([FakeResponse(302, {"Location": "https://evil.example.net/x.json"}), FakeResponse(200, body=b'{"ok": 1}')])
    with pytest.raises(ProviderError) as e:
        get_json(URL, provider="p", allowed=ALLOWED, session=s)
    assert e.value.code == "untrusted_host" and s.calls == 1


def test_redirect_within_allowed_hosts_is_followed():
    allowed = frozenset({"api.example.org", "cdn.example.org"})
    s = FakeSession([FakeResponse(302, {"Location": "https://cdn.example.org/a.json?sig=1"}), FakeResponse(200, body=b'{"ok": 1}')])
    assert get_json(URL, provider="p", allowed=allowed, session=s) == {"ok": 1} and s.calls == 2


def test_redirect_loop_is_bounded():
    s = FakeSession([FakeResponse(302, {"Location": "/again"})] * 10)
    with pytest.raises(ProviderError) as e:
        get_json(URL, provider="p", allowed=ALLOWED, session=s, retries=0)
    assert e.value.code == "bad_response" and s.calls == http.MAX_REDIRECTS + 1
