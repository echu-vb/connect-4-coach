"""Verification tests for the 4-tier bot ladder (backend/bots.py)."""

from __future__ import annotations

import pytest

from backend.board import Board
from backend.bots import choose_bot_move
from backend.solver_bridge import SolverBridge

DIFFICULTIES = ("beginner", "club", "strong", "perfect")


@pytest.fixture(scope="module")
def solver() -> SolverBridge:
    return SolverBridge()


@pytest.mark.parametrize("difficulty", DIFFICULTIES)
@pytest.mark.parametrize("move_history", ["", "443526", "172737", "17273"])
def test_all_difficulties_return_legal_moves(
    solver: SolverBridge, difficulty: str, move_history: str
) -> None:
    board = Board.from_move_string(move_history)
    result = choose_bot_move(move_history, difficulty, solver, seed=42)
    assert result["difficulty"] == difficulty
    assert result["col"] in board.legal_moves()
    assert isinstance(result["reason_tag"], str) and result["reason_tag"]


@pytest.mark.parametrize("difficulty", ("club", "strong", "perfect"))
def test_stronger_bots_never_miss_immediate_win(
    solver: SolverBridge, difficulty: str
) -> None:
    for seed in range(10):
        result = choose_bot_move("172737", difficulty, solver, seed=seed)
        assert result["col"] == 4


@pytest.mark.parametrize("difficulty", ("club", "strong", "perfect"))
def test_stronger_bots_never_miss_mandatory_block(
    solver: SolverBridge, difficulty: str
) -> None:
    for seed in range(10):
        result = choose_bot_move("17273", difficulty, solver, seed=seed)
        assert result["col"] == 4


@pytest.mark.parametrize("difficulty", DIFFICULTIES)
def test_seed_reproducibility(solver: SolverBridge, difficulty: str) -> None:
    r1 = choose_bot_move("443526", difficulty, solver, seed=12345)
    r2 = choose_bot_move("443526", difficulty, solver, seed=12345)
    assert r1 == r2


def test_unknown_difficulty_raises(solver: SolverBridge) -> None:
    with pytest.raises(ValueError):
        choose_bot_move("", "grandmaster", solver, seed=0)
