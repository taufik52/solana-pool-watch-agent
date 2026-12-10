# Solana Pool Watch Agent

An autonomous, paper-only research agent that watches newly created Solana pools,
scores their risk, and writes structured research briefings. Built with Python 3.11+
**standard library only — zero third-party dependencies.**

> Paper-only: this agent only reads public data. It never connects a wallet,
> never signs anything, never sends a transaction, and never trades.

## Screenshots

Dashboard generated from a live scan (10 Dec 2026, 40 pools: 0 PASS / 5 WATCH / 35 AVOID):

![Dashboard summary](screenshots/dashboard-top.png)

Pool table with per-pool verdict, score and scoring reasons:

![Dashboard pool table](screenshots/dashboard-table.png)

## What was built

Built 10–15 December 2026 during the Long Tail hackathon (CoinGecko API × Superteam Earn),
track: AI Agents.

- **Discovery + scoring** — fetches the newest Solana pools from CoinGecko and scores
  each one (liquidity, 24h volume, buy/sell balance, 24h price change, FDV, pool age).
  Verdicts: `PASS` (score ≥ 70), `WATCH` (40–69), `AVOID` (< 40 or any hard fail).
  Hard fails: liquidity < $1,000; zero 24h volume on a pool older than 1 hour;
  price down ≥ 90% in 24h; FDV/liquidity ratio > 100; (with enrichment) active mint
  or freeze authority. All thresholds live in `config/rules.json` — change them
  without touching code.
- **Watch loop + state** — every run persists `state.json` (pool → verdict, score,
  liquidity, first/last seen) and flags changes in the briefing: verdict changes,
  or liquidity drops of more than 50% since the previous run.
- **Wallet watch (read-only)** — given a Solana wallet address (`--wallet` or
  `WATCH_WALLET`), it reads SPL token holdings from the public Solana RPC and
  warns when a held token sits in a pool flagged `AVOID` or `WATCH`.
- **Research briefings** — each run writes `briefings/brief-YYYY-MM-DD-HHMM.md`
  and `.json` with a summary, alerts, per-pool verdict reasons, and a
  GeckoTerminal link for every pool.
- **Static dashboard** — `dashboard/index.html`, a single self-contained HTML file
  (inline CSS, no external JS) regenerated from the latest briefing and state.

## Setup

Requires Python 3.11+ and nothing else.

```bash
git clone <repo-url>   # or copy this directory
cd solana-pool-watch-agent
cp .env.example .env   # optional; leave COINGECKO_API_KEY empty for keyless Tier A
```

No `pip install` step — the standard library is all it needs.

## Usage

```bash
# Scan 2 pages of new pools (keyless Tier A, no API key needed)
python3 -m agent.run scan --pages 2 --out briefings/

# Watch a wallet at the same time (read-only)
python3 -m agent.run scan --pages 2 --out briefings/ --wallet <SOLANA_ADDRESS>

# Enable Tier B enrichment (needs COINGECKO_API_KEY set in the environment)
python3 -m agent.run scan --pages 1 --out briefings/ --enrich

# Regenerate the static dashboard from the latest briefing
python3 -m agent.run dashboard
```

If the network fails or CoinGecko rate-limits the request, the scan exits with a
clear error message and writes no briefing — it never crashes with a bare traceback.
If only *some* pages fail, the scan still writes a briefing from the pages that
loaded, and records the failed pages and their errors under "Data notes"
(`data_notes` in the JSON). Only a scan where zero pages load aborts without a
briefing.

> Note (observed 10 Dec 2026): the keyless `new_pools` endpoint intermittently
> returns HTTP 401 ("Requests without API key are not allowed for this endpoint"),
> especially on page 2, and the 401 can persist for minutes. The scanner retries
> each page up to 3 times with backoff (3s, 10s, 30s; HTTP 429 honours the
> `Retry-After` value when the server sends one). If a page still fails, the
> scan keeps the other pages — re-run later to pick up the missing page, or set
> `COINGECKO_API_KEY` (free demo key from CoinGecko) and run again.

## How CoinGecko API is used

All calls go to the public CoinGecko API (`https://api.coingecko.com/api/v3`),
with `Accept: application/json`. No API key is required for the core flow (Tier A).

| Endpoint | Purpose |
|---|---|
| `GET /onchain/networks/solana/new_pools?page=N` | Discover the newest Solana pools (the agent's main data source). |
| `GET /onchain/networks/solana/tokens/{address}/info` | Tier B enrichment only: mint/freeze authority, GeckoTerminal score, holder count. Requires `COINGECKO_API_KEY` and `--enrich`. |
| `GET /onchain/networks/solana/tokens/{address}/top_holders` | Tier B enrichment only: holder concentration penalty. Requires `COINGECKO_API_KEY` and `--enrich`. |

When no key is set, enrichment is skipped and each briefing says so explicitly.
Rate limits (HTTP 429) are reported with the `Retry-After` value instead of
crashing; the scan retries each page up to 3 times with backoff (3s, 10s, 30s)
and honours `Retry-After` on 429s.

## How Solana is used

- **Onchain pool data** comes from CoinGecko's onchain index of Solana pools
  (see above) — the agent reads pool liquidity, volume, transactions, and prices
  from that feed.
- **Wallet watch** reads token holdings through the public Solana JSON-RPC
  endpoint `https://api.mainnet-beta.solana.com`, method `getTokenAccountsByOwner`
  (SPL Token program `TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA`,
  `jsonParsed` encoding). It only reads balances and maps held mints to flagged
  pools. No private key is ever requested, stored, or used; no signing, no
  transactions, no trades.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

All tests use mock data — no network access.

## Project layout

```
solana-pool-watch-agent/
├── agent -> src/agent          # symlink so `python3 -m agent.run` works from the root
├── src/agent/
│   ├── __init__.py
│   ├── run.py          # CLI: scan / dashboard
│   ├── coingecko.py    # CoinGecko API client (keyless + optional Tier B)
│   ├── scoring.py      # risk scoring from config/rules.json
│   ├── state.py        # state.json persistence + change alerts
│   ├── wallet.py       # read-only Solana RPC wallet watch
│   ├── briefing.py     # Markdown + JSON briefing rendering
│   └── dashboard.py    # static HTML dashboard generator
├── config/rules.json   # scoring thresholds (edit without changing code)
├── tests/              # stdlib unittest, mock data only
├── briefings/          # generated briefings (examples may be committed)
├── dashboard/          # generated index.html
├── .env.example
└── README.md
```

## Data attribution

Data: CoinGecko API. Pool links point to GeckoTerminal
(`https://www.geckoterminal.com/solana/pools/{pool_address}`).

## Notes

- Paper-only research tool — not financial advice. Scores are heuristics over
  public feed data; new pools are extremely risky by nature.
- Never commit a real API key: keep keys in `.env` (git-ignored) or environment
  variables only. `.env.example` ships with empty values.
