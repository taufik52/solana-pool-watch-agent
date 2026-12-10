"""Wallet watch tests (mock RPC responses only — no network)."""

import io
import json
import unittest
from unittest import mock

from agent import scoring, wallet as wallet_mod
from tests.helpers import make_pool


def _rpc_response(entries):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"value": entries}}).encode()
    resp = mock.MagicMock()
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = False
    return resp


def _token_account(mint, ui_amount):
    return {"account": {"data": {"parsed": {"info": {
        "mint": mint,
        "tokenAmount": {"uiAmount": ui_amount, "decimals": 6},
    }}}}}


class TestWallet(unittest.TestCase):
    def setUp(self):
        self.rules = scoring.load_rules()

    def test_fetch_holdings_parses_rpc(self):
        entries = [_token_account("MINT_A", 10.5), _token_account("MINT_B", 0), _token_account("MINT_C", 2)]
        with mock.patch("agent.wallet.urllib.request.urlopen", return_value=_rpc_response(entries)):
            holdings = wallet_mod.fetch_holdings("WALLET11111111111111111111111111111111")
        self.assertEqual(len(holdings), 2)  # zero-balance account skipped
        self.assertEqual(holdings[0]["mint"], "MINT_A")
        self.assertEqual(holdings[0]["amount"], 10.5)

    def test_fetch_holdings_rpc_error(self):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid param"}}).encode()
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = False
        with mock.patch("agent.wallet.urllib.request.urlopen", return_value=resp):
            with self.assertRaises(wallet_mod.WalletError):
                wallet_mod.fetch_holdings("BADWALLET")

    def test_mapping_flags_avoid_and_watch_holdings(self):
        scored = [
            scoring.score_pool(make_pool(mint="MINT_AVOID"), self.rules),
            scoring.score_pool(make_pool(address="POOLB222222222222222222222222222222222",
                                         mint="MINT_PASS"), self.rules),
        ]
        # force first pool to AVOID
        scored[0]["verdict"] = "AVOID"
        holdings = [{"mint": "MINT_AVOID", "amount": 5.0, "decimals": 6},
                    {"mint": "MINT_PASS", "amount": 5.0, "decimals": 6},
                    {"mint": "MINT_UNKNOWN", "amount": 5.0, "decimals": 6}]
        flagged = wallet_mod.map_holdings_to_flagged_pools(holdings, scored)
        self.assertEqual(len(flagged), 1)
        self.assertEqual(flagged[0]["mint"], "MINT_AVOID")
        self.assertEqual(flagged[0]["verdict"], "AVOID")

    def test_mapping_empty_when_no_flagged_holdings(self):
        scored = [scoring.score_pool(make_pool(mint="MINT_PASS"), self.rules)]
        flagged = wallet_mod.map_holdings_to_flagged_pools(
            [{"mint": "MINT_PASS", "amount": 1.0, "decimals": 6}], scored)
        self.assertEqual(flagged, [])


if __name__ == "__main__":
    unittest.main()
