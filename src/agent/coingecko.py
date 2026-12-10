"""Solana Pool Watch Agent — CoinGecko onchain data client (keyless Tier A,
optional Tier B enrichment with COINGECKO_API_KEY).

Stdlib only. No wallet, signing, or trading of any kind.
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request

BASE_URL = "https://api.coingecko.com/api/v3"
USER_AGENT = "SolanaPoolWatchAgent/1.0 (hackathon research tool; paper-only)"

# Retry schedule for transient CoinGecko failures (HTTP 401 / 429 / 5xx /
# network): up to 3 retries, backing off 3s -> 10s -> 30s. HTTP 429 honours
# the server's Retry-After header (parsed out of the error message) when it
# carries a numeric value instead of the next backoff step.
RETRY_DELAYS = (3, 10, 30)
MAX_RETRIES = 3
MAX_RETRY_AFTER = 120  # never sleep longer than this on a single 429 retry


class CoinGeckoError(Exception):
    """Raised when the CoinGecko API cannot be used (network / HTTP / rate limit)."""


def _headers() -> dict:
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if api_key:
        # Demo/public API key header (CoinGecko public API).
        headers["x-cg-demo-api-key"] = api_key
    return headers


def _get_json(url: str, timeout: int = 30) -> dict:
    """GET a URL and parse the JSON body, with clear errors on failure."""
    req = urllib.request.Request(url, headers=_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code == 429:
            retry_after = exc.headers.get("Retry-After", "unknown")
            raise CoinGeckoError(
                f"CoinGecko rate limit (HTTP 429). Retry after {retry_after}s. "
                f"Keyless tier allows roughly 5-15 calls/min. Wait and retry. Body: {body}"
            ) from exc
        if exc.code in (400, 401, 403):
            raise CoinGeckoError(
                f"CoinGecko rejected the request (HTTP {exc.code}). "
                f"Check the endpoint and, if set, COINGECKO_API_KEY. Body: {body}"
            ) from exc
        raise CoinGeckoError(
            f"CoinGecko request failed (HTTP {exc.code}). Body: {body}"
        ) from exc
    except urllib.error.URLError as exc:
        raise CoinGeckoError(
            f"Network error reaching CoinGecko ({exc.reason}). "
            "Check internet connectivity and try again."
        ) from exc
    except http.client.HTTPException as exc:
        # NB: http.client.RemoteDisconnected escapes urllib unwrapped — without
        # this the scan dies with a bare traceback instead of CoinGeckoError.
        raise CoinGeckoError(
            f"Network error reaching CoinGecko ({exc}). "
            "Check internet connectivity and try again."
        ) from exc
    except (TimeoutError, json.JSONDecodeError) as exc:
        raise CoinGeckoError(f"CoinGecko returned an unreadable response: {exc}") from exc


def _retry_delay(exc: CoinGeckoError, attempt: int) -> float | None:
    """Seconds to wait before retrying `exc`, or None if it must not be retried.

    `attempt` is 0-based (0 = first failure). Retryable: HTTP 401 (the
    keyless new_pools endpoint intermittently 401s, then succeeds), HTTP 429
    (rate limit — honours Retry-After when the server sent one), HTTP 5xx
    and network errors. Anything else (bad request, malformed response) is
    permanent and fails immediately.
    """
    msg = str(exc).lower()
    if "unexpected coingecko response" in msg:
        return None
    if "rate limit" in msg:
        match = re.search(r"retry after (\d+)s", msg)
        if match:
            return min(int(match.group(1)), MAX_RETRY_AFTER)
        return RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
    if "http 401" in msg or "http 5" in msg or "network error" in msg:
        return RETRY_DELAYS[min(attempt, len(RETRY_DELAYS) - 1)]
    return None


def fetch_new_pools(page: int = 1, retries: int = MAX_RETRIES) -> list[dict]:
    """Fetch one page of the newest Solana pools.

    GET /onchain/networks/solana/new_pools?page=N
    Returns the raw list of pool objects (JSON:API `data` array).
    Transient failures (401/429/5xx/network) are retried up to `retries`
    times with backoff (see RETRY_DELAYS); a persistent failure raises
    CoinGeckoError so the caller can record the page as failed and keep
    the pages that did succeed.
    """
    url = f"{BASE_URL}/onchain/networks/solana/new_pools?page={page}"
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            payload = _get_json(url)
            data = payload.get("data", [])
            if not isinstance(data, list):
                raise CoinGeckoError("Unexpected CoinGecko response: 'data' is not a list.")
            return data
        except CoinGeckoError as exc:
            last_error = exc
            if attempt < retries:
                delay = _retry_delay(exc, attempt)
                if delay is not None:
                    time.sleep(delay)
                    continue
            raise
    raise CoinGeckoError(str(last_error))  # pragma: no cover - defensive


def fetch_token_info(token_address: str) -> dict:
    """Tier B enrichment: token info (mint/freeze authority, GT score, holders).

    GET /onchain/networks/solana/tokens/{address}/info
    """
    url = f"{BASE_URL}/onchain/networks/solana/tokens/{token_address}/info"
    return _get_json(url)


def fetch_top_holders(token_address: str) -> dict:
    """Tier B enrichment: top token holders.

    GET /onchain/networks/solana/tokens/{address}/top_holders
    """
    url = f"{BASE_URL}/onchain/networks/solana/tokens/{token_address}/top_holders"
    return _get_json(url)


def has_api_key() -> bool:
    return bool(os.environ.get("COINGECKO_API_KEY", "").strip())
