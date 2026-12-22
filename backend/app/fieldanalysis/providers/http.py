"""Small bounded HTTP helper shared by provider clients."""

from __future__ import annotations

import time
from urllib.parse import urljoin, urlparse

import requests
import urllib3

USER_AGENT = "DALA-field-analysis/0.1 (+https://github.com/Suiunibraev/kg-energy-dashboard)"
# A 429 whose Retry-After is longer than this is a quota (Open-Meteo's daily limit answers with hours),
# not a burst limit, so retrying it only spends more calls and adds latency (KNOWN_ISSUES PROD-02).
MAX_RETRY_AFTER_S = 10.0
MAX_REDIRECTS = 3
REDIRECT_CODES = (301, 302, 303, 307, 308)


def _reject_constant(name: str):
    """JSON has no NaN or Infinity; Python's parser accepts them unless told otherwise."""
    raise ValueError(f"non-standard JSON constant {name}")


def _finite_float(text: str) -> float:
    """A number too large for a double (e.g. 1e400) would otherwise become infinity."""
    import math

    v = float(text)
    if not math.isfinite(v):
        raise ValueError("non-finite number")
    return v


def _retry_after_s(r) -> float | None:
    """Seconds from a numeric Retry-After header; None when absent or not a number."""
    try:
        return float(r.headers.get("Retry-After"))
    except (TypeError, ValueError):
        return None


class ProviderError(RuntimeError):
    def __init__(self, provider: str, code: str, message: str):
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.code = code


def check_host(url: str, allowed: frozenset[str], provider: str) -> None:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in allowed:
        raise ProviderError(provider, "untrusted_host", f"refusing non-allow-listed URL host {u.hostname!r}")


def _request_checked(s, method: str, url: str, *, allowed: frozenset[str], provider: str, params, json_body, timeout: float):
    """One request whose redirects are followed by hand, each target checked against ``allowed``
    (``requests`` would otherwise follow a redirect to any host)."""
    r = s.request(method, url, params=params, json=json_body, timeout=(5.0, timeout),
                  headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, stream=True, allow_redirects=False)
    for _ in range(MAX_REDIRECTS):
        if r.status_code not in REDIRECT_CODES:
            return r
        loc = r.headers.get("Location")
        if not loc:
            raise ProviderError(provider, "bad_response", "redirect without a location")
        url = urljoin(url, loc)
        check_host(url, allowed, provider)
        if r.status_code in (301, 302, 303):
            method, json_body = "GET", None
        params = None  # the Location already carries any query
        r = s.request(method, url, params=params, json=json_body, timeout=(5.0, timeout),
                      headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, stream=True, allow_redirects=False)
    if r.status_code in REDIRECT_CODES:
        raise ProviderError(provider, "bad_response", "too many redirects")
    return r


def get_json(
    url: str, *, provider: str, allowed: frozenset[str], params: dict | None = None, timeout: float = 15.0,
    retries: int = 2, max_bytes: int = 5_000_000, method: str = "GET", json_body: dict | None = None,
    session: requests.Session | None = None,
) -> dict:
    """GET/POST JSON with a connect/read timeout, bounded retries with backoff on 429/5xx and
    network errors, and a response size cap. Every redirect target must be on ``allowed`` too.
    Exceptions never include the query string."""
    check_host(url, allowed, provider)
    s = session or requests
    delay = 1.0
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = _request_checked(s, method, url, allowed=allowed, provider=provider, params=params,
                                 json_body=json_body, timeout=timeout)
            if r.status_code == 429 and (_retry_after_s(r) or 0.0) > MAX_RETRY_AFTER_S:
                raise ProviderError(provider, "rate_limited", "rate limited")
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                # Honour a short Retry-After (<= MAX_RETRY_AFTER_S, checked above) instead of retrying early.
                ra = _retry_after_s(r) if r.status_code == 429 else None
                time.sleep(max(delay, ra) if ra is not None and ra == ra else delay)
                delay *= 2
                continue
            if r.status_code == 429:
                raise ProviderError(provider, "rate_limited", "rate limited")
            if r.status_code >= 400:
                raise ProviderError(provider, "http_error", f"HTTP {r.status_code}")
            body = r.raw.read(max_bytes + 1, decode_content=True)
            if len(body) > max_bytes:
                raise ProviderError(provider, "too_large", "response exceeds size limit")
            import json

            return json.loads(body, parse_constant=_reject_constant, parse_float=_finite_float)
        except ProviderError:
            raise
        # network; urllib3 errors arise while the streamed body is read (a dropped or stalled download)
        except (requests.Timeout, requests.ConnectionError, urllib3.exceptions.HTTPError) as e:
            last = e
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise ProviderError(provider, "unreachable", type(e).__name__) from None
        except (ValueError, RecursionError):  # RecursionError: absurdly nested JSON
            raise ProviderError(provider, "bad_response", "response is not JSON") from None
    raise ProviderError(provider, "unreachable", type(last).__name__ if last else "unknown")
