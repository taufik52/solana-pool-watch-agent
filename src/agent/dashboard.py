"""Static dashboard generator: one self-contained HTML file (inline CSS,
no external JS) built from the latest briefing + watch state."""

from __future__ import annotations

import html
import json
import os

VERDICT_COLORS = {"PASS": "#1a7f37", "WATCH": "#9a6700", "AVOID": "#cf222e"}


def _esc(value) -> str:
    return html.escape(str(value))


def render_dashboard(briefing: dict, state: dict) -> str:
    s = briefing["summary"]
    tracked = len((state or {}).get("pools", {}) or {})
    rows = []
    for p in briefing["pools"]:
        color = VERDICT_COLORS.get(p["verdict"], "#555")
        reasons = "<br>".join(_esc(r) for r in p["reasons"])
        rows.append(
            f"<tr><td><a href='{_esc(p['geckoterminal_url'])}'>{_esc(p['name'])}</a></td>"
            f"<td><span style='color:{color};font-weight:bold'>{p['verdict']}</span></td>"
            f"<td>{p['score']}</td>"
            f"<td>${p['liquidity_usd']:,.0f}</td>"
            f"<td>${p['volume_24h_usd']:,.0f}</td>"
            f"<td>{p['price_change_24h_pct']:.1f}%</td>"
            f"<td>{p['pool_age_hours']:.1f}h</td>"
            f"<td>{reasons}</td></tr>"
        )
    alerts_html = ""
    if briefing["alerts"]:
        alerts_html = "<ul>" + "".join(
            f"<li><b>[{_esc(a['type'])}]</b> {_esc(a['name'])}: {_esc(a['detail'])} "
            f"<a href='{_esc(a['geckoterminal_url'])}'>GeckoTerminal</a></li>"
            for a in briefing["alerts"]
        ) + "</ul>"
    else:
        alerts_html = "<p>No changes detected since the previous run.</p>"

    ww = briefing.get("wallet_watch")
    if ww is None:
        wallet_html = "<p>No wallet configured. Use <code>--wallet &lt;address&gt;</code> or set <code>WATCH_WALLET</code>.</p>"
    elif ww.get("error"):
        wallet_html = f"<p>Wallet <code>{_esc(ww['address'])}</code> could not be read: {_esc(ww['error'])}</p>"
    else:
        if ww["flagged_holdings"]:
            items = "".join(
                f"<li><b>{_esc(f['pool_name'])}</b> — {f['verdict']} ({f['score']}/100), "
                f"holding {f['amount']} of <code>{_esc(f['mint'])}</code></li>"
                for f in ww["flagged_holdings"]
            )
            wallet_html = (
                f"<p>Wallet <code>{_esc(ww['address'])}</code> holds {len(ww['holdings'])} token(s).</p>"
                f"<p><b>Warning — holdings in flagged pools:</b></p><ul>{items}</ul>"
            )
        else:
            wallet_html = (
                f"<p>Wallet <code>{_esc(ww['address'])}</code> holds {len(ww['holdings'])} token(s). "
                "No held tokens are in pools flagged AVOID or WATCH this run.</p>"
            )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Solana Pool Watch — Dashboard</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 1100px; margin: 2rem auto; padding: 0 1rem; color: #1f2328; }}
h1, h2 {{ color: #0f172a; }}
table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
th, td {{ border: 1px solid #d0d7de; padding: 6px 8px; text-align: left; vertical-align: top; }}
th {{ background: #f6f8fa; }}
.summary span {{ margin-right: 1.5rem; font-size: 18px; }}
footer {{ margin-top: 2rem; color: #656d76; font-size: 13px; }}
</style>
</head>
<body>
<h1>Solana Pool Watch — Dashboard</h1>
<p>Generated: {_esc(briefing['generated_at'])} (UTC) &middot; Pools tracked in state: {tracked}</p>
<div class="summary">
<span>Total: <b>{s['total_pools']}</b></span>
<span style="color:{VERDICT_COLORS['PASS']}">PASS: <b>{s['pass']}</b></span>
<span style="color:{VERDICT_COLORS['WATCH']}">WATCH: <b>{s['watch']}</b></span>
<span style="color:{VERDICT_COLORS['AVOID']}">AVOID: <b>{s['avoid']}</b></span>
<span>Alerts: <b>{s['alerts']}</b></span>
</div>
<h2>Alerts</h2>
{alerts_html}
<h2>Pools</h2>
<table>
<tr><th>Pool</th><th>Verdict</th><th>Score</th><th>Liquidity</th><th>Volume 24h</th><th>Price 24h</th><th>Age</th><th>Reasons</th></tr>
{''.join(rows)}
</table>
<h2>Wallet Watch (read-only)</h2>
{wallet_html}
<footer>{_esc(briefing['attribution'])} &middot; Paper-only research — not financial advice. Enrichment: {'enabled' if briefing['enrichment_enabled'] else 'disabled (no API key)'}. No wallet connection, signing, or trading.</footer>
</body>
</html>
"""


def latest_briefing_path(briefings_dir: str) -> str | None:
    """Path of the most recent brief-*.json file, or None."""
    if not os.path.isdir(briefings_dir):
        return None
    candidates = sorted(
        f for f in os.listdir(briefings_dir)
        if f.startswith("brief-") and f.endswith(".json")
    )
    if not candidates:
        return None
    return os.path.join(briefings_dir, candidates[-1])


def load_briefing(path: str) -> dict:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
