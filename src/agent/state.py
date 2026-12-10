"""Persistent watch state (state.json) and cross-run change detection.

State maps pool address -> {verdict, score, liquidity_usd, first_seen, last_seen}.
Alerts are raised when, between runs:
  * a pool's verdict changes, or
  * a pool's liquidity drops by more than 50% since the previous run.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

LIQUIDITY_DROP_ALERT = 0.50  # 50% drop


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_state(path: str) -> dict:
    if not os.path.exists(path):
        return {"pools": {}, "updated_at": None}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or "pools" not in data:
            return {"pools": {}, "updated_at": None}
        return data
    except (json.JSONDecodeError, OSError):
        return {"pools": {}, "updated_at": None}


def save_state(path: str, state: dict) -> None:
    state["updated_at"] = _now_iso()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)
    os.replace(tmp, path)


def update_state(state: dict, scored_pools: list[dict]) -> dict:
    """Merge freshly scored pools into state, keeping first_seen."""
    now = _now_iso()
    pools = state.setdefault("pools", {})
    for p in scored_pools:
        addr = p["pool_address"]
        prev = pools.get(addr, {})
        pools[addr] = {
            "verdict": p["verdict"],
            "score": p["score"],
            "liquidity_usd": p["liquidity_usd"],
            "first_seen": prev.get("first_seen", now),
            "last_seen": now,
        }
    return state


def detect_alerts(previous: dict, scored_pools: list[dict]) -> list[dict]:
    """Compare the new run against the previous state and return alerts."""
    alerts: list[dict] = []
    prev_pools = (previous or {}).get("pools", {}) or {}
    for p in scored_pools:
        prev = prev_pools.get(p["pool_address"])
        if not prev:
            continue  # first sighting is not an alert
        if prev.get("verdict") != p["verdict"]:
            alerts.append({
                "type": "verdict_change",
                "pool_address": p["pool_address"],
                "name": p["name"],
                "detail": f"Verdict changed {prev.get('verdict')} -> {p['verdict']} "
                          f"(score {prev.get('score')} -> {p['score']}).",
                "geckoterminal_url": p["geckoterminal_url"],
            })
        prev_liq = prev.get("liquidity_usd") or 0
        new_liq = p["liquidity_usd"] or 0
        if prev_liq > 0 and new_liq < prev_liq * (1 - LIQUIDITY_DROP_ALERT):
            drop_pct = (1 - new_liq / prev_liq) * 100
            alerts.append({
                "type": "liquidity_drop",
                "pool_address": p["pool_address"],
                "name": p["name"],
                "detail": f"Liquidity fell {drop_pct:.1f}% "
                          f"(${prev_liq:,.0f} -> ${new_liq:,.0f}) since last run.",
                "geckoterminal_url": p["geckoterminal_url"],
            })
    return alerts
