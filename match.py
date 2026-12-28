"""Paired-opening match for the MishoBot search branch. Run from the repo root."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import random
import shutil
import sys

import chess
import chess.engine
import chess.pgn
import chess.polyglot

LEVELS = (1900, 2150, 2400)
SHARDS = 8
SECONDS = 0.5
PAIRS = 48
BOOK = Path(__file__).resolve().parent / "books" / "human.bin"


def openings():
    rng = random.Random(27012027)
    seen = set()
    lines = []
    with chess.polyglot.open_reader(BOOK) as reader:
        for _ in range(10000):
            board = chess.Board()
            try:
                for _ in range(8):
                    board.push(reader.weighted_choice(board, random=rng).move)
            except IndexError:
                continue
            key = board.epd()
            if key in seen or board.is_game_over():
                continue
            seen.add(key)
            lines.append(tuple(board.move_stack))
            if len(lines) == PAIRS:
                return lines
    raise RuntimeError("Could not sample enough distinct book positions")


def play(task):
    pair, line, color, stockfish = task
    baseline = stockfish == "baseline"
    rating = 0 if baseline else LEVELS[pair % len(LEVELS)]
    opponent_command = [sys.executable, "baseline/uci.py"] if baseline else stockfish
    board = chess.Board()
    for move in line:
        board.push(move)
    name = f"pair-{pair:02d}-{'white' if color else 'black'}"
    with chess.engine.SimpleEngine.popen_uci([sys.executable, "uci.py"], timeout=15) as bot, \
            chess.engine.SimpleEngine.popen_uci(opponent_command, timeout=15) as sf:
        if not baseline:
            sf.configure({"Threads": 1, "Hash": 16, "UCI_LimitStrength": True, "UCI_Elo": rating})
        sf_name = sf.id["name"]
        while board.ply() < 300:
            if board.is_game_over() or board.is_repetition(3) or board.is_fifty_moves():
                break
            player = bot if board.turn == color else sf
            reply = player.play(board, chess.engine.Limit(time=SECONDS))
            if reply.move not in board.legal_moves:
                raise ValueError(f"Illegal move at {board.fen()}")
            board.push(reply.move)
        bot.quit()
        sf.quit()
    outcome = board.outcome(claim_draw=True)
    winner = outcome.winner if outcome else None
    result = outcome.result() if outcome else "1/2-1/2"
    reason = outcome.termination.name if outcome else "PLY_LIMIT"
    score = 0.5 if winner is None else int(winner == color)
    game = chess.pgn.Game.from_board(board)
    opponent = "Python MishoBot" if baseline else f"{sf_name} UCI_Elo {rating}"
    game.headers.update(Event="MishoBot paired benchmark", Round=str(pair + 1),
                        White="MishoBot" if color else opponent,
                        Black=opponent if color else "MishoBot", Result=result,
                        Termination=reason, TimeControl="0.5 seconds per move")
    Path(f"games/{name}.pgn").write_text(str(game) + "\n", encoding="utf-8")
    row = dict(pair=pair, white=color, rating=rating, score=score, plies=board.ply(),
               reason=reason, opponent=sf_name, opening=" ".join(m.uci() for m in line))
    print("GAME_DATA " + json.dumps(row), flush=True)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shard", type=int, required=True, choices=range(SHARDS + 2))
    parser.add_argument("--stockfish", default=shutil.which("stockfish") or "/usr/games/stockfish")
    args = parser.parse_args()
    Path("games").mkdir(exist_ok=True)
    lines = openings()
    opponent = args.stockfish if args.shard < SHARDS else "baseline"
    indices = range(args.shard % SHARDS, PAIRS, SHARDS)
    tasks = [(n, lines[n], color, opponent)
             for n in indices
             for color in (chess.WHITE, chess.BLACK)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(play, tasks))
    Path(f"games/scores-{args.shard}.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    main()
