"""Phase 1 verification tests for Board and SolverBridge."""

from __future__ import annotations

import pytest

from backend.board import Board
from backend.solver_bridge import SolverBridge


@pytest.fixture(scope="module")
def solver() -> SolverBridge:
    return SolverBridge()


def test_empty_board_analysis(solver: SolverBridge) -> None:
    result = solver.analyze_position("")
    print(
        f"\n[empty] scores={result['column_scores']} "
        f"best={result['best_moves']} best_score={result['best_score']} "
        f"outcome={result['position_outcome']} time={result['solve_time_ms']:.2f} ms"
    )

    assert result["move_history"] == ""
    assert result["current_player"] == 1
    assert result["legal_moves"] == [1, 2, 3, 4, 5, 6, 7]
    assert set(result["column_scores"].keys()) == {1, 2, 3, 4, 5, 6, 7}
    assert result["best_moves"] == [4]
    assert result["best_score"] > 0
    assert result["position_outcome"] == "win"
    assert result["solve_time_ms"] < 1000.0


def test_immediate_win_in_one(solver: SolverBridge) -> None:
    # P1 has 1, 2, 3 on bottom row; P2 has 7, 7, 7 in col 7.
    # Playing col 4 wins immediately for P1 (higher score than blocking col 7).
    result = solver.analyze_position("172737")
    print(
        f"\n[win-in-1] scores={result['column_scores']} "
        f"best={result['best_moves']} best_score={result['best_score']} "
        f"outcome={result['position_outcome']} time={result['solve_time_ms']:.2f} ms"
    )

    assert result["current_player"] == 1
    assert result["position_outcome"] == "win"
    assert result["best_moves"] == [4]
    assert result["column_scores"][4] > 0
    for col, score in result["column_scores"].items():
        if col != 4:
            assert result["column_scores"][4] > score


def test_mandatory_block(solver: SolverBridge) -> None:
    # P1 threatens immediate horizontal win on col 4 (1, 2, 3 on bottom row).
    # It is P2's turn and P2 must play col 4 to avoid an immediate loss.
    result = solver.analyze_position("17273")
    print(
        f"\n[mandatory-block] scores={result['column_scores']} "
        f"best={result['best_moves']} best_score={result['best_score']} "
        f"outcome={result['position_outcome']} time={result['solve_time_ms']:.2f} ms"
    )

    assert result["current_player"] == 2
    assert 4 in result["best_moves"]
    assert result["column_scores"][4] >= 0
    for col, score in result["column_scores"].items():
        if col != 4:
            assert score < -10


def test_full_column_handling(solver: SolverBridge) -> None:
    # Fill column 1 with 6 discs.
    result = solver.analyze_position("111111")
    print(
        f"\n[full-col-1] legal={result['legal_moves']} "
        f"scores={result['column_scores']} time={result['solve_time_ms']:.2f} ms"
    )

    assert 1 not in result["legal_moves"]
    assert 1 not in result["column_scores"]
    assert result["legal_moves"] == [2, 3, 4, 5, 6, 7]
    assert set(result["column_scores"].keys()) == {2, 3, 4, 5, 6, 7}


def test_terminal_position_handling(solver: SolverBridge) -> None:
    # P1 plays 4 to complete horizontal four-in-a-row (1, 2, 3, 4) on row 0.
    result = solver.analyze_position("1727374")
    print(
        f"\n[terminal] legal={result['legal_moves']} "
        f"scores={result['column_scores']} outcome={result['position_outcome']} "
        f"best_score={result['best_score']} time={result['solve_time_ms']:.2f} ms"
    )

    assert result["legal_moves"] == []
    assert result["column_scores"] == {}
    assert result["best_moves"] == []
    assert result["best_score"] is None
    assert result["position_outcome"] == "loss"

    board = Board.from_move_string("1727374")
    assert board.is_terminal is True
    assert board.winner == 1
    assert board.winning_cells == [(0, 0), (0, 1), (0, 2), (0, 3)]


def test_board_clone_and_drop_row() -> None:
    b = Board.from_move_string("4435")
    cloned = b.clone()
    assert cloned.move_history == "4435"
    assert cloned.current_player == 1
    assert cloned.get_drop_row(4) == 2

    cloned.play(4)
    assert b.move_history == "4435"
    assert b.get_drop_row(4) == 2
    assert cloned.move_history == "44354"
    assert cloned.get_drop_row(4) == 3
