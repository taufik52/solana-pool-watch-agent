"""Solana Pool Watch Agent — CoinGecko onchain data client (keyless Tier A,
optional Tier B enrichment with COINGECKO_API_KEY).

Stdlib only. No wallet, signing, or trading of any kind.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

BASE_URL = "https://api.coingecko.com/api/v3"
USER_AGENT = "SolanaPoolWatchAgent/1.0 (hackathon research tool; paper-only)"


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
    except (TimeoutError, json.JSONDecodeError) as exc:
        raise CoinGeckoError(f"CoinGecko returned an unreadable response: {exc}") from exc


def fetch_new_pools(page: int = 1, retries: int = 1) -> list[dict]:
    """Fetch one page of the newest Solana pools.

    GET /onchain/networks/solana/new_pools?page=N
    Returns the raw list of pool objects (JSON:API `data` array).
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
            if "rate limit" in str(exc).lower() and attempt < retries:
                time.sleep(15)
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
