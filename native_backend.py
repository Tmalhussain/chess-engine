"""Optional C++ search. All arguments, including board history, are per call."""

from ctypes import CDLL, CFUNCTYPE, POINTER, c_char_p, c_int, c_uint64
from pathlib import Path
from time import monotonic

import chess

from evaluate import mg_tables, eg_tables, mg_value, eg_value

_CALLBACK = CFUNCTYPE(c_int, c_int, c_int, c_uint64, c_char_p)
_MAX = (1 << 64) - 1
_TABLES = (c_int * 768)(*(
    values[piece] + tables[piece][square ^ 56]
    for tables, values in ((mg_tables, mg_value), (eg_tables, eg_value))
    for piece in chess.PIECE_TYPES for square in chess.SQUARES
))


def _load():
    path = Path(__file__).resolve().parent / "native" / "misho.so"
    if not path.exists():
        return None
    function = CDLL(str(path)).misho_search
    function.argtypes = [c_char_p, c_char_p, POINTER(c_int), c_int, c_uint64, _CALLBACK]
    function.restype = c_uint64
    return function


_search = _load()
available = _search is not None


def run(board, engine, depth, report, result_type):
    move = next(board.generate_legal_moves())
    result = result_type(move, 0, 0, 0, 0, (move,))
    error = None

    @_CALLBACK
    def receive(level, score, nodes, line):
        nonlocal result, error
        try:
            if level:
                pv = tuple(chess.Move.from_uci(m) for m in line.decode("ascii").split())
                if not pv or pv[0] not in board.legal_moves:
                    raise ValueError("Invalid native root move")
                result = result_type(pv[0], score, level, nodes, monotonic() - engine.start, pv)
                if report:
                    report(result)
            return int(engine.stop.is_set() or
                       (engine.deadline is not None and monotonic() >= engine.deadline))
        except BaseException as exc:
            # ctypes callbacks cannot propagate exceptions through C++.
            error = exc
            return 1

    if receive(0, 0, 0, None):
        return result
    # Only reversible history can contribute to future repetition claims.
    root = board.copy(stack=board.halfmove_clock)
    moves = " ".join(m.uci() for m in root.move_stack)
    limit = _MAX if engine.node_limit is None else max(0, min(engine.node_limit, _MAX - 1))
    nodes = _search(root.root().fen().encode(), moves.encode(), _TABLES, depth, limit, receive)
    if error is not None:
        raise error
    if nodes == _MAX:
        return None
    return result_type(result.move, result.score, result.depth, nodes,
                       monotonic() - engine.start, result.pv)
