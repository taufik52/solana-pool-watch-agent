"""Research briefing rendering: Markdown + JSON for each scan run."""

from __future__ import annotations

from datetime import datetime, timezone

ATTRIBUTION = "Data: CoinGecko API"


def build_briefing(
    scored_pools: list[dict],
    alerts: list[dict],
    wallet_address: str | None = None,
    holdings: list[dict] | None = None,
    flagged_holdings: list[dict] | None = None,
    wallet_error: str | None = None,
    enrichment_enabled: bool = False,
    pages_scanned: int = 1,
    page_errors: list[dict] | None = None,
) -> dict:
    summary = {
        "total_pools": len(scored_pools),
        "pass": sum(1 for p in scored_pools if p["verdict"] == "PASS"),
        "watch": sum(1 for p in scored_pools if p["verdict"] == "WATCH"),
        "avoid": sum(1 for p in scored_pools if p["verdict"] == "AVOID"),
        "alerts": len(alerts),
    }
    page_errors = list(page_errors or [])
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "pages_scanned": pages_scanned,
        "pages_succeeded": pages_scanned - len({e["page"] for e in page_errors}),
        "enrichment_enabled": enrichment_enabled,
        "summary": summary,
        "alerts": alerts,
        "pools": scored_pools,
        # Data notes: one entry per page that failed to load even after
        # retries (e.g. persistent keyless 401 on page 2). The briefing is
        # still written from the pages that succeeded — see run.py.
        "data_notes": page_errors,
        "wallet_watch": {
            "address": wallet_address,
            "holdings": holdings or [],
            "flagged_holdings": flagged_holdings or [],
            "error": wallet_error,
        } if wallet_address else None,
        "attribution": ATTRIBUTION,
    }


def render_markdown(briefing: dict) -> str:
    s = briefing["summary"]
    lines = [
        f"# Solana Pool Watch — Research Briefing",
        "",
        f"Generated: {briefing['generated_at']} (UTC) | Pages scanned: {briefing['pages_scanned']}",
        f"Enrichment (Tier B): {'enabled' if briefing['enrichment_enabled'] else 'disabled — no COINGECKO_API_KEY set; token info / top-holder checks skipped.'}",
        "",
        "## Data notes",
        "",
    ]
    notes = briefing.get("data_notes") or []
    if notes:
        for n in notes:
            lines.append(f"- Page {n['page']} failed to load: {n['error']}")
        lines.append("")
        lines.append(
            "This briefing covers only the pages that loaded successfully; "
            "re-run the scan to pick up the missing pages."
        )
    else:
        lines.append("All requested pages loaded successfully.")
    lines += [
        "",
        "## Summary",
        "",
        f"- Total pools reviewed: **{s['total_pools']}**",
        f"- PASS: **{s['pass']}** | WATCH: **{s['watch']}** | AVOID: **{s['avoid']}**",
        f"- Alerts: **{s['alerts']}**",
        "",
        "## Alerts",
        "",
    ]
    if briefing["alerts"]:
        for a in briefing["alerts"]:
            lines.append(f"- **[{a['type']}]** {a['name']} (`{a['pool_address']}`): {a['detail']} — [GeckoTerminal]({a['geckoterminal_url']})")
    else:
        lines.append("No changes detected since the previous run.")
    lines += ["", "## Pools", ""]
    for p in briefing["pools"]:
        lines += [
            f"### {p['name']} — {p['verdict']} ({p['score']}/100)",
            "",
            f"- Pool: `{p['pool_address']}`",
            f"- Liquidity: ${p['liquidity_usd']:,.0f} | Volume 24h: ${p['volume_24h_usd']:,.0f} | "
            f"Tx 24h: {p['transactions_24h']} ({p['buys_24h']} buys / {p['sells_24h']} sells)",
            f"- Price change 24h: {p['price_change_24h_pct']:.1f}% | FDV: ${p['fdv_usd']:,.0f} | "
            f"FDV/liquidity: {p['fdv_liquidity_ratio']} | Pool age: {p['pool_age_hours']:.1f}h",
            f"- [GeckoTerminal]({p['geckoterminal_url']})",
            "- Reasons:",
        ]
        for r in p["reasons"]:
            lines.append(f"  - {r}")
        lines.append("")
    ww = briefing.get("wallet_watch")
    lines += ["## Wallet Watch (read-only)", ""]
    if ww is None:
        lines.append("No wallet provided. Pass `--wallet <address>` or set `WATCH_WALLET` to watch holdings.")
    elif ww.get("error"):
        lines.append(f"Wallet `{ww['address']}` could not be read: {ww['error']}")
    else:
        lines.append(f"Wallet `{ww['address']}` holds {len(ww['holdings'])} token(s) with non-zero balance.")
        if ww["flagged_holdings"]:
            lines.append("")
            lines.append("**Warning — holdings in flagged pools:**")
            for f in ww["flagged_holdings"]:
                lines.append(
                    f"- {f['pool_name']} — {f['verdict']} ({f['score']}/100), "
                    f"holding {f['amount']} of `{f['mint']}` — [GeckoTerminal]({f['geckoterminal_url']})"
                )
        else:
            lines.append("No held tokens are in pools flagged AVOID or WATCH this run.")
    lines += ["", "---", "", f"*{briefing['attribution']} | Paper-only research — not financial advice.*", ""]
    return "\n".join(lines)
