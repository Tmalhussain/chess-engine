"""Line-oriented UCI adapter for MishoBot."""

import sys
from threading import Event, Lock, Thread

import chess

from evaluate import MATE
from search import MATE_THRESHOLD, MAX_DEPTH, search


def parse_position(tokens):
    """Validate the entire command before replacing the active game."""
    if tokens[:1] == ["startpos"]:
        board = chess.Board()
        rest = tokens[1:]
    elif tokens[:1] == ["fen"] and len(tokens) >= 7:
        board = chess.Board(" ".join(tokens[1:7]))
        if not board.is_valid():
            raise ValueError("invalid FEN position")
        rest = tokens[7:]
    else:
        raise ValueError("expected startpos or a six-field FEN")
    if rest and rest[0] != "moves":
        raise ValueError("expected moves")
    for token in rest[1:]:
        if not board.push_uci(token):
            raise ValueError("null move in position")
    return board


def limits(tokens, turn):
    values = {}
    args = iter(tokens)
    for name in args:
        if name == "infinite":
            return {"seconds": None}
        if name in ("depth", "nodes", "movetime", "wtime", "btime",
                    "winc", "binc", "movestogo"):
            values[name] = max(0, int(next(args, "")))

    side = "w" if turn == chess.WHITE else "b"
    remaining = values.get(side + "time")
    if "movetime" in values:
        seconds = values["movetime"] / 1000
    elif remaining is not None:
        moves = max(1, values.get("movestogo", 30))
        budget = remaining / moves + 0.8 * values.get(side + "inc", 0)
        reserve = min(50, remaining * 0.1)
        seconds = min(remaining - reserve, budget) / 1000
    elif "depth" in values or "nodes" in values:
        seconds = None
    else:
        seconds = 5.0
    return dict(seconds=seconds, max_depth=max(1, values.get("depth", MAX_DEPTH)),
                node_limit=values.get("nodes"))


def info(result):
    score = result.score
    if abs(score) >= MATE_THRESHOLD:
        moves = (MATE - abs(score) + 1) // 2
        evaluation = f"mate {moves if score > 0 else -moves}"
    else:
        evaluation = f"cp {score}"
    pv = " ".join(move.uci() for move in result.pv)
    nps = int(result.nodes / max(0.001, result.seconds))
    return (f"info depth {result.depth} score {evaluation} nodes {result.nodes} "
            f"time {int(result.seconds * 1000)} nps {nps} pv {pv}")


class UCIEngine:
    def __init__(self):
        self.board = chess.Board()
        self.use_book = True
        self.worker = None
        self.cancel = Event()
        self.output_lock = Lock()

    def send(self, message):
        with self.output_lock:
            print(message, flush=True)

    def stop(self):
        if self.worker is not None:
            self.cancel.set()
            self.worker.join()
            self.worker = None

    def go(self, tokens):
        self.stop()
        board = self.board.copy()
        options = limits(tokens, board.turn)
        infinite = "infinite" in tokens
        book = self.use_book and not any(t in tokens for t in ("depth", "nodes", "infinite"))
        self.cancel = Event()

        def run():
            result = search(board, **options, stop=self.cancel, use_book=book,
                            report=lambda result: self.send(info(result)))
            # Analysis must stay open even if a forced mate ends search early.
            if infinite:
                self.cancel.wait()
            self.send("bestmove " + (result.move.uci() if result.move else "0000"))

        self.worker = Thread(target=run, name="search")
        self.worker.start()

    def process_command(self, command):
        tokens = command.split()
        if not tokens:
            return True
        name, args = tokens[0], tokens[1:]
        try:
            if name == "uci":
                self.send("id name MishoBot")
                self.send("id author Mishari")
                self.send("option name OwnBook type check default true")
                self.send("uciok")
            elif name == "isready":
                self.send("readyok")
            elif name == "ucinewgame":
                self.stop()
                self.board = chess.Board()
            elif name == "setoption" and [a.lower() for a in args[:3]] == ["name", "ownbook", "value"]:
                if len(args) != 4 or args[3].lower() not in ("true", "false"):
                    raise ValueError("OwnBook expects true or false")
                self.use_book = args[3].lower() == "true"
            elif name == "position":
                self.stop()
                self.board = parse_position(args)
            elif name == "go":
                self.go(args)
            elif name == "stop":
                self.stop()
            elif name == "quit":
                self.stop()
                return False
        except ValueError as error:
            self.send(f"info string {error}")
        return True


if __name__ == "__main__":
    engine = UCIEngine()
    try:
        for command in sys.stdin:
            if not engine.process_command(command):
                break
    finally:
        engine.stop()
