"""Risk scoring for Solana pools, driven by config/rules.json.

Verdicts:
  PASS  — score >= pass threshold (default 70)
  WATCH — score in [watch threshold, pass threshold)
  AVOID — score below watch threshold, or any hard fail

Hard fails (always AVOID, regardless of score):
  * liquidity < $1,000
  * 24h volume == 0 while the pool is older than 1 hour
  * 24h price change <= -90%
  * FDV / liquidity ratio > 100
  * (with enrichment) mint authority or freeze authority still active
"""

from __future__ import annotations

import json
import math
import os
from datetime import datetime, timezone

DEFAULT_RULES_PATH = os.path.join(
    os.path.dirname(os.path.realpath(__file__)), "..", "..", "config", "rules.json"
)


def load_rules(path: str | None = None) -> dict:
    path = path or os.path.abspath(DEFAULT_RULES_PATH)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _num(value, default: float = 0.0) -> float:
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def pool_address(pool: dict) -> str:
    attrs = pool.get("attributes", {}) or {}
    return attrs.get("address") or pool.get("id", "")


def base_token_mint(pool: dict) -> str:
    """Base token mint from the JSON:API relationship (id is 'solana_<mint>')."""
    rel = (pool.get("relationships", {}) or {}).get("base_token", {}) or {}
    data = rel.get("data", {}) or {}
    token_id = data.get("id", "")
    return token_id.replace("solana_", "", 1) if token_id.startswith("solana_") else token_id


def pool_age_hours(pool: dict, now: datetime | None = None) -> float:
    created = (pool.get("attributes", {}) or {}).get("pool_created_at")
    if not created:
        return 0.0
    try:
        created_dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    now = now or datetime.now(timezone.utc)
    return max(0.0, (now - created_dt).total_seconds() / 3600.0)


def geckoterminal_url(pool_addr: str) -> str:
    return f"https://www.geckoterminal.com/solana/pools/{pool_addr}"


def _tier_points(value: float, tiers: list[dict]) -> int:
    for tier in tiers:
        if value >= _num(tier.get("min_usd"), 0):
            return int(tier.get("points", 0))
    return 0


def score_pool(pool: dict, rules: dict, enrichment: dict | None = None) -> dict:
    """Score one pool. Returns score, verdict, reasons, and extracted metrics."""
    attrs = pool.get("attributes", {}) or {}
    tx_h24 = ((attrs.get("transactions", {}) or {}).get("h24", {}) or {})
    vol_h24 = _num((attrs.get("volume_usd", {}) or {}).get("h24"))
    liq = _num(attrs.get("reserve_in_usd"))
    fdv = _num(attrs.get("fdv_usd"))
    price_change_24h = _num(
        ((attrs.get("price_change_percentage", {}) or {}).get("h24"))
    )
    buys = int(_num(tx_h24.get("buys")))
    sells = int(_num(tx_h24.get("sells")))
    tx_count = buys + sells
    age_hours = pool_age_hours(pool)
    fdv_liq_ratio = (fdv / liq) if liq > 0 else math.inf

    cfg = rules.get("scoring", {})
    hard = rules.get("hard_fails", {})
    thresholds = rules.get("verdict_thresholds", {"pass": 70, "watch": 40})

    score = 0
    reasons: list[str] = []
    hard_fail = False

    # --- Hard fails -------------------------------------------------------
    if liq < _num(hard.get("min_liquidity_usd"), 1000):
        hard_fail = True
        reasons.append(f"HARD FAIL: liquidity ${liq:,.0f} below ${hard.get('min_liquidity_usd', 1000):,.0f} minimum.")
    if vol_h24 == 0 and age_hours > _num(hard.get("zero_volume_max_age_hours"), 1):
        hard_fail = True
        reasons.append(
            f"HARD FAIL: zero 24h volume despite pool age {age_hours:.1f}h "
            f"(>{hard.get('zero_volume_max_age_hours', 1)}h)."
        )
    if price_change_24h <= _num(hard.get("max_price_drop_pct_24h"), -90):
        hard_fail = True
        reasons.append(f"HARD FAIL: price down {price_change_24h:.1f}% in 24h (limit -90%).")
    if fdv_liq_ratio > _num(hard.get("max_fdv_liquidity_ratio"), 100):
        hard_fail = True
        reasons.append(
            f"HARD FAIL: FDV/liquidity ratio {fdv_liq_ratio:,.1f} exceeds "
            f"{hard.get('max_fdv_liquidity_ratio', 100)}."
        )

    # --- Liquidity --------------------------------------------------------
    pts = _tier_points(liq, cfg.get("liquidity_tiers", []))
    score += pts
    reasons.append(f"Liquidity ${liq:,.0f} -> +{pts}.")

    # --- Volume 24h -------------------------------------------------------
    pts = _tier_points(vol_h24, cfg.get("volume24h_tiers", []))
    score += pts
    reasons.append(f"Volume 24h ${vol_h24:,.0f} -> +{pts}.")

    # --- Buy/sell balance -------------------------------------------------
    bsb = cfg.get("buy_sell_balance", {})
    if tx_count > 0:
        buy_share = buys / tx_count
        if bsb.get("balanced_min", 0.4) <= buy_share <= bsb.get("balanced_max", 0.6):
            pts = int(bsb.get("balanced_points", 10))
            score += pts
            reasons.append(f"Buy/sell balanced ({buys} buys / {sells} sells) -> +{pts}.")
        elif bsb.get("loose_min", 0.3) <= buy_share <= bsb.get("loose_max", 0.7):
            pts = int(bsb.get("loose_points", 5))
            score += pts
            reasons.append(f"Buy/sell roughly balanced ({buys}/{sells}) -> +{pts}.")
        elif buy_share <= bsb.get("sell_dominated_max_buy_share", 0.2):
            pts = int(bsb.get("sell_dominated_penalty", -10))
            score += pts
            reasons.append(f"Sell-dominated flow ({buys} buys vs {sells} sells) -> {pts}.")
        else:
            reasons.append(f"Buy/sell skewed ({buys} buys / {sells} sells) -> +0.")
    else:
        reasons.append("No 24h transactions recorded -> +0.")

    # --- Price change 24h -------------------------------------------------
    pc = cfg.get("price_change_24h", {})
    if price_change_24h <= _num(pc.get("strong_drop_pct"), -50):
        pts = int(pc.get("strong_drop_penalty", -15))
        score += pts
        reasons.append(f"Price down {price_change_24h:.1f}% in 24h -> {pts}.")
    elif price_change_24h <= _num(pc.get("moderate_drop_pct"), -20):
        pts = int(pc.get("moderate_drop_penalty", -7))
        score += pts
        reasons.append(f"Price down {price_change_24h:.1f}% in 24h -> {pts}.")
    elif price_change_24h < 0:
        pts = int(pc.get("slight_dip_penalty", -2))
        score += pts
        reasons.append(f"Price down {price_change_24h:.1f}% in 24h (slight dip) -> {pts}.")
    elif _num(pc.get("healthy_gain_min_pct"), 0) <= price_change_24h <= _num(pc.get("healthy_gain_max_pct"), 500):
        pts = int(pc.get("healthy_gain_points", 5))
        score += pts
        reasons.append(f"Price change {price_change_24h:.1f}% in 24h within healthy range -> +{pts}.")
    elif price_change_24h > _num(pc.get("extreme_gain_pct"), 1000):
        pts = int(pc.get("extreme_gain_penalty", -10))
        score += pts
        reasons.append(f"Extreme 24h gain {price_change_24h:.1f}% (possible pump) -> {pts}.")

    # --- FDV / liquidity ratio --------------------------------------------
    fr = cfg.get("fdv_liquidity_ratio", {})
    if fdv_liq_ratio <= _num(fr.get("healthy_max"), 10):
        pts = int(fr.get("healthy_points", 5))
        score += pts
        reasons.append(f"FDV/liquidity {fdv_liq_ratio:.1f} healthy -> +{pts}.")
    elif fdv_liq_ratio <= _num(fr.get("elevated_max"), 50):
        pts = int(fr.get("elevated_penalty", -5))
        score += pts
        reasons.append(f"FDV/liquidity {fdv_liq_ratio:.1f} elevated -> {pts}.")

    # --- Transaction activity ---------------------------------------------
    ta = cfg.get("transaction_activity", {})
    if tx_count >= int(ta.get("min_tx_24h_for_points", 50)):
        pts = int(ta.get("points", 5))
        score += pts
        reasons.append(f"{tx_count} transactions in 24h -> +{pts}.")
    elif tx_count >= int(ta.get("min_tx_24h_for_half_points", 10)):
        pts = int(ta.get("half_points", 2))
        score += pts
        reasons.append(f"{tx_count} transactions in 24h -> +{pts}.")

    # --- Turnover (volume / liquidity): early traction signal --------------
    # For pools only minutes old, absolute volume is tiny; turnover shows
    # whether anyone is actually trading against the available liquidity.
    to = cfg.get("turnover", {})
    turnover = (vol_h24 / liq) if liq > 0 else 0.0
    if turnover >= _num(to.get("high_min"), 0.5):
        pts = int(to.get("high_points", 8))
        score += pts
        reasons.append(f"Turnover (volume/liquidity) {turnover:.2f} shows active trading -> +{pts}.")
    elif turnover >= _num(to.get("moderate_min"), 0.2):
        pts = int(to.get("moderate_points", 4))
        score += pts
        reasons.append(f"Turnover (volume/liquidity) {turnover:.2f} -> +{pts}.")

    # --- Tier B enrichment -------------------------------------------------
    enrich_cfg = rules.get("enrichment", {})
    if enrichment:
        info = (enrichment.get("info", {}) or {}).get("data", {}) or {}
        info_attrs = info.get("attributes", {}) or {}
        if info_attrs.get("mint_authority") or info_attrs.get("freeze_authority"):
            hard_fail = True
            reasons.append(
                "HARD FAIL: mint authority or freeze authority still active "
                "(token supply can be changed or frozen)."
            )
        gt_score = _num(info_attrs.get("gt_score"), 0)
        if gt_score and gt_score < _num(enrich_cfg.get("min_gt_score"), 30):
            pts = int(enrich_cfg.get("low_gt_score_penalty", -10))
            score += pts
            reasons.append(f"GeckoTerminal score {gt_score} below 30 -> {pts}.")
        holders = _num(info_attrs.get("holders_count"), 0)
        if holders and holders < _num(enrich_cfg.get("min_holders"), 10):
            pts = int(enrich_cfg.get("low_holders_penalty", -5))
            score += pts
            reasons.append(f"Only {holders:.0f} holders -> {pts}.")
        top = enrichment.get("top_holders", {}) or {}
        top_data = top.get("data", []) or []
        if top_data:
            top10_share = sum(_num(h.get("attributes", {}).get("percentage")) for h in top_data[:10])
            if top10_share >= _num(enrich_cfg.get("top10_concentration_hard"), 0.8):
                pts = int(enrich_cfg.get("top10_concentration_hard_penalty", -30))
                score += pts
                reasons.append(f"Top 10 holders own {top10_share:.1%} of supply -> {pts}.")
            elif top10_share >= _num(enrich_cfg.get("top10_concentration_warn"), 0.5):
                pts = int(enrich_cfg.get("top10_concentration_warn_penalty", -20))
                score += pts
                reasons.append(f"Top 10 holders own {top10_share:.1%} of supply -> {pts}.")

    score = max(0, min(100, score))
    if hard_fail:
        verdict = "AVOID"
    elif score >= int(thresholds.get("pass", 70)):
        verdict = "PASS"
    elif score >= int(thresholds.get("watch", 40)):
        verdict = "WATCH"
    else:
        verdict = "AVOID"

    return {
        "pool_address": pool_address(pool),
        "name": attrs.get("name", "unknown"),
        "base_token_mint": base_token_mint(pool),
        "score": score,
        "verdict": verdict,
        "hard_fail": hard_fail,
        "reasons": reasons,
        "liquidity_usd": liq,
        "volume_24h_usd": vol_h24,
        "transactions_24h": tx_count,
        "buys_24h": buys,
        "sells_24h": sells,
        "price_change_24h_pct": price_change_24h,
        "fdv_usd": fdv,
        "fdv_liquidity_ratio": None if math.isinf(fdv_liq_ratio) else round(fdv_liq_ratio, 2),
        "pool_age_hours": round(age_hours, 2),
        "geckoterminal_url": geckoterminal_url(pool_address(pool)),
    }
