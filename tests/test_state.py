"""State + alert detection tests (mock data only)."""

import os
import tempfile
import unittest

from agent import state as state_mod
from agent import scoring
from tests.helpers import make_pool


class TestState(unittest.TestCase):
    def setUp(self):
        self.rules = scoring.load_rules()

    def _scored(self, **kw):
        return scoring.score_pool(make_pool(**kw), self.rules)

    def test_first_run_no_alerts(self):
        state = {"pools": {}, "updated_at": None}
        alerts = state_mod.detect_alerts(state, [self._scored()])
        self.assertEqual(alerts, [])

    def test_verdict_change_alert(self):
        prev = {"pools": {"POOLADDR111111111111111111111111111111111": {
            "verdict": "PASS", "score": 85, "liquidity_usd": 200000,
            "first_seen": "2026-12-10T00:00:00+00:00", "last_seen": "2026-12-10T00:00:00+00:00"}}}
        new = self._scored(price_change_24h=-95)  # verdict flips, liquidity unchanged
        alerts = state_mod.detect_alerts(prev, [new])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["type"], "verdict_change")
        self.assertIn("PASS -> AVOID", alerts[0]["detail"])

    def test_liquidity_drop_over_50pct_alert(self):
        prev = {"pools": {"POOLADDR111111111111111111111111111111111": {
            "verdict": "PASS", "score": 85, "liquidity_usd": 200000,
            "first_seen": "2026-12-10T00:00:00+00:00", "last_seen": "2026-12-10T00:00:00+00:00"}}}
        new = self._scored(liquidity=80000, volume_24h=100000)  # 60% drop, score stays in PASS band
        alerts = state_mod.detect_alerts(prev, [new])
        types = [a["type"] for a in alerts]
        self.assertIn("liquidity_drop", types)

    def test_small_liquidity_drop_no_alert(self):
        prev = {"pools": {"POOLADDR111111111111111111111111111111111": {
            "verdict": "PASS", "score": 85, "liquidity_usd": 200000,
            "first_seen": "2026-12-10T00:00:00+00:00", "last_seen": "2026-12-10T00:00:00+00:00"}}}
        new = self._scored(liquidity=150000)  # 25% drop
        alerts = state_mod.detect_alerts(prev, [new])
        self.assertEqual(alerts, [])

    def test_update_state_keeps_first_seen(self):
        state = {"pools": {}, "updated_at": None}
        scored = [self._scored()]
        state_mod.update_state(state, scored)
        first = state["pools"]["POOLADDR111111111111111111111111111111111"]["first_seen"]
        state_mod.update_state(state, scored)
        self.assertEqual(state["pools"]["POOLADDR111111111111111111111111111111111"]["first_seen"], first)

    def test_save_and_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            state = {"pools": {"X": {"verdict": "PASS", "score": 90, "liquidity_usd": 1000,
                                      "first_seen": "t", "last_seen": "t"}}, "updated_at": None}
            state_mod.save_state(path, state)
            loaded = state_mod.load_state(path)
            self.assertEqual(loaded["pools"]["X"]["verdict"], "PASS")

    def test_load_missing_or_corrupt_state(self):
        self.assertEqual(state_mod.load_state("/nonexistent/state.json"), {"pools": {}, "updated_at": None})
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            fh.write("{not json")
            bad = fh.name
        try:
            self.assertEqual(state_mod.load_state(bad), {"pools": {}, "updated_at": None})
        finally:
            os.unlink(bad)


if __name__ == "__main__":
    unittest.main()
