"""CLI entry point: python3 -m agent.run scan | dashboard

  scan      — fetch new Solana pools, score them, write a briefing, update state
  dashboard — regenerate dashboard/index.html from the latest briefing

Run from the project root. Paper-only: reads public data, never signs or trades.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone

from agent import briefing as briefing_mod
from agent import coingecko, dashboard as dashboard_mod
from agent import scoring, state as state_mod
from agent import wallet as wallet_mod


def _project_root() -> str:
    return os.path.abspath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", ".."))


def cmd_scan(args: argparse.Namespace) -> int:
    root = _project_root()
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    state_path = os.path.join(root, "state.json")
    rules = scoring.load_rules()

    # --- Discovery --------------------------------------------------------
    # A page that still fails after retries is recorded and skipped — the
    # scan keeps the pages that did load instead of aborting with nothing
    # (keyless new_pools 401s persistently on some pages, observed 10 Dec
    # 2026). Only a scan with zero successful pages aborts.
    all_pools: list[dict] = []
    page_errors: list[dict] = []
    for page in range(1, args.pages + 1):
        try:
            page_pools = coingecko.fetch_new_pools(page=page)
        except coingecko.CoinGeckoError as exc:
            page_errors.append({"page": page, "error": str(exc)})
            print(f"Warning: page {page} failed after retries: {exc}", file=sys.stderr)
            continue
        print(f"Page {page}: {len(page_pools)} new pools.")
        all_pools.extend(page_pools)
    if not all_pools:
        if page_errors:
            for err in page_errors:
                print(f"ERROR: page {err['page']}: {err['error']}", file=sys.stderr)
            print("Scan aborted: no pages loaded, no briefing written. "
                  "Check connectivity / rate limits and retry.", file=sys.stderr)
            return 1
        print("No pools returned by the CoinGecko API for these pages.")
        return 0
    if page_errors:
        failed = ", ".join(str(e["page"]) for e in page_errors)
        print(f"Warning: {len(page_errors)} page(s) failed ({failed}); "
              f"briefing covers the {len(all_pools)} pools from the pages that loaded.")

    # --- Enrichment (Tier B, only with a key and --enrich) ----------------
    enrichment_enabled = bool(args.enrich and coingecko.has_api_key())
    if args.enrich and not coingecko.has_api_key():
        print("Note: --enrich requested but COINGECKO_API_KEY is not set; enrichment skipped.")

    # --- Scoring ----------------------------------------------------------
    previous_state = state_mod.load_state(state_path)
    scored: list[dict] = []
    for pool in all_pools:
        enrichment = None
        if enrichment_enabled:
            mint = scoring.base_token_mint(pool)
            if mint:
                try:
                    info = coingecko.fetch_token_info(mint)
                    holders = coingecko.fetch_top_holders(mint)
                    enrichment = {"info": info, "top_holders": holders}
                except coingecko.CoinGeckoError as exc:
                    print(f"Warning: enrichment failed for {mint}: {exc}")
        scored.append(scoring.score_pool(pool, rules, enrichment))

    alerts = state_mod.detect_alerts(previous_state, scored)

    # --- Wallet watch (read-only) -----------------------------------------
    wallet_address = args.wallet or os.environ.get("WATCH_WALLET", "").strip() or None
    holdings: list[dict] = []
    flagged: list[dict] = []
    wallet_error: str | None = None
    if wallet_address:
        try:
            holdings = wallet_mod.fetch_holdings(wallet_address)
            flagged = wallet_mod.map_holdings_to_flagged_pools(holdings, scored)
            if flagged:
                print(f"WARNING: wallet holds {len(flagged)} token(s) in flagged pools.")
        except wallet_mod.WalletError as exc:
            wallet_error = str(exc)
            print(f"Warning: wallet watch failed: {exc}")

    # --- Briefing + state --------------------------------------------------
    briefing = briefing_mod.build_briefing(
        scored, alerts,
        wallet_address=wallet_address, holdings=holdings,
        flagged_holdings=flagged, wallet_error=wallet_error,
        enrichment_enabled=enrichment_enabled, pages_scanned=args.pages,
        page_errors=page_errors,
    )
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d-%H%M")
    base = os.path.join(out_dir, f"brief-{stamp}")
    with open(base + ".json", "w", encoding="utf-8") as fh:
        json.dump(briefing, fh, indent=2)
    with open(base + ".md", "w", encoding="utf-8") as fh:
        fh.write(briefing_mod.render_markdown(briefing))

    state_mod.update_state(previous_state, scored)
    state_mod.save_state(state_path, previous_state)

    s = briefing["summary"]
    print(f"Done: {s['total_pools']} pools — PASS {s['pass']}, WATCH {s['watch']}, "
          f"AVOID {s['avoid']}, alerts {s['alerts']}.")
    print(f"Briefing written: {base}.md and {base}.json")
    return 0


def cmd_dashboard(args: argparse.Namespace) -> int:
    root = _project_root()
    briefings_dir = os.path.abspath(args.briefings)
    latest = dashboard_mod.latest_briefing_path(briefings_dir)
    if not latest:
        print(f"ERROR: no briefing found in {briefings_dir}. Run a scan first.", file=sys.stderr)
        return 1
    briefing = dashboard_mod.load_briefing(latest)
    state = state_mod.load_state(os.path.join(root, "state.json"))
    html = dashboard_mod.render_dashboard(briefing, state)
    out_dir = os.path.abspath(args.out)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "index.html")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)
    print(f"Dashboard written: {out_path} (from {os.path.basename(latest)})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="agent.run",
        description="Solana Pool Watch Agent — paper-only CoinGecko research agent.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Fetch new pools, score them, write a briefing.")
    p_scan.add_argument("--pages", type=int, default=2, help="Pages of new pools to fetch (default 2).")
    p_scan.add_argument("--out", default="briefings", help="Briefing output directory (default briefings).")
    p_scan.add_argument("--wallet", default=None, help="Solana wallet address to watch (read-only).")
    p_scan.add_argument("--enrich", action="store_true", help="Enable Tier B enrichment (needs COINGECKO_API_KEY).")
    p_scan.set_defaults(func=cmd_scan)

    p_dash = sub.add_parser("dashboard", help="Regenerate the static dashboard from the latest briefing.")
    p_dash.add_argument("--briefings", default="briefings", help="Briefing directory (default briefings).")
    p_dash.add_argument("--out", default="dashboard", help="Dashboard output directory (default dashboard).")
    p_dash.set_defaults(func=cmd_dashboard)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
