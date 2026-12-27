"""Run reproducible, book-free searches without a chess GUI."""

import argparse

import chess

from search import MAX_DEPTH, search

POSITIONS = {
    "start": chess.STARTING_FEN,
    "middlegame": "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
    "poisoned rook": "6k1/8/4p3/3r4/8/8/8/3Q2K1 w - - 0 1",
    "rook ending": "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--depth", type=int, default=3, help="full-width depth in plies")
    args = parser.parse_args()
    if not 1 <= args.depth <= MAX_DEPTH:
        parser.error(f"expected depth between 1 and {MAX_DEPTH}")

    print("Position       Depth     Nodes      Time    Nodes/s  Principal variation")
    for name, fen in POSITIONS.items():
        board = chess.Board(fen)
        result = search(board, seconds=None, max_depth=args.depth)
        nps = result.nodes / max(0.001, result.seconds)
        print(f"{name:14} {result.depth:5} {result.nodes:9} {result.seconds:8.3f}s "
              f"{nps:9.0f}  {board.variation_san(result.pv)}", flush=True)


if __name__ == "__main__":
    main()
