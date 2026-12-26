"""Clean bridge wrapping the pre-compiled BitBully Connect 4 solver.

Scoring convention (verified against ``bitbully.BitBully.score_all_moves``):
- ``bitbully`` returns scores directly from the perspective of the player to
  move (NOT negated):
  - Positive score: forced win for ``current_player`` (higher = faster win).
  - Zero score: forced draw with perfect play.
  - Negative score: forced loss for ``current_player`` (less negative = slower
    loss; more negative = faster loss).
- ``bitbully`` uses 0-indexed columns (``0..6``). This bridge translates both
  inputs and outputs to 1-indexed columns (``1..7``).
"""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Any

from bitbully import BitBully, Board as BitBullyBoard

from backend.board import Board


def describe_solver_score(score: int | None, plies_played: int) -> dict[str, Any]:
    """Translate an exact BitBully score into a concise, jargon-free summary.

    BitBully scores are from the perspective of the player about to move:
    - Player 1 winning with score s > 0 finishes on move ``43 - 2*s``.
    - Player 2 winning with score s > 0 finishes on move ``44 - 2*s``.
    - Negative score s < 0 means the opponent (the other player) wins on
      ``43 - 2*|s|`` (if opponent is P1) or ``44 - 2*|s|`` (if opponent is P2).
    """
    if score is None:
        return {
            "score": None,
            "formatted": "--",
            "outcome": "terminal",
            "horizon": "terminal",
            "moves_to_end": None,
            "plain_label": "Game over",
        }
    if score == 0:
        return {
            "score": 0,
            "formatted": "0",
            "outcome": "draw",
            "horizon": "draw",
            "moves_to_end": None,
            "plain_label": "Even position (best play draws)",
        }

    is_p1_to_move = (plies_played % 2) == 0
    if score > 0:
        win_move_total = (43 if is_p1_to_move else 44) - 2 * score
        moves_remaining_total = max(1, win_move_total - plies_played)
        moves_to_end = max(1, (moves_remaining_total + 1) // 2)
        if moves_to_end == 1:
            horizon = "immediate"
            plain = "Immediate win available"
        elif moves_to_end <= 5:
            horizon = "short"
            plain = f"Forced win in {moves_to_end} moves"
        else:
            horizon = "long"
            plain = f"Long-term winning edge ({moves_to_end} moves out)"
        return {
            "score": int(score),
            "formatted": f"+{int(score)}",
            "outcome": "win",
            "horizon": horizon,
            "moves_to_end": moves_to_end,
            "plain_label": plain,
        }

    # score < 0: opponent wins
    opp_is_p1 = not is_p1_to_move
    win_move_total = (43 if opp_is_p1 else 44) - 2 * abs(score)
    moves_remaining_total = max(2, win_move_total - plies_played)
    moves_to_end = max(1, moves_remaining_total // 2)
    if moves_to_end == 1:
        horizon = "immediate"
        plain = "Opponent wins next turn"
    elif moves_to_end <= 5:
        horizon = "short"
        plain = f"Opponent forces win in {moves_to_end} moves"
    else:
        horizon = "long"
        plain = f"Long-term edge for opponent ({moves_to_end} moves out)"
    return {
        "score": int(score),
        "formatted": str(int(score)),
        "outcome": "loss",
        "horizon": horizon,
        "moves_to_end": moves_to_end,
        "plain_label": plain,
    }


class SolverBridge:
    """Wraps ``bitbully.BitBully`` behind a strict, 1-indexed analysis API."""

    def __init__(self, opening_book: str | None = "default") -> None:
        self._solver = BitBully(opening_book=opening_book)
        self.opening_book_type: str | None = self._solver.opening_book_type
        self.is_book_loaded: bool = bool(self._solver.is_book_loaded())
        self._analyze_cached = lru_cache(maxsize=4096)(self._analyze_uncached)

    def _analyze_uncached(self, move_history: str) -> dict[str, Any]:
        board = Board.from_move_string(move_history)
        legal_moves = board.legal_moves()

        start = time.perf_counter()

        if board.is_terminal:
            solve_time_ms = (time.perf_counter() - start) * 1000.0
            outcome = "draw" if board.winner == "draw" else "loss"
            return {
                "move_history": board.move_history,
                "current_player": board.current_player,
                "legal_moves": [],
                "column_scores": {},
                "best_moves": [],
                "best_score": None,
                "position_outcome": outcome,
                "solve_time_ms": solve_time_ms,
            }

        bb_board = BitBullyBoard([int(ch) - 1 for ch in board.move_history])
        raw_scores: dict[int, int] = self._solver.score_all_moves(bb_board)
        solve_time_ms = (time.perf_counter() - start) * 1000.0

        # Translate 0-indexed BitBully columns (0..6) to 1-indexed (1..7)
        # BitBully already returns scores from the perspective of current_player.
        column_scores: dict[int, int] = {
            col_0 + 1: int(score)
            for col_0, score in sorted(raw_scores.items())
            if (col_0 + 1) in legal_moves
        }

        best_score = max(column_scores.values())
        best_moves = [
            col for col in legal_moves if column_scores[col] == best_score
        ]

        if best_score > 0:
            position_outcome = "win"
        elif best_score == 0:
            position_outcome = "draw"
        else:
            position_outcome = "loss"

        return {
            "move_history": board.move_history,
            "current_player": board.current_player,
            "legal_moves": legal_moves,
            "column_scores": column_scores,
            "best_moves": best_moves,
            "best_score": best_score,
            "position_outcome": position_outcome,
            "solve_time_ms": solve_time_ms,
        }

    def analyze_position(self, move_history: str) -> dict[str, Any]:
        """Analyze a Connect 4 position given its 1-indexed move history string.

        Results are memoized in an LRU cache (maxsize=4096) and returned as a
        fresh copy so callers cannot mutate cached entries.

        Returns a dict matching the Phase 1 contract:
            {
                "move_history": str,
                "current_player": int,           # 1 or 2
                "legal_moves": list[int],        # 1-indexed playable columns
                "column_scores": dict[int, int], # {col_1_indexed: exact_score}
                "best_moves": list[int],         # legal cols tied for best_score
                "best_score": int | None,        # max score, or None if terminal
                "position_outcome": str,         # "win", "draw", or "loss"
                "solve_time_ms": float,
            }
        """
        cached = self._analyze_cached(move_history)
        return {
            "move_history": cached["move_history"],
            "current_player": cached["current_player"],
            "legal_moves": list(cached["legal_moves"]),
            "column_scores": dict(cached["column_scores"]),
            "best_moves": list(cached["best_moves"]),
            "best_score": cached["best_score"],
            "position_outcome": cached["position_outcome"],
            "solve_time_ms": cached["solve_time_ms"],
        }

    def get_principal_variation(self, move_history: str, max_plies: int = 4) -> list[int]:
        """Return up to ``max_plies`` optimal 1-indexed continuation moves."""
        if max_plies <= 0:
            return []

        pv: list[int] = []
        current_history = move_history

        for _ in range(max_plies):
            board = Board.from_move_string(current_history)
            if board.is_terminal:
                break
            analysis = self.analyze_position(current_history)
            best_moves = analysis["best_moves"]
            if not best_moves:
                break
            next_col = best_moves[0]
            pv.append(next_col)
            current_history += str(next_col)

        return pv
