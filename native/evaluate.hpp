#pragma once

#include <algorithm>
#include <cstdlib>
#include "chess.hpp"

namespace misho {
using namespace chess;

// The caller supplies the original PeSTO tables from evaluate.py, including
// material, in [phase][piece type][square] order starting at White's a1.
class Evaluation {
    const int* tables;
    static constexpr uint64_t fileA = 0x0101010101010101ULL;
    static constexpr int phaseWeight[] = {0, 1, 1, 2, 4, 0};
    static constexpr int passerBonus[] = {0, 0, 6, 15, 31, 58, 98, 0};

    static int distance(int a, int b) {
        return std::max(std::abs(a / 8 - b / 8), std::abs(a % 8 - b % 8));
    }

public:
    explicit Evaluation(const int* data) : tables(data) {}

    int operator()(const Board& b) const {
        int mg = 0, eg = 0, phase = 0;
        for (int side : {0, 1}) {
            Color us(side);
            int sign = side ? -1 : 1;
            auto pawns = b.pieces(PieceType::PAWN, us);
            auto enemy = b.pieces(PieceType::PAWN, ~us);
            const auto own = b.us(us);
            const auto zone = attacks::king(b.kingSq(~us));
            int pressure = 0, attackers = 0;
            if (b.pieces(PieceType::BISHOP, us).count() >= 2) {
                mg += sign * 28;
                eg += sign * 42;
            }
            for (int pt = 0; pt < 6; ++pt) {
                auto pieces = b.pieces(PieceType(static_cast<PieceType::underlying>(pt)), us);
                phase += phaseWeight[pt] * pieces.count();
                while (pieces) {
                    int sq = pieces.pop();
                    int orient = side ? sq ^ 56 : sq;
                    int index = pt * 64 + orient;
                    mg += sign * tables[index];
                    eg += sign * tables[384 + index];
                    const uint64_t file = fileA << (sq % 8);
                    if (pt == 0) {
                        int rank = orient / 8;
                        uint64_t neighbors = ((file & ~fileA) >> 1) | ((file & ~(fileA << 7)) << 1);
                        // Exclude the current rank before shifting toward promotion.
                        uint64_t ahead = side ? ((1ULL << (sq / 8 * 8)) - 1)
                                              : ((~0ULL << (sq / 8 * 8)) << 8);
                        if (!(neighbors & pawns.getBits())) {
                            mg -= sign * 12;
                            eg -= sign * 10;
                        }
                        if (file & ahead & pawns.getBits()) {
                            mg -= sign * 11;
                            eg -= sign * 19;
                        } else if (!((neighbors | file) & ahead & enemy.getBits())) {
                            int target = sq + (side ? -8 : 8);
                            int race = distance(target, b.kingSq(~us).index()) -
                                       distance(target, b.kingSq(us).index());
                            mg += sign * passerBonus[rank] / 3;
                            eg += sign * (passerBonus[rank] + race * rank);
                        }
                        continue;
                    }
                    if (pt == 5) {
                        mg += sign * 9 * (attacks::king(sq) & pawns).count();
                        continue;
                    }

                    Bitboard control(0ULL);
                    if (pt == 1) control = attacks::knight(sq);
                    if (pt == 2) control = attacks::bishop(sq, b.occ());
                    if (pt == 3) {
                        control = attacks::rook(sq, b.occ());
                        if (!(file & pawns.getBits()))
                            mg += sign * ((file & enemy.getBits()) ? 11 : 23);
                    }
                    if (pt == 4) control = attacks::queen(sq, b.occ());
                    int mobility = (control & ~own).count();
                    constexpr int baseline[] = {0, 4, 6, 7, 12};
                    constexpr int weight[] = {0, 4, 4, 2, 1};
                    int activity = (mobility - baseline[pt]) * weight[pt];
                    mg += sign * activity;
                    eg += sign * activity;
                    int hits = (control & zone).count();
                    if (hits) {
                        ++attackers;
                        pressure += hits * (pt + 2);
                    }
                }
            }
            mg += sign * pressure * std::min(attackers, 4);
        }
        phase = std::min(24, phase);
        int score = (mg * phase + eg * (24 - phase)) / 24;
        return (b.sideToMove() == Color::WHITE ? score : -score) + 10;
    }
};
}  // namespace misho
