#include <algorithm>
#include <array>
#include <cstdint>
#include <sstream>
#include <vector>
#include "evaluate.hpp"

namespace misho {
constexpr int MATE = 100000;
constexpr int MAX_PLY = 140;
constexpr int MATE_BOUND = MATE - MAX_PLY;
constexpr int INF = MATE + 1;
constexpr int MATERIAL[] = {100, 320, 335, 500, 975, 20000, 0};
using Callback = int (*)(int, int, uint64_t, const char*);

struct Stopped {};
enum Bound : uint8_t { UPPER, LOWER, EXACT };

struct Entry {
    uint64_t key;
    int score;
    uint16_t move;
    uint8_t depth;
    Bound bound;
};

struct Line {
    Move moves[MAX_PLY];
    int length;
    void prepend(Move m, const Line& child) {
        moves[0] = m;
        std::copy_n(child.moves, child.length, moves + 1);
        length = child.length + 1;
    }
};

class Search {
    Board board;
    Evaluation evaluate;
    Callback callback;
    uint64_t limit;
    // A fresh 8 MiB table per request avoids carrying scores between games.
    std::vector<Entry> table = std::vector<Entry>(1 << 19);
    Move killers[MAX_PLY][2]{};
    int history[2][64][64]{};
    Line lines[MAX_PLY];
    uint64_t nodes = 0;

    void tick() {
        if (nodes == limit || ((nodes & 511) == 0 && callback(0, 0, nodes, nullptr)))
            throw Stopped{};
        ++nodes;
    }

    static int relativeMate(int score, int offset) {
        if (score >= MATE_BOUND) return score + offset;
        if (score <= -MATE_BOUND) return score - offset;
        return score;
    }

    int priority(Move m, Move preferred, int ply) const {
        if (m == preferred) return 32000;
        int victim = MATERIAL[board.getCapturing<PieceType>(m)];
        if (m.typeOf() == Move::PROMOTION)
            return 18000 + MATERIAL[m.promotionType()] + victim;
        if (victim) {
            int attacker = MATERIAL[board.at<PieceType>(m.from())];
            int order = 10000 + 5 * victim - std::min(1000, attacker);
            if (attacker < 20000 && attacker > victim + 75 &&
                board.isAttacked(m.to(), ~board.sideToMove())) order -= 17000;
            return order;
        }
        if (m == killers[ply][0]) return 8000;
        if (m == killers[ply][1]) return 7900;
        return history[board.sideToMove()][m.from().index()][m.to().index()];
    }

    void reward(Move m, int depth, int ply) {
        if (killers[ply][0] != m) {
            killers[ply][1] = killers[ply][0];
            killers[ply][0] = m;
        }
        int& h = history[board.sideToMove()][m.from().index()][m.to().index()];
        int bonus = std::min(1000, 12 * depth * depth);
        h += bonus - bonus * h / 7000;
    }

    int visit(int depth, int alpha, int beta, int ply, bool allowNull) {
        tick();
        lines[ply].length = 0;
        const bool check = board.inCheck();
        if (ply && (board.isHalfMoveDraw() || board.isRepetition() || board.isInsufficientMaterial())) {
            if (check && !movegen::anylegalmoves(board)) return -MATE + ply;
            return 0;
        }
        if (ply == MAX_PLY - 1) {
            if (!movegen::anylegalmoves(board)) return check ? -MATE + ply : 0;
            return evaluate(board);
        }

        const bool pv = beta - alpha > 1;
        const int initialAlpha = alpha;
        const bool quietSearch = depth <= 0 && !check;
        const bool repeated = ply && board.halfMoveClock() >= 4 && board.isRepetition(1);
        const uint64_t key = board.hash() ^ (board.halfMoveClock() * 0x9e3779b97f4a7c15ULL);
        Entry& entry = table[key & (table.size() - 1)];
        Move preferred = Move::NO_MOVE;
        if (depth > 0 && entry.key == key && entry.depth) {
            preferred = Move(entry.move);
            int score = relativeMate(entry.score, -ply);
            if (!pv && !repeated && entry.depth >= depth &&
                (entry.bound == EXACT || (entry.bound == LOWER && score >= beta) ||
                 (entry.bound == UPPER && score <= alpha))) return score;
        }

        int best = -INF;
        Movelist moves;
        if (quietSearch) {
            if (!movegen::anylegalmoves(board)) return 0;
            best = evaluate(board);
            if (best >= beta || depth <= -16) return best;
            alpha = std::max(alpha, best);
            // Generate quiet promotions too, including underpromotions.
            const auto seventh = board.sideToMove() == Color::WHITE ? 0xffULL << 48 : 0xff00ULL;
            if (board.pieces(PieceType::PAWN, board.sideToMove()).getBits() & seventh)
                movegen::legalmoves(moves, board);
            else
                movegen::legalmoves<movegen::MoveGenType::CAPTURE>(moves, board);
        } else {
            movegen::legalmoves(moves, board);
            if (moves.empty()) return check ? -MATE + ply : 0;
            // Null move pruning is disabled in check, on PV nodes and in
            // sparse endings where being forced to move can lose the game.
            if (depth >= 3 && !pv && allowNull && !check && !repeated &&
                board.halfMoveClock() < 90 &&
                (board.us(board.sideToMove()) & ~board.pieces(PieceType::KING, PieceType::PAWN)).count() >= 2 &&
                evaluate(board) >= beta && std::abs(beta) < MATE_BOUND) {
                board.makeNullMove();
                int score = -visit(depth - 3 - depth / 5, -beta, 1 - beta, ply + 1, false);
                board.unmakeNullMove();
                if (score >= beta) return beta;
            }
        }

        for (auto& m : moves) m.setScore(priority(m, preferred, ply));
        Move bestMove = Move::NO_MOVE;
        int searched = 0;
        for (auto it = moves.begin(); it != moves.end(); ++it) {
            // Select lazily: a cutoff often leaves most moves unordered.
            auto pick = std::max_element(it, moves.end(), [](Move a, Move b) {
                return a.score() < b.score();
            });
            std::iter_swap(it, pick);
            Move move = *it;
            bool quiet = !board.isCapture(move) && move.typeOf() != Move::PROMOTION;
            if (quietSearch && quiet) continue;

            board.makeMove<true>(move);
            int nextDepth = depth - 1;
            int score;
            if (!searched) {
                score = -visit(nextDepth, -beta, -alpha, ply + 1, true);
            } else {
                int reduction = 0;
                if (depth >= 3 && searched >= 4 && quiet && !check && !board.inCheck() &&
                    move.score() < 7900 && move.typeOf() != Move::CASTLING)
                    reduction = 1 + (searched >= 10 && depth >= 5 && !pv);

                // Principal variation search. Verify a promising reduced
                // move at full depth before accepting a cutoff.
                score = -visit(nextDepth - reduction, -alpha - 1, -alpha, ply + 1, true);
                if (reduction && score > alpha)
                    score = -visit(nextDepth, -alpha - 1, -alpha, ply + 1, true);
                if (score > alpha && score < beta)
                    score = -visit(nextDepth, -beta, -alpha, ply + 1, true);
            }
            board.unmakeMove(move);
            ++searched;
            if (score > best) {
                best = score;
                bestMove = move;
                lines[ply].prepend(move, lines[ply + 1]);
            }
            alpha = std::max(alpha, best);
            if (alpha >= beta) {
                if (depth > 0 && quiet) reward(move, depth, ply);
                break;
            }
        }
        if (depth > 0 && !repeated) {
            Bound bound = best <= initialAlpha ? UPPER : best >= beta ? LOWER : EXACT;
            entry = {key, relativeMate(best, ply), bestMove.move(), uint8_t(depth), bound};
        }
        return best;
    }

public:
    Search(const int* data, Callback cb, uint64_t maxNodes)
        : evaluate(data), callback(cb), limit(maxNodes) {}

    uint64_t run(const char* fen, const char* historyMoves, int maxDepth) {
        if (!board.setFen(fen)) return UINT64_MAX;
        std::istringstream stream(historyMoves);
        std::string token;
        while (stream >> token) {
            Move m = uci::uciToMove(board, token);
            if (!board.isLegal(m)) return UINT64_MAX;
            board.makeMove<true>(m);
        }
        int last = 0;
        try {
            for (int depth = 1; depth <= maxDepth; ++depth) {
                int window = depth < 4 ? INF : 40;
                int score;
                for (;;) {
                    int alpha = std::max(-INF, last - window);
                    int beta = std::min(INF, last + window);
                    score = visit(depth, alpha, beta, 0, true);
                    if (score > alpha && score < beta) break;
                    window *= 2;
                }
                last = score;
                std::string pv;
                for (int i = 0; i < lines[0].length; ++i) {
                    if (i) pv += ' ';
                    pv += uci::moveToUci(lines[0].moves[i]);
                }
                if (callback(depth, score, nodes, pv.c_str()) || std::abs(score) >= MATE_BOUND)
                    break;
            }
        } catch (const Stopped&) {
            // The board is private to this request. Only complete iterations
            // have reached the caller, so an interrupted line can be discarded.
        }
        return nodes;
    }
};
}  // namespace misho

extern "C" uint64_t misho_search(const char* fen, const char* moves, const int* tables,
                                 int depth, uint64_t limit, misho::Callback callback) noexcept {
    try {
        return misho::Search(tables, callback, limit).run(fen, moves, depth);
    } catch (...) {
        return UINT64_MAX;
    }
}
