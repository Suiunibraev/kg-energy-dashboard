"""Small bounded HTTP helper shared by provider clients."""

from __future__ import annotations

import time
from urllib.parse import urlparse

import requests

USER_AGENT = "DALA-field-analysis/0.1 (+https://github.com/Suiunibraev/kg-energy-dashboard)"
# A 429 whose Retry-After is longer than this is a quota (Open-Meteo's daily limit answers with hours),
# not a burst limit, so retrying it only spends more calls and adds latency (KNOWN_ISSUES PROD-02).
MAX_RETRY_AFTER_S = 10.0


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


def get_json(
    url: str, *, provider: str, allowed: frozenset[str], params: dict | None = None, timeout: float = 15.0,
    retries: int = 2, max_bytes: int = 5_000_000, method: str = "GET", json_body: dict | None = None,
    session: requests.Session | None = None,
) -> dict:
    """GET/POST JSON with a connect/read timeout, bounded retries with backoff on 429/5xx and
    network errors, and a response size cap. Exceptions never include the query string."""
    check_host(url, allowed, provider)
    s = session or requests
    delay = 1.0
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            r = s.request(method, url, params=params, json=json_body, timeout=(5.0, timeout),
                          headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, stream=True)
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

            return json.loads(body)
        except ProviderError:
            raise
        except (requests.Timeout, requests.ConnectionError) as e:  # network
            last = e
            if attempt < retries:
                time.sleep(delay)
                delay *= 2
                continue
            raise ProviderError(provider, "unreachable", type(e).__name__) from None
        except ValueError:
            raise ProviderError(provider, "bad_response", "response is not JSON") from None
    raise ProviderError(provider, "unreachable", type(last).__name__ if last else "unknown")
