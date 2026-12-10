"""Scoring tests: PASS / WATCH / AVOID and every hard fail (mock data only)."""

import unittest

from agent import scoring
from tests.helpers import make_pool


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.rules = scoring.load_rules()

    def test_healthy_pool_passes(self):
        result = scoring.score_pool(make_pool(), self.rules)
        self.assertEqual(result["verdict"], "PASS")
        self.assertGreaterEqual(result["score"], 70)
        self.assertFalse(result["hard_fail"])

    def test_mid_pool_is_watch(self):
        pool = make_pool(liquidity=8000, volume_24h=3000, buys=30, sells=25,
                         price_change_24h=2, fdv=60000)
        result = scoring.score_pool(pool, self.rules)
        self.assertEqual(result["verdict"], "WATCH")
        self.assertGreaterEqual(result["score"], 40)
        self.assertLess(result["score"], 70)

    def test_weak_pool_is_avoid(self):
        pool = make_pool(liquidity=1500, volume_24h=100, buys=2, sells=8,
                         price_change_24h=-30, fdv=120000)
        result = scoring.score_pool(pool, self.rules)
        self.assertEqual(result["verdict"], "AVOID")
        self.assertLess(result["score"], 40)

    def test_hard_fail_low_liquidity(self):
        pool = make_pool(liquidity=500, volume_24h=50000, buys=100, sells=100)
        result = scoring.score_pool(pool, self.rules)
        self.assertTrue(result["hard_fail"])
        self.assertEqual(result["verdict"], "AVOID")
        self.assertTrue(any("HARD FAIL" in r and "liquidity" in r for r in result["reasons"]))

    def test_hard_fail_zero_volume_old_pool(self):
        pool = make_pool(volume_24h=0, buys=0, sells=0, age_hours=5)
        result = scoring.score_pool(pool, self.rules)
        self.assertTrue(result["hard_fail"])
        self.assertEqual(result["verdict"], "AVOID")

    def test_zero_volume_brand_new_pool_is_not_hard_fail(self):
        pool = make_pool(volume_24h=0, buys=0, sells=0, age_hours=0.2, liquidity=50000)
        result = scoring.score_pool(pool, self.rules)
        self.assertFalse(result["hard_fail"])

    def test_hard_fail_price_crash(self):
        pool = make_pool(price_change_24h=-95)
        result = scoring.score_pool(pool, self.rules)
        self.assertTrue(result["hard_fail"])
        self.assertEqual(result["verdict"], "AVOID")

    def test_hard_fail_fdv_liquidity_ratio(self):
        pool = make_pool(liquidity=5000, fdv=600000)  # ratio 120 > 100
        result = scoring.score_pool(pool, self.rules)
        self.assertTrue(result["hard_fail"])
        self.assertEqual(result["verdict"], "AVOID")

    def test_sell_dominated_flow_penalised(self):
        balanced = scoring.score_pool(make_pool(buys=100, sells=100), self.rules)
        dominated = scoring.score_pool(make_pool(buys=5, sells=100), self.rules)
        self.assertLess(dominated["score"], balanced["score"])

    def test_enrichment_mint_authority_is_hard_fail(self):
        enrichment = {"info": {"data": {"attributes": {
            "mint_authority": "SomeAuthority11111111111111111111111111",
            "freeze_authority": None, "gt_score": 80, "holders_count": 500}}},
            "top_holders": {"data": []}}
        result = scoring.score_pool(make_pool(), self.rules, enrichment)
        self.assertTrue(result["hard_fail"])
        self.assertEqual(result["verdict"], "AVOID")

    def test_enrichment_top_holder_concentration_penalised(self):
        concentrated = {"info": {"data": {"attributes": {
            "mint_authority": None, "freeze_authority": None,
            "gt_score": 80, "holders_count": 500}}},
            "top_holders": {"data": [
                {"attributes": {"percentage": 0.30}},
                {"attributes": {"percentage": 0.25}},
                {"attributes": {"percentage": 0.20}},
            ]}}
        plain = scoring.score_pool(make_pool(), self.rules)
        flagged = scoring.score_pool(make_pool(), self.rules, concentrated)
        self.assertLess(flagged["score"], plain["score"])
        self.assertTrue(any("Top 10 holders" in r for r in flagged["reasons"]))

    def test_turnover_rewards_early_traction(self):
        low = scoring.score_pool(make_pool(liquidity=3000, volume_24h=100, buys=10, sells=10), self.rules)
        high = scoring.score_pool(make_pool(liquidity=3000, volume_24h=2500, buys=10, sells=10), self.rules)
        self.assertGreater(high["score"], low["score"])

    def test_geckoterminal_url(self):
        result = scoring.score_pool(make_pool(), self.rules)
        self.assertEqual(
            result["geckoterminal_url"],
            "https://www.geckoterminal.com/solana/pools/POOLADDR111111111111111111111111111111111",
        )

    def test_missing_fields_do_not_crash(self):
        result = scoring.score_pool({"attributes": {}}, self.rules)
        self.assertEqual(result["verdict"], "AVOID")  # no liquidity -> hard fail
        self.assertIn("score", result)


if __name__ == "__main__":
    unittest.main()
