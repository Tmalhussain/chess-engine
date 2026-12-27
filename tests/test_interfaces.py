import io
from pathlib import Path
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import chess
import chess.engine

from main import outcome_text, play
from uci import UCIEngine, limits, parse_position

SCRIPT = Path(__file__).resolve().parents[1] / "uci.py"


class InterfaceTests(unittest.TestCase):
    def test_cli_outcomes(self):
        board = chess.Board()
        for move in ("f3", "e5", "g4", "Qh4#"):
            board.push_san(move)
        self.assertIn("You win by checkmate", outcome_text(board.outcome(), chess.BLACK))
        self.assertIn("MishoBot wins by checkmate", outcome_text(board.outcome(), chess.WHITE))
        stalemate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        self.assertIn("Draw by stalemate", outcome_text(stalemate.outcome(), chess.WHITE))

    def test_cli_undo_and_invalid_input(self):
        output = io.StringIO()
        commands = ["undo", "0000", "e2e4", "undo", "e4", "quit"]
        with patch("builtins.input", side_effect=commands), redirect_stdout(output):
            play(chess.WHITE, 0.01, False)
        self.assertIn("No move to undo", output.getvalue())
        self.assertIn("legal, unambiguous", output.getvalue())
        self.assertEqual(output.getvalue().count("MishoBot plays"), 2)

    def test_positions(self):
        moves = " moves e2e4 c7c5"
        board = parse_position(("startpos" + moves).split())
        fen = parse_position(("fen " + chess.STARTING_FEN + moves).split())
        self.assertEqual(board, fen)
        self.assertEqual(len(board.move_stack), 2)

    def test_bad_command_does_not_replace_game(self):
        uci = UCIEngine()
        uci.process_command("position startpos moves e2e4")
        previous = uci.board.fen()
        with redirect_stdout(io.StringIO()):
            for line in ("", "position", "position fen bad",
                         "position startpos moves 0000", "position startpos moves a2a5"):
                self.assertTrue(uci.process_command(line))
                self.assertEqual(uci.board.fen(), previous)

    def test_time_management(self):
        clocks = "wtime 8000 btime 3000 binc 1000 movestogo 10".split()
        self.assertAlmostEqual(limits(clocks, chess.BLACK)["seconds"], 1.1)
        self.assertAlmostEqual(limits(clocks, chess.WHITE)["seconds"], 0.8)
        self.assertLess(limits(["wtime", "10", "winc", "3000"], chess.WHITE)["seconds"], 0.01)
        self.assertEqual(limits(["movetime", "70"], chess.WHITE)["seconds"], 0.07)
        self.assertIsNone(limits(["depth", "4"], chess.WHITE)["seconds"])

    def test_terminal_bestmove(self):
        output = io.StringIO()
        uci = UCIEngine()
        with redirect_stdout(output):
            uci.process_command("position startpos moves f2f3 e7e5 g2g4 d8h4")
            uci.process_command("go depth 2")
            uci.process_command("stop")
        self.assertEqual(output.getvalue().strip(), "bestmove 0000")

    def test_live_uci_session(self):
        with chess.engine.SimpleEngine.popen_uci([sys.executable, str(SCRIPT)], timeout=5) as engine:
            engine.configure({"OwnBook": False})
            board = chess.Board()
            result = engine.play(board, chess.engine.Limit(depth=2), info=chess.engine.INFO_ALL)
            self.assertEqual(result.info["depth"], 2)
            self.assertIn(result.move, board.legal_moves)
            self.assertEqual(result.move, result.info["pv"][0])
            board.push(result.move)
            timed = engine.play(board, chess.engine.Limit(time=0.05))
            self.assertIn(timed.move, board.legal_moves)
            with engine.analysis(board) as analysis:
                self.assertIn("depth", analysis.next())
                analysis.stop()
                self.assertIn(analysis.wait().move, board.legal_moves)
            engine.ping()
            mate = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
            result = engine.play(mate, chess.engine.Limit(depth=2), info=chess.engine.INFO_ALL)
            self.assertEqual(result.info["score"].relative.mate(), 1)
            mate.push(result.move)
            self.assertTrue(mate.is_checkmate())
            engine.quit()
