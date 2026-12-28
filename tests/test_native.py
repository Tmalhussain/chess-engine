"""Exercise the native boundary directly so a Python fallback cannot hide a bug."""

import random
from threading import Event
import unittest

import chess

from evaluate import MATE
import native_backend
from search import Result, Search, search


@unittest.skipUnless(native_backend.available, "run make test to include native search")
class NativeTests(unittest.TestCase):
    def native(self, board, depth, report=None):
        before = board.fen(), board.move_stack.copy()
        result = native_backend.run(board, Search(None, Event(), None), depth, report, Result)
        self.assertIsNotNone(result)
        self.assertEqual((board.fen(), board.move_stack), before)
        replay = board.copy()
        for move in result.pv:
            self.assertIn(move, replay.legal_moves)
            replay.push(move)
        self.assertEqual(result.move, result.pv[0])
        return result

    def test_forced_mate_in_two(self):
        board = chess.Board("7k/8/5K2/8/8/8/8/2Q5 w - - 0 1")
        for b in (board, board.mirror()):
            result = self.native(b, 3)
            self.assertEqual(result.score, MATE - 3)
            for move in result.pv:
                b.push(move)
            self.assertTrue(b.is_checkmate())

    def test_underpromotion_avoids_stalemate(self):
        board = chess.Board("8/1P6/k7/8/1K6/8/8/8 w - - 0 1")
        board.push_uci("b7b8q")
        self.assertTrue(board.is_stalemate())
        board.pop()
        self.assertEqual(self.native(board, 3).move.uci(), "b7b8r")

    def test_en_passant_and_castling_coordinates(self):
        ep = chess.Board("8/8/8/k1pP4/8/8/8/K7 w - c6 0 1")
        self.assertTrue(ep.is_en_passant(self.native(ep, 1).move))
        castles = chess.Board("r3k2r/ppp2ppp/8/8/8/8/PPP2PPP/R3K2R w KQkq - 0 1")
        self.assertTrue(castles.is_castling(self.native(castles, 3).move))

    def test_stop_during_reporting(self):
        event = Event()
        iterations = []

        def report(result):
            iterations.append(result)
            if result.depth == 3:
                event.set()

        result = search(chess.Board(), seconds=None, stop=event, report=report)
        self.assertEqual([r.depth for r in iterations], [1, 2, 3])
        self.assertEqual(result.move, iterations[-1].move)

    def test_report_failure_propagates(self):
        def fail(_):
            raise RuntimeError("observer failed")

        with self.assertRaisesRegex(RuntimeError, "observer failed"):
            self.native(chess.Board(), 2, fail)

    def test_replay_on_random_legal_positions(self):
        rng = random.Random(2712)
        for _ in range(4):
            board = chess.Board()
            for ply in range(60):
                if board.is_game_over():
                    break
                if ply % 5 == 0:
                    self.native(board, 3)
                board.push(rng.choice(list(board.legal_moves)))
