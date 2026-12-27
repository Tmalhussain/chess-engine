import threading
import unittest
from unittest.mock import patch

import chess

from evaluate import MATE, static_eval
from search import BOOK, INF, Search, book_move, minimax, search


class SearchTests(unittest.TestCase):
    def test_mate_in_one_both_colors(self):
        white = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        for board in (white, white.mirror()):
            result = search(board, max_depth=1, seconds=None)
            self.assertEqual(result.score, MATE - 1)
            board.push(result.move)
            self.assertTrue(board.is_checkmate())
            self.assertIsNone(search(board).move)

    def test_stalemate_and_automatic_draws(self):
        for fen in ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1",
                    "7k/8/6K1/8/8/8/8/8 w - - 0 1",
                    "7k/8/6K1/8/8/8/8/R7 w - - 150 80"):
            result = search(chess.Board(fen), max_depth=1)
            self.assertIsNone(result.move)
            self.assertEqual(result.score, 0)

    def test_poisoned_rook(self):
        board = chess.Board("6k1/8/4p3/3r4/8/8/8/3Q2K1 w - - 0 1")
        capture = board.parse_san("Qxd5")
        board.push(capture)
        self.assertGreater(static_eval(board), 0)
        self.assertLess(minimax(0, board, -INF, INF), 0)  # ...exd5
        board.pop()
        self.assertNotEqual(search(board, max_depth=1, seconds=None).move, capture)

    def test_quiet_promotion_at_horizon(self):
        board = chess.Board("7k/P7/8/8/8/8/8/6K1 w - - 0 1")
        self.assertGreater(minimax(0, board, -INF, INF), 800)

    def test_en_passant_at_horizon(self):
        board = chess.Board("7k/8/8/3pP3/8/8/8/K7 w - d6 0 2")
        self.assertGreater(minimax(0, board, -INF, INF), static_eval(board))

    def test_check_evasions_at_horizon(self):
        board = chess.Board("7k/8/5K2/8/8/8/8/7R b - - 0 1")
        self.assertTrue(board.is_check())
        self.assertEqual(list(board.legal_moves), [chess.Move.from_uci("h8g8")])
        score = minimax(0, board, -INF, INF)
        board.push_uci("h8g8")
        self.assertEqual(score, static_eval(board))

    def test_interrupted_iteration_restores_board(self):
        board = chess.Board()
        board.push_san("e4")
        before = board.fen(), board.move_stack.copy()
        first = search(board, seconds=None, max_depth=1)
        limit = first.nodes + 3
        result = search(board, seconds=None, node_limit=limit)
        self.assertEqual(result.nodes, limit)
        self.assertEqual((result.depth, result.move, result.score),
                         (1, first.move, first.score))
        self.assertEqual((board.fen(), board.move_stack), before)

    def test_stop_or_expired_clock_has_legal_fallback(self):
        board = chess.Board()
        stop = threading.Event()
        stop.set()
        for result in (search(board, seconds=0), search(board, stop=stop)):
            self.assertIn(result.move, board.legal_moves)
            self.assertEqual(result.depth, 0)

    def test_pv_and_color_symmetry(self):
        board = chess.Board()
        board.push_san("e4")
        self.assertEqual(static_eval(board), -static_eval(board.mirror()))
        result = search(board, seconds=None, max_depth=3)
        self.assertEqual(result.pv[0], result.move)
        for move in result.pv:
            self.assertIn(move, board.legal_moves)
            board.push(move)

    def test_missing_book(self):
        with patch("chess.polyglot.open_reader", side_effect=FileNotFoundError):
            board = chess.Board()
            result = search(board, use_book=True, max_depth=1)
            self.assertEqual(result.depth, 1)
            self.assertIn(result.move, board.legal_moves)

    @unittest.skipUnless(BOOK.is_file(), "opening book absent")
    def test_bundled_book(self):
        board = chess.Board()
        self.assertIn(book_move(board), board.legal_moves)

    def test_table_reuses_score_and_preserves_legal_variation(self):
        board = chess.Board()
        engine = Search(None, threading.Event(), None)
        first = engine.visit(board, 2, -INF, INF, 0, ())
        nodes = engine.nodes
        self.assertEqual(engine.visit(board, 2, -INF, INF, 0, ()), first)
        self.assertEqual(engine.nodes, nodes + 1)

    def test_repetition_inside_search(self):
        board = chess.Board()
        for move in ["g1f3", "g8f6", "f3g1", "f6g8"] * 2:
            board.push_uci(move)
        engine = Search(None, threading.Event(), None)
        self.assertEqual(engine.visit(board, 2, -INF, INF, 1, ()), (0, ()))
        self.assertEqual(len(board.move_stack), 8)

    def test_mate_precedes_fifty_move_draw(self):
        board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 99 80")
        result = search(board, max_depth=1)
        self.assertEqual(result.score, MATE - 1)
        board.push(result.move)
        self.assertTrue(board.is_checkmate())
