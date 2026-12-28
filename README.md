# MishoBot

MishoBot is a chess engine by Mishari Alhussain with a C++17 search backend, a Python fallback, a terminal interface and UCI support. Both backends use the same opening book and piece-square tables.

## Play

For the strongest version, use Python 3.10 or newer, Make and a C++17 compiler. On macOS or Linux, run the following from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make
python main.py --color w --time 1
```

The build runs locally. Both interfaces automatically load `native/misho.so` on startup. Run `make` after changing native code and restart the engine. Use `make clean` to return to Python search. The Python version also works if you skip the build.

On Windows, use the Python fallback. Create the environment with `py -m venv .venv` and activate it in PowerShell with `.venv\Scripts\Activate.ps1`.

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

The [native search](native/search.cpp) uses principal variation search and aspiration windows. It spends less time on late quiet moves, then searches them again at full depth when they improve the score. Null-move pruning skips some unpromising branches and is disabled in check and with fewer than two non-pawn pieces besides the king on the moving side. An 8 MiB transposition table belongs to each search. The [native evaluation](native/evaluate.hpp) adds piece mobility, pawn structure, bishop pairs, rook files, king pressure and the distance of each king from passed pawns.

The [Python interface](native_backend.py) passes the position and reversible move history to C++. It returns the best move from the last completed iteration. [python-chess](https://github.com/niklasf/python-chess) handles the game and Polyglot book. Native legal move generation uses [Disservin's chess-library](https://github.com/Disservin/chess-library/tree/19b1ba5988df79135383892bd9c5131a7d2ce7b8) v0.9.13, included under its [MIT license](native/chess.hpp). Stockfish is used only as a benchmark opponent.

### Shared behavior and Python fallback

- [Python search](search.py) uses iterative deepening and negamax with alpha-beta pruning. It tries a cached move first, prioritizes promotions and captures, and remembers quiet moves that caused cutoffs. A per-search table holds up to 50,000 positions. Scores are reused only with matching reversible search history.
- **Tactical continuations** matter when a search ends halfway through an exchange. In the [poisoned rook test](tests/test_search.py), White can take a rook with `Qxd5`, but `...exd5` wins the queen. Quiescence search examines recaptures and promotions even at depth one. It searches all legal evasions in check. Outside check the extension stops at 12 extra plies in Python and 16 in C++.
- [Evaluation](evaluate.py) combines material and PeSTO-derived piece-square tables. The relative weight of middlegame and endgame scores changes as pieces leave the board. Mate scores prefer quicker wins and longer defenses.
- **Time control** uses a monotonic clock checked at each Python node or every 512 native nodes and between iterations. If interrupted, the engine returns the last completed iteration or a legal fallback. Process scheduling and I/O can add latency.
- [Opening books](books/) include `human.bin` (default), `computer.bin`, and `pecg_book.bin`. The engine picks a weighted move from the default book and searches normally if the file or position is missing.

## Test and benchmark

```sh
make test
python bench.py --depth 6
```

Without a compiler, run `python -m unittest discover -s tests -v` and `python bench.py --depth 3`. The native tests skip automatically when the shared library is absent.

The tests cover tactical positions, game outcomes, interrupted searches, and a live UCI session. The benchmark disables the book and searches four fixed positions. Compare the same depth on the same machine. Node counts include quiescence and earlier iterations. For playing strength, see the [paired match harness](https://github.com/Tmalhussain/chess-engine/blob/benchmark-mishobot-native/match.py).
