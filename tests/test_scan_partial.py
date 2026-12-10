"""Partial-page scan + stronger retry tests (mock data only, no network).

Covers the 10 Dec 2026 keyless failure: CoinGecko `new_pools` page 2
persistently 401s while page 1 succeeds. The scan must keep the good
page, record the failed one, and only abort when zero pages load.
"""

import argparse
import json
import os
import tempfile
import unittest
from unittest import mock

from agent import briefing as briefing_mod
from agent import coingecko
from agent import run as run_mod
from tests.helpers import make_pool

ERR_401 = (
    "CoinGecko rejected the request (HTTP 401). "
    "Check the endpoint and, if set, COINGECKO_API_KEY. "
    'Body: {"error_code":401,"error_message":"Requests without API key '
    'are not allowed for this endpoint."}'
)
ERR_429 = "CoinGecko rate limit (HTTP 429). Retry after 7s. Body: {}"


def _scan_args(out_dir, pages=2):
    return argparse.Namespace(pages=pages, out=out_dir, wallet=None, enrich=False)


class TestPartialPageScan(unittest.TestCase):
    def setUp(self):
        # Keep the scan away from the real repo state.json.
        self._load_patch = mock.patch("agent.state.load_state", return_value={})
        self._save_patch = mock.patch("agent.state.save_state", return_value=None)
        self._load_patch.start()
        self._save_patch.start()

    def tearDown(self):
        self._load_patch.stop()
        self._save_patch.stop()

    def _briefing_files(self, out_dir):
        return sorted(f for f in os.listdir(out_dir) if f.startswith("brief-"))

    def test_page2_401_page1_ok_still_writes_briefing(self):
        """(a) Page 2 fails 401, page 1 succeeds -> exit 0, briefing has
        the page-1 pools plus a data note about page 2."""
        page1 = [make_pool(), make_pool(address="POOLB222222222222222222222222222222222")]

        def fake_fetch(page):
            if page == 1:
                return page1
            raise coingecko.CoinGeckoError(ERR_401)

        with tempfile.TemporaryDirectory() as out_dir, \
                mock.patch.object(coingecko, "fetch_new_pools", side_effect=fake_fetch):
            rc = run_mod.cmd_scan(_scan_args(out_dir))
            self.assertEqual(rc, 0)
            files = self._briefing_files(out_dir)
            self.assertEqual(len(files), 2)  # .json + .md
            with open(os.path.join(out_dir, files[0]), encoding="utf-8") as fh:
                briefing = json.load(fh)
            self.assertEqual(briefing["summary"]["total_pools"], 2)
            self.assertEqual(briefing["pages_scanned"], 2)
            self.assertEqual(briefing["pages_succeeded"], 1)
            self.assertEqual(len(briefing["data_notes"]), 1)
            self.assertEqual(briefing["data_notes"][0]["page"], 2)
            self.assertIn("401", briefing["data_notes"][0]["error"])
            with open(os.path.join(out_dir, files[1]), encoding="utf-8") as fh:
                md = fh.read()
            self.assertIn("## Data notes", md)
            self.assertIn("Page 2 failed to load", md)
            self.assertIn("401", md)

    def test_all_pages_fail_aborts_without_briefing(self):
        """(b) Every page fails -> non-zero exit, no briefing written."""
        with tempfile.TemporaryDirectory() as out_dir, \
                mock.patch.object(
                    coingecko, "fetch_new_pools",
                    side_effect=coingecko.CoinGeckoError(ERR_401)):
            rc = run_mod.cmd_scan(_scan_args(out_dir))
            self.assertNotEqual(rc, 0)
            self.assertEqual(self._briefing_files(out_dir), [])

    def test_briefing_without_page_errors_says_all_loaded(self):
        b = briefing_mod.build_briefing([], [])
        md = briefing_mod.render_markdown(b)
        self.assertIn("All requested pages loaded successfully.", md)
        self.assertEqual(b["data_notes"], [])
        self.assertEqual(b["pages_succeeded"], 1)


class TestRetryBackoff(unittest.TestCase):
    def test_retry_401_succeeds_on_second_attempt(self):
        """(c) First call 401s, retry succeeds -> data returned, one 3s sleep."""
        pool = make_pool()
        with mock.patch.object(
                coingecko, "_get_json",
                side_effect=[coingecko.CoinGeckoError(ERR_401), {"data": [pool]}]), \
                mock.patch("time.sleep") as sleep_mock:
            result = coingecko.fetch_new_pools(page=1)
        self.assertEqual(result, [pool])
        sleep_mock.assert_called_once_with(3)

    def test_persistent_401_retries_3_times_with_backoff(self):
        with mock.patch.object(
                coingecko, "_get_json",
                side_effect=coingecko.CoinGeckoError(ERR_401)), \
                mock.patch("time.sleep") as sleep_mock:
            with self.assertRaises(coingecko.CoinGeckoError):
                coingecko.fetch_new_pools(page=2)
        self.assertEqual(
            [c.args[0] for c in sleep_mock.call_args_list], [3, 10, 30])

    def test_429_honours_retry_after(self):
        pool = make_pool()
        with mock.patch.object(
                coingecko, "_get_json",
                side_effect=[coingecko.CoinGeckoError(ERR_429), {"data": [pool]}]), \
                mock.patch("time.sleep") as sleep_mock:
            result = coingecko.fetch_new_pools(page=1)
        self.assertEqual(result, [pool])
        sleep_mock.assert_called_once_with(7)

    def test_429_without_retry_after_uses_backoff(self):
        pool = make_pool()
        err = "CoinGecko rate limit (HTTP 429). Retry after unknown. Body: {}"
        with mock.patch.object(
                coingecko, "_get_json",
                side_effect=[coingecko.CoinGeckoError(err), {"data": [pool]}]), \
                mock.patch("time.sleep") as sleep_mock:
            coingecko.fetch_new_pools(page=1)
        sleep_mock.assert_called_once_with(3)

    def test_malformed_response_is_not_retried(self):
        with mock.patch.object(
                coingecko, "_get_json", return_value={"data": "not-a-list"}), \
                mock.patch("time.sleep") as sleep_mock:
            with self.assertRaises(coingecko.CoinGeckoError):
                coingecko.fetch_new_pools(page=1)
        sleep_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
