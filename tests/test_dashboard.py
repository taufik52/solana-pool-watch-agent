"""Dashboard generation tests (mock data only)."""

import os
import tempfile
import unittest

from agent import briefing as briefing_mod
from agent import dashboard as dashboard_mod
from agent import scoring
from tests.helpers import make_pool


class TestDashboard(unittest.TestCase):
    def setUp(self):
        self.rules = scoring.load_rules()
        scored = [scoring.score_pool(make_pool(), self.rules)]
        self.briefing = briefing_mod.build_briefing(scored, [])
        self.state = {"pools": {"POOLADDR111111111111111111111111111111111": {
            "verdict": "PASS", "score": 85, "liquidity_usd": 200000,
            "first_seen": "t", "last_seen": "t"}}, "updated_at": "t"}

    def test_render_contains_summary_verdicts_and_links(self):
        html = dashboard_mod.render_dashboard(self.briefing, self.state)
        self.assertIn("PASS: <b>1</b>", html)
        self.assertIn("geckoterminal.com/solana/pools/POOLADDR", html)
        self.assertIn("Data: CoinGecko API", html)
        self.assertIn("Pools tracked in state: 1", html)
        self.assertNotIn("<script", html.lower())  # no external JS

    def test_render_shows_alerts_and_wallet_status(self):
        alert = {"type": "liquidity_drop", "pool_address": "POOLADDR111111111111111111111111111111111",
                 "name": "SOL / MOCK", "detail": "Liquidity fell 60.0%.",
                 "geckoterminal_url": "https://www.geckoterminal.com/solana/pools/POOLADDR111111111111111111111111111111111"}
        b = briefing_mod.build_briefing(
            self.briefing["pools"], [alert],
            wallet_address="WALLET11111111111111111111111111111111", holdings=[])
        html = dashboard_mod.render_dashboard(b, self.state)
        self.assertIn("Liquidity fell 60.0%", html)
        self.assertIn("WALLET11111111111111111111111111111111", html)

    def test_latest_briefing_path_picks_newest(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("brief-2026-12-10-0900.json", "brief-2026-12-10-1000.json", "notes.txt"):
                open(os.path.join(tmp, name), "w").close()
            latest = dashboard_mod.latest_briefing_path(tmp)
            self.assertTrue(latest.endswith("brief-2026-12-10-1000.json"))

    def test_latest_briefing_path_none_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(dashboard_mod.latest_briefing_path(tmp))
            self.assertIsNone(dashboard_mod.latest_briefing_path(os.path.join(tmp, "nope")))


if __name__ == "__main__":
    unittest.main()
