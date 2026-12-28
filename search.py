"""Time-limited alpha-beta search. Internal scores favor the side to move."""

from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable, Optional

import chess
import chess.polyglot

import native_backend
from evaluate import MATE, mg_value, static_eval

BOOK = Path(__file__).resolve().parent / "books" / "human.bin"
MAX_DEPTH = 128
MAX_QPLY = 12
MATE_THRESHOLD = MATE - MAX_DEPTH - MAX_QPLY - 1
INF = MATE + 1
TABLE_SIZE = 50_000


@dataclass(frozen=True)
class Result:
    move: Optional[chess.Move]
    score: int
    depth: int
    nodes: int
    seconds: float
    pv: tuple


@dataclass(frozen=True)
class Entry:
    depth: int
    score: int
    bound: str
    pv: tuple
    history: tuple


class SearchStopped(Exception):
    pass


def book_move(board: chess.Board, path=BOOK):
    try:
        with chess.polyglot.open_reader(path) as reader:
            return reader.weighted_choice(board).move
    except (OSError, ValueError, IndexError):
        return None


def position_key(board):
    # Only include an en passant square when it actually changes legal moves.
    return (board.pawns, board.knights, board.bishops, board.rooks,
            board.queens, board.kings, board.occupied_co[chess.WHITE],
            board.turn, board.castling_rights,
            board.ep_square if board.has_legal_en_passant() else None)


def ordered_moves(board, moves, preferred, killers):
    def priority(move):
        if move == preferred:
            return 100_000
        score = 0
        if board.is_capture(move):
            victim = board.piece_type_at(move.to_square) or chess.PAWN
            attacker = board.piece_type_at(move.from_square)
            score = 10_000 + 10 * mg_value[victim] - mg_value[attacker]
        if move.promotion:
            score += 15_000 + mg_value[move.promotion]
        if not score and move in killers:
            return 2 - killers.index(move)
        return score

    return sorted(moves, key=priority, reverse=True)


class Search:
    def __init__(self, seconds, stop, node_limit):
        self.start = monotonic()
        self.deadline = self.start + seconds if seconds is not None else None
        self.stop = stop
        self.node_limit = node_limit
        self.nodes = 0
        self.table = {}
        self.killers = {}

    def visit(self, board, depth, alpha, beta, ply, history):
        if (self.stop.is_set()
                or (self.deadline is not None and monotonic() >= self.deadline)
                or (self.node_limit is not None and self.nodes >= self.node_limit)):
            raise SearchStopped
        self.nodes += 1

        checked = board.is_check()
        if board.is_insufficient_material():
            return 0, ()
        if ply and (board.halfmove_clock >= 100 or
                    (board.halfmove_clock >= 8 and board.is_repetition(3))):
            if checked and not any(board.generate_legal_moves()):
                return -MATE + ply, ()
            return 0, ()

        original_alpha = alpha
        best = -INF
        line = ()
        preferred = None
        if depth > 0:
            key = position_key(board)
            # After a capture or pawn move earlier positions cannot recur.
            # Reuse moves across histories, but only reuse scores on a match.
            history = history if board.halfmove_clock else ()
            entry = self.table.get(key)
            if entry:
                preferred = entry.pv[0]
                if entry.depth >= depth and entry.history == history:
                    score = entry.score
                    if score >= MATE_THRESHOLD:
                        score -= ply
                    elif score <= -MATE_THRESHOLD:
                        score += ply
                    if (entry.bound == "exact"
                            or (entry.bound == "lower" and score >= beta)
                            or (entry.bound == "upper" and score <= alpha)):
                        return score, entry.pv
            history = history + (key,)

        if depth > 0 or checked:
            moves = list(board.generate_legal_moves())
            if not moves:
                return (-MATE + ply if checked else 0), ()
        else:
            # Quiescence: standing pat is legal only outside check. Test for
            # stalemate before a static score can cause a beta cutoff.
            if not any(board.generate_legal_moves()):
                return 0, ()
            value = static_eval(board)
            best = value if board.turn == chess.WHITE else -value
            if best >= beta or depth <= -MAX_QPLY:
                return best, ()
            alpha = max(alpha, best)
            moves = list(board.generate_legal_captures())
            pawns = board.pawns & board.occupied_co[board.turn]
            seventh = chess.BB_RANK_7 if board.turn else chess.BB_RANK_2
            if pawns & seventh:
                moves.extend(board.generate_legal_moves(pawns & seventh, ~board.occupied))

        killers = self.killers.get(ply, ())
        for move in ordered_moves(board, moves, preferred, killers):
            board.push(move)
            try:
                score, child = self.visit(board, depth - 1, -beta, -alpha, ply + 1, history)
            finally:
                board.pop()
            score = -score
            if score > best:
                best, line = score, (move,) + child
            alpha = max(alpha, best)
            if alpha >= beta:
                if depth > 0 and not move.promotion and not board.is_capture(move):
                    self.killers[ply] = (move,) + tuple(m for m in killers if m != move)[:1]
                break

        if depth > 0 and (len(self.table) < TABLE_SIZE or key in self.table):
            bound = "upper" if best <= original_alpha else "lower" if best >= beta else "exact"
            # Store mate distances relative to this position, independent of ply.
            score = best
            if best >= MATE_THRESHOLD:
                score += ply
            elif best <= -MATE_THRESHOLD:
                score -= ply
            self.table[key] = Entry(depth, score, bound, line, history[:-1])
        return best, line


def search(board: chess.Board, *, seconds: Optional[float] = 5.0,
           max_depth: int = MAX_DEPTH, stop: Optional[Event] = None,
           node_limit: Optional[int] = None, use_book: bool = False,
           report: Optional[Callable[[Result], None]] = None) -> Result:
    """Return the last completed iteration, or a legal fallback if interrupted."""
    engine = Search(seconds, stop or Event(), node_limit)
    if board.is_game_over():
        return Result(None, -MATE if board.is_checkmate() else 0, 0, 0, 0, ())
    if use_book:
        move = book_move(board)
        if move:
            return Result(move, 0, 0, 0, monotonic() - engine.start, (move,))

    if native_backend.available and type(board) is chess.Board and not board.chess960 and board.is_valid():
        result = native_backend.run(board, engine, min(max_depth, MAX_DEPTH), report, Result)
        if result is not None:
            return result

    move = next(board.generate_legal_moves())
    score, depth, pv = 0, 0, (move,)
    for target in range(1, min(max_depth, MAX_DEPTH) + 1):
        try:
            score, pv = engine.visit(board, target, -INF, INF, 0, ())
        except SearchStopped:
            break
        move, depth = pv[0], target
        if report:
            report(Result(move, score, depth, engine.nodes, monotonic() - engine.start, pv))
        if abs(score) >= MATE_THRESHOLD:
            break
    return Result(move, score, depth, engine.nodes, monotonic() - engine.start, pv)


# Preserve the original Python entry points. The board determines whose turn it is.
def nextMove(board, color):
    return search(board, use_book=True).move


def iterativeDeepening(board, color, max_time):
    return search(board, seconds=max_time).move


def minimax(depth, board, alpha, beta):
    """Compatibility wrapper with a White-relative score and search window."""
    engine = Search(None, Event(), None)
    if board.turn == chess.WHITE:
        return engine.visit(board, depth, alpha, beta, 0, ())[0]
    return -engine.visit(board, depth, -beta, -alpha, 0, ())[0]
