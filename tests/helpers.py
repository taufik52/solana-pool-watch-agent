"""Shared mock pool factory for tests (no network)."""

from datetime import datetime, timedelta, timezone


def make_pool(
    address="POOLADDR111111111111111111111111111111111",
    name="SOL / MOCK",
    mint="MINT111111111111111111111111111111111111111",
    liquidity=200000.0,
    volume_24h=100000.0,
    buys=120,
    sells=110,
    price_change_24h=5.0,
    fdv=400000.0,
    age_hours=5.0,
):
    created = (datetime.now(timezone.utc) - timedelta(hours=age_hours)).isoformat().replace("+00:00", "Z")
    return {
        "id": f"solana_{address}",
        "type": "pool",
        "attributes": {
            "address": address,
            "name": name,
            "pool_created_at": created,
            "reserve_in_usd": liquidity,
            "fdv_usd": fdv,
            "volume_usd": {"h24": volume_24h, "h6": 1000, "h1": 100},
            "transactions": {"h24": {"buys": buys, "sells": sells, "buyers": buys, "sellers": sells}},
            "price_change_percentage": {"h24": price_change_24h, "h6": 1.0, "h1": 0.5},
        },
        "relationships": {
            "base_token": {"data": {"id": f"solana_{mint}", "type": "token"}},
        },
    }
