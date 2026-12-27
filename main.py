"""Play MishoBot in the terminal."""

import argparse
import math

import chess

from search import search


def display(board, human):
    files = list(chess.FILE_NAMES)
    ranks = list(range(8, 0, -1))
    if human == chess.BLACK:
        files.reverse()
        ranks.reverse()
    print()
    for rank in ranks:
        row = []
        for file in files:
            piece = board.piece_at(chess.parse_square(f"{file}{rank}"))
            row.append(piece.symbol() if piece else ".")
        print(rank, " ".join(row))
    print(" ", " ".join(files))


def outcome_text(outcome, human):
    reason = outcome.termination.name.lower().replace("_", " ")
    if outcome.winner is None:
        return f"Draw by {reason} ({outcome.result()})."
    result = "You win" if outcome.winner == human else "MishoBot wins"
    return f"{result} by {reason} ({outcome.result()})."


def play(human, seconds, use_book):
    board = chess.Board()
    print("Enter a move (e4, Nf3, O-O or e2e4), undo, resign or quit.")
    while True:
        display(board, human)
        outcome = board.outcome()
        if outcome:
            print(outcome_text(outcome, human))
            return
        if board.is_repetition(3) or board.is_fifty_moves():
            print(outcome_text(board.outcome(claim_draw=True), human))
            return
        if board.turn != human:
            result = search(board, seconds=seconds, use_book=use_book)
            print(f"MishoBot plays {board.san(result.move)}")
            board.push(result.move)
            continue

        if board.is_check():
            print("Check!")
        while True:
            command = input("Your move: ").strip()
            if command.lower() in ("quit", "exit", "resign"):
                if command.lower() == "resign":
                    print("MishoBot wins by resignation.")
                return
            if command.lower() == "undo":
                if len(board.move_stack) < 2:
                    print("No move to undo.")
                    continue
                board.pop()
                board.pop()
                break
            try:
                move = board.parse_san(command)
                if not move:
                    raise ValueError
            except ValueError:
                print("Enter a legal, unambiguous move such as Nf3 or g1f3.")
                continue
            board.push(move)
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--color", choices=["w", "b"])
    parser.add_argument("--time", type=float, default=5.0, help="seconds per engine move")
    parser.add_argument("--no-book", action="store_true", help="search from move one")
    args = parser.parse_args()
    if not math.isfinite(args.time) or args.time <= 0:
        parser.error("--time must be a positive number of seconds")
    color = args.color
    while color not in ("w", "b"):
        color = input("Play as White or Black (w/b)? ").strip().lower()
    play(color == "w", args.time, not args.no_book)


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print()
