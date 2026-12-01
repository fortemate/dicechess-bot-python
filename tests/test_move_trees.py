import json
import time
import unittest
from unittest.mock import Mock, patch

from bot import choose_move, play_turn
from dicechess import BotClient
from dicechess.webhook import SIGNATURE_HEADER, TIMESTAMP_HEADER, handle_delivery
from tests.test_webhook import SECRET, sign

STATE = {"version": 4, "dfen": "position", "dicePending": True, "activeSeat": "White"}
GAME = {"gameId": "g1", "version": 4, "seat": "White"}
FRESH = {**STATE, "legalMoves": {"e2e4": {}}}


class MoveTrees(unittest.TestCase):
    def test_both_transports_validate_fetched_trees(self):
        for state in (STATE, {**STATE, "legalMoves": None}):
            for response, code, moves in (
                (FRESH, 200, ["e2e4"]),
                ({**FRESH, "legalMoves": {}}, 200, []),
                ({**FRESH, "version": 3}, 409, []),
                ({**FRESH, "dfen": "other"}, 409, []),
                ({**FRESH, "dicePending": False}, 409, []),
                ({**FRESH, "legalMoves": None}, 409, []),
                (STATE, 409, []),
            ):
                with self.subTest(state=state, response=response):
                    client = Mock(spec=BotClient)
                    client.snapshot.return_value = state
                    client.legal_moves.return_value = response
                    client.submit_move.return_value = {"applied": True}
                    play_turn(client, GAME, {"g1"})
                    client.legal_moves.assert_called_once_with("g1")
                    if moves:
                        client.submit_move.assert_called_once_with("g1", moves)
                    else:
                        client.submit_move.assert_not_called()

                    raw = json.dumps({"type": "yourTurn", "gameId": "g1", "seat": "White", "state": state})
                    ts = str(int(time.time()))
                    headers = {TIMESTAMP_HEADER: ts, SIGNATURE_HEADER: sign(SECRET, ts, raw)}
                    with patch("dicechess.webhook._fetch_legal_moves", return_value=response):
                        status, body = handle_delivery(headers, raw, SECRET, choose_move)
                    self.assertEqual(status, code)
                    if code == 200:
                        self.assertEqual(body["moves"], moves)
                    else:
                        self.assertNotIn("moves", body)

    def test_polling_uses_inline_and_skips_changed_snapshots(self):
        client = Mock(spec=BotClient)
        client.snapshot.return_value = FRESH
        client.submit_move.return_value = {"applied": True}
        play_turn(client, GAME, {"g1"})
        client.submit_move.assert_called_once_with("g1", ["e2e4"])
        client.submit_move.reset_mock()
        client.snapshot.return_value = {**FRESH, "version": 5}
        play_turn(client, GAME, {"g1"})
        client.submit_move.assert_not_called()
        client.legal_moves.assert_not_called()
