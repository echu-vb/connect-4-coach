"""4-tier calibrated Connect 4 opponent ladder."""

from __future__ import annotations

import random
from typing import Any

from backend.analyzer import detect_fork_after_move, find_threats
from backend.board import Board
from backend.solver_bridge import SolverBridge

_CENTER_WEIGHTS: dict[int, float] = {
    1: 1.0,
    2: 2.0,
    3: 3.0,
    4: 4.5,
    5: 3.0,
    6: 2.0,
    7: 1.0,
}

_VALID_DIFFICULTIES = ("beginner", "club", "strong", "perfect")


def _partition_tactical_moves(
    board: Board,
) -> tuple[list[int], list[int], list[int], list[int]]:
    """Return ``(immediate_wins, mandatory_blocks, safe_moves, fork_moves)``."""
    player = board.current_player
    opponent = 3 - player
    legal_moves = board.legal_moves()

    player_threats = find_threats(board, player)
    opp_threats = find_threats(board, opponent)

    immediate_wins = sorted({t["col"] for t in player_threats if t["playable_now"]})
    mandatory_blocks = sorted({t["col"] for t in opp_threats if t["playable_now"]})

    safe_moves: list[int] = []
    fork_moves: list[int] = []
    for col in legal_moves:
        after = board.clone()
        after.play(col)
        if after.is_terminal:
            safe_moves.append(col)
            continue
        opp_has_win = any(t["playable_now"] for t in find_threats(after, opponent))
        if not opp_has_win:
            safe_moves.append(col)
            if detect_fork_after_move(board, col, player)["is_fork"]:
                fork_moves.append(col)

    return immediate_wins, mandatory_blocks, safe_moves, fork_moves


def _weighted_center_choice(rng: random.Random, cols: list[int]) -> int:
    weights = [_CENTER_WEIGHTS.get(c, 1.0) for c in cols]
    return rng.choices(cols, weights=weights, k=1)[0]


def choose_bot_move(
    move_history: str,
    difficulty: str,
    solver: SolverBridge,
    seed: int | None = None,
) -> dict[str, Any]:
    """Select a move for the given ``difficulty`` tier."""
    if difficulty not in _VALID_DIFFICULTIES:
        raise ValueError(
            f"Unknown difficulty {difficulty!r}; expected one of {_VALID_DIFFICULTIES}."
        )

    board = Board.from_move_string(move_history)
    if board.is_terminal:
        raise ValueError("Cannot choose a bot move on a terminal board.")

    legal_moves = board.legal_moves()
    rng = random.Random(seed)

    if difficulty == "perfect":
        analysis = solver.analyze_position(move_history)
        col = rng.choice(analysis["best_moves"])
        return {"col": col, "difficulty": difficulty, "reason_tag": "optimal"}

    immediate_wins, mandatory_blocks, safe_moves, fork_moves = _partition_tactical_moves(board)

    if difficulty == "beginner":
        if immediate_wins and rng.random() < 0.85:
            return {"col": rng.choice(immediate_wins), "difficulty": difficulty, "reason_tag": "immediate_win"}
        if mandatory_blocks and rng.random() < 0.70:
            return {"col": rng.choice(mandatory_blocks), "difficulty": difficulty, "reason_tag": "mandatory_block"}
        pool = legal_moves
        if safe_moves and len(safe_moves) < len(legal_moves) and rng.random() < 0.50:
            pool = safe_moves
        col = _weighted_center_choice(rng, pool)
        return {"col": col, "difficulty": difficulty, "reason_tag": "casual_center"}

    if difficulty == "club":
        if immediate_wins:
            return {"col": rng.choice(immediate_wins), "difficulty": difficulty, "reason_tag": "immediate_win"}
        if mandatory_blocks:
            return {"col": rng.choice(mandatory_blocks), "difficulty": difficulty, "reason_tag": "mandatory_block"}
        if fork_moves:
            return {"col": rng.choice(fork_moves), "difficulty": difficulty, "reason_tag": "fork"}
        analysis = solver.analyze_position(move_history)
        pool = safe_moves if safe_moves else legal_moves
        scores = analysis["column_scores"]
        min_score = min(scores[c] for c in pool)
        # Mildly favor stronger scores while still allowing occasional positional errors
        weights = [(scores[c] - min_score) + 2.0 + 0.25 * _CENTER_WEIGHTS.get(c, 1.0) for c in pool]
        col = rng.choices(pool, weights=weights, k=1)[0]
        return {"col": col, "difficulty": difficulty, "reason_tag": "club_weighted"}

    # difficulty == "strong"
    if immediate_wins:
        return {"col": rng.choice(immediate_wins), "difficulty": difficulty, "reason_tag": "immediate_win"}
    if mandatory_blocks:
        return {"col": rng.choice(mandatory_blocks), "difficulty": difficulty, "reason_tag": "mandatory_block"}

    analysis = solver.analyze_position(move_history)
    best_moves = analysis["best_moves"]
    pool = safe_moves if safe_moves else legal_moves

    # Distinct second-best safe move tier
    best_set = set(best_moves)
    non_best_safe = sorted(
        [c for c in pool if c not in best_set],
        key=lambda c: (-analysis["column_scores"][c], c),
    )

    if non_best_safe and rng.random() >= 0.75:
        second_score = analysis["column_scores"][non_best_safe[0]]
        second_tier = [c for c in non_best_safe if analysis["column_scores"][c] == second_score]
        return {"col": rng.choice(second_tier), "difficulty": difficulty, "reason_tag": "second_best"}

    return {"col": rng.choice(best_moves), "difficulty": difficulty, "reason_tag": "optimal"}
