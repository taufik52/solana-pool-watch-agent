"""Briefing rendering tests (mock data only)."""

import json
import unittest

from agent import briefing as briefing_mod
from agent import scoring
from tests.helpers import make_pool


class TestBriefing(unittest.TestCase):
    def setUp(self):
        self.rules = scoring.load_rules()
        self.scored = [
            scoring.score_pool(make_pool(), self.rules),
            scoring.score_pool(make_pool(address="POOLB222222222222222222222222222222222",
                                         name="SOL / WEAK", liquidity=500), self.rules),
        ]
        self.alerts = [{
            "type": "verdict_change",
            "pool_address": "POOLB222222222222222222222222222222222",
            "name": "SOL / WEAK",
            "detail": "Verdict changed PASS -> AVOID (score 80 -> 10).",
            "geckoterminal_url": "https://www.geckoterminal.com/solana/pools/POOLB222222222222222222222222222222222",
        }]

    def test_summary_counts(self):
        b = briefing_mod.build_briefing(self.scored, self.alerts)
        self.assertEqual(b["summary"]["total_pools"], 2)
        self.assertEqual(b["summary"]["pass"], 1)
        self.assertEqual(b["summary"]["avoid"], 1)
        self.assertEqual(b["summary"]["alerts"], 1)

    def test_markdown_contains_counts_links_and_attribution(self):
        b = briefing_mod.build_briefing(self.scored, self.alerts)
        md = briefing_mod.render_markdown(b)
        self.assertIn("PASS: **1**", md)
        self.assertIn("AVOID: **1**", md)
        self.assertIn("geckoterminal.com/solana/pools/POOLADDR", md)
        self.assertIn("Data: CoinGecko API", md)
        self.assertIn("verdict_change", md.lower().replace(" ", "_") or md)

    def test_markdown_notes_enrichment_disabled(self):
        b = briefing_mod.build_briefing(self.scored, [], enrichment_enabled=False)
        md = briefing_mod.render_markdown(b)
        self.assertIn("no COINGECKO_API_KEY", md)

    def test_markdown_no_alerts_message(self):
        b = briefing_mod.build_briefing(self.scored, [])
        md = briefing_mod.render_markdown(b)
        self.assertIn("No changes detected", md)

    def test_markdown_wallet_section_without_wallet(self):
        b = briefing_mod.build_briefing(self.scored, [])
        md = briefing_mod.render_markdown(b)
        self.assertIn("No wallet provided", md)

    def test_markdown_wallet_flagged_holdings(self):
        flagged = [{
            "mint": "MINT111111111111111111111111111111111111111",
            "amount": 42.0, "pool_address": "POOLB222222222222222222222222222222222",
            "pool_name": "SOL / WEAK", "verdict": "AVOID", "score": 10,
            "geckoterminal_url": "https://www.geckoterminal.com/solana/pools/POOLB222222222222222222222222222222222",
            "reasons": ["HARD FAIL: liquidity"],
        }]
        b = briefing_mod.build_briefing(
            self.scored, [],
            wallet_address="WALLET11111111111111111111111111111111",
            holdings=[{"mint": "MINT111111111111111111111111111111111111111", "amount": 42.0, "decimals": 6}],
            flagged_holdings=flagged,
        )
        md = briefing_mod.render_markdown(b)
        self.assertIn("holdings in flagged pools", md)
        self.assertIn("SOL / WEAK", md)

    def test_briefing_json_serializable(self):
        b = briefing_mod.build_briefing(self.scored, self.alerts)
        json.dumps(b)  # must not raise


if __name__ == "__main__":
    unittest.main()
