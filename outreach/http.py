"""Shared HTTP client for the real API backends.

Centralizes the resilience behaviour every integration needs: sane timeouts,
bounded retries with exponential backoff + jitter, and explicit handling of
``429 Too Many Requests`` (honoring ``Retry-After`` / rate-limit reset headers).
Retries are deterministic-ish: jitter is derived from the attempt number, not a
global RNG, so behaviour is reproducible.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger("outreach.http")

DEFAULT_TIMEOUT = 30  # seconds
MAX_RETRIES = 4
RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class HttpError(RuntimeError):
    """Non-retryable HTTP failure (4xx other than 429), with response body."""

    def __init__(self, status: int, message: str, body: Any = None):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.body = body


def _retry_after_seconds(resp: requests.Response, attempt: int) -> float:
    """Backoff delay: prefer server hints, else exponential backoff + jitter."""
    header = resp.headers.get("Retry-After") or resp.headers.get("x-sib-ratelimit-reset")
    if header:
        try:
            return min(float(header), 60.0)
        except ValueError:
            pass
    # Exponential backoff with deterministic jitter (no global RNG).
    base = 2 ** attempt
    jitter = (attempt % 3) * 0.25
    return min(base + jitter, 60.0)


def request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json: Any = None,
    params: dict[str, Any] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    session: requests.Session | None = None,
) -> Any:
    """Make an HTTP request and return parsed JSON, retrying transient failures.

    Raises ``HttpError`` on a non-retryable 4xx, or the last exception if every
    retry is exhausted.
    """
    sess = session or requests
    last_exc: Exception | None = None

    for attempt in range(MAX_RETRIES):
        try:
            resp = sess.request(
                method, url, headers=headers, json=json, params=params, timeout=timeout
            )
        except requests.RequestException as exc:  # network/timeout — retry
            last_exc = exc
            delay = _retry_after_seconds_fallback(attempt)
            log.warning("%s %s failed (%s); retry in %.1fs", method, url, exc, delay)
            time.sleep(delay)
            continue

        if resp.status_code in RETRYABLE_STATUS:
            delay = _retry_after_seconds(resp, attempt)
            log.warning(
                "%s %s -> %s; retry %d/%d in %.1fs",
                method, url, resp.status_code, attempt + 1, MAX_RETRIES, delay,
            )
            last_exc = HttpError(resp.status_code, "retryable", _safe_body(resp))
            time.sleep(delay)
            continue

        if resp.status_code >= 400:
            raise HttpError(resp.status_code, resp.reason, _safe_body(resp))

        return _safe_body(resp)

    # Exhausted retries.
    if isinstance(last_exc, Exception):
        raise last_exc
    raise RuntimeError(f"{method} {url} failed after {MAX_RETRIES} attempts")


def _retry_after_seconds_fallback(attempt: int) -> float:
    base = 2 ** attempt
    jitter = (attempt % 3) * 0.25
    return min(base + jitter, 60.0)


def _safe_body(resp: requests.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return resp.text
