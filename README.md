# MishoBot

A Python chess engine by Mishari Alhussain. Play in a terminal or connect a UCI chess GUI. MishoBot uses [python-chess](https://github.com/niklasf/python-chess) for chess rules and Polyglot book access. The search and evaluation run in this repository.

## Play

Use Python 3.10 or newer. From the repository root on macOS or Linux, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python main.py --color w --time 1
```

On Windows, create the environment with `py -m venv .venv` and activate it in PowerShell with `.venv\Scripts\Activate.ps1`.

Enter moves in SAN (`Nf3`, `O-O`, `exd8=Q`) or coordinate notation (`g1f3`). Type `undo` to take back your last move and the reply, `resign` to concede, or `quit` to exit. The board faces your side. Uppercase letters are White.

Run `python main.py` to choose a color interactively. The default budget is five seconds per engine move. Use `--color b` to play Black or `--no-book` to make the engine search from move one. Terminal games take a draw when the current position reaches threefold repetition or the fifty-move threshold.

## Connect a chess GUI

Choose the virtual environment's Python executable as the engine command and the absolute path to `uci.py` as its argument. To try the protocol directly, run `python uci.py` and enter these lines one at a time.

```text
uci
isready
position startpos moves e2e4 e7e5
go depth 3
```

Each completed depth reports a score from the side to move, nodes visited, elapsed milliseconds, nodes per second, and the principal variation (the line the engine expects). Wait for `bestmove` before starting another search. A finished game returns `bestmove 0000`.

| Command | Behavior |
| --- | --- |
| `position fen <six fields> moves ...` | Start from a FEN and optionally replay legal moves. |
| `go movetime 500` | Budget 500 milliseconds for this move. |
| `go wtime 60000 btime 60000 winc 1000 binc 1000` | Allocate time from the active clock and increment. Optional `movestogo` defaults to 30. |
| `go depth 4` or `go nodes 50000` | Search to a depth or node limit without the book. |
| `go infinite` then `stop` | Analyze without the book until stopped. |
| `setoption name OwnBook value false` | Disable the opening book for timed play. |
| `ucinewgame` or `quit` | Reset the game or exit. |

## Inside the engine

- [Search](search.py) uses iterative deepening and negamax with alpha-beta pruning. It tries a cached move first, prioritizes promotions and captures, and remembers quiet moves that caused cutoffs. A per-search table holds up to 50,000 positions. Scores are reused only with matching reversible search history.
- **Tactical continuations** matter when a search ends halfway through an exchange. In the [poisoned rook test](tests/test_search.py), White can take a rook with `Qxd5`, but `...exd5` wins the queen. Quiescence search examines recaptures and promotions even at depth one. It searches all legal evasions in check. The normal extension limit is 12 plies.
- [Evaluation](evaluate.py) combines material and PeSTO-derived piece-square tables. The relative weight of middlegame and endgame scores changes as pieces leave the board. Mate scores prefer quicker wins and longer defenses.
- **Time control** uses a monotonic clock checked at each node. If interrupted, the engine returns the last completed iteration or a legal fallback. Process scheduling and I/O can add latency.
- [Opening books](books/) include `human.bin` (default), `computer.bin`, and `pecg_book.bin`. The engine picks a weighted move from the default book and searches normally if the file or position is missing.

## Test and benchmark

```sh
python -m unittest discover -s tests -v
python bench.py --depth 3
```

The tests cover tactical positions, game outcomes, interrupted searches, and a live UCI session. The benchmark disables the book and searches four fixed positions. Compare the same depth on the same machine. Node counts include quiescence and earlier iterations. Speed alone does not establish playing strength. MishoBot has no measured Elo rating.
