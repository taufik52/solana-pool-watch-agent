"""Read-only wallet watch via the Solana public JSON-RPC endpoint.

Reads token holdings with getTokenAccountsByOwner (SPL Token program,
jsonParsed encoding) and maps held mints to pools flagged AVOID/WATCH.
No signing, no transactions, no private keys — read-only by design.
"""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request

SOLANA_RPC_URL = "https://api.mainnet-beta.solana.com"
TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"


class WalletError(Exception):
    """Raised when the wallet holdings cannot be read."""


def fetch_holdings(wallet_address: str, timeout: int = 30) -> list[dict]:
    """Return [{mint, amount, decimals}] for SPL token accounts owned by the wallet."""
    payload = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "getTokenAccountsByOwner",
        "params": [
            wallet_address,
            {"programId": TOKEN_PROGRAM_ID},
            {"encoding": "jsonParsed"},
        ],
    }
    req = urllib.request.Request(
        SOLANA_RPC_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise WalletError(f"Solana RPC HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')[:300]}") from exc
    except (urllib.error.URLError, http.client.HTTPException) as exc:
        # NB: http.client.RemoteDisconnected (and other HTTPException subclasses)
        # escape urllib unwrapped — without this the scan dies with a bare
        # traceback instead of the graceful WalletError path in run.py.
        raise WalletError(f"Network error reaching Solana RPC ({exc}).") from exc
    except (json.JSONDecodeError, ValueError) as exc:
        raise WalletError(f"Solana RPC returned an unreadable response: {exc}") from exc
    if body.get("error"):
        raise WalletError(f"Solana RPC error: {body['error']}")
    holdings: list[dict] = []
    for entry in body.get("result", {}).get("value", []) or []:
        info = (((entry.get("account", {}) or {}).get("data", {}) or {}).get("parsed", {}) or {}).get("info", {}) or {}
        token_amount = info.get("tokenAmount", {}) or {}
        amount = float(token_amount.get("uiAmount") or 0)
        if amount <= 0:
            continue
        holdings.append({
            "mint": info.get("mint", ""),
            "amount": amount,
            "decimals": token_amount.get("decimals"),
        })
    return holdings


def map_holdings_to_flagged_pools(holdings: list[dict], scored_pools: list[dict]) -> list[dict]:
    """Flag any held mint whose pool is rated AVOID or WATCH in this run."""
    flagged = []
    pools_by_mint = {p["base_token_mint"]: p for p in scored_pools if p.get("base_token_mint")}
    for h in holdings:
        pool = pools_by_mint.get(h["mint"])
        if pool and pool["verdict"] in ("AVOID", "WATCH"):
            flagged.append({
                "mint": h["mint"],
                "amount": h["amount"],
                "pool_address": pool["pool_address"],
                "pool_name": pool["name"],
                "verdict": pool["verdict"],
                "score": pool["score"],
                "geckoterminal_url": pool["geckoterminal_url"],
                "reasons": pool["reasons"],
            })
    return flagged
