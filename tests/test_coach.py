"""Verification tests for Connect4Coach (backend/coach.py)."""

from __future__ import annotations

import json
import time

import pytest

from backend.coach import Connect4Coach
from backend.solver_bridge import SolverBridge


@pytest.fixture(scope="module")
def solver() -> SolverBridge:
    return SolverBridge()


@pytest.fixture(scope="module")
def coach(solver: SolverBridge) -> Connect4Coach:
    return Connect4Coach(solver)


def _assert_valid_hints(ev: dict, *, require_refutation: bool = True) -> None:
    hints = ev["hints"]
    assert len(hints) == 3
    t1, t2, t3 = hints
    assert t1["tier"] == 1
    assert t2["tier"] == 2
    assert t3["tier"] == 3
    # Tier 1 must never leak suggested_cols or highlight_cells
    assert t1["suggested_cols"] == []
    assert t1["highlight_cells"] == []
    # Tier 2 must never leak suggested_cols (visual highlight only)
    assert t2["suggested_cols"] == []
    # Tier 3 must reveal suggested_cols
    assert t3["suggested_cols"] == ev["best_moves"]
    if require_refutation:
        assert len(ev["refutation_line"]) > 0


def test_concept_missed_immediate_win(coach: Connect4Coach) -> None:
    ev = coach.evaluate_move("172737", 7)
    assert ev["primary_concept"] == "missed_immediate_win"
    assert ev["quality"] == "blunder"
    assert ev["should_intervene"] is True
    assert ev["hints"][1]["suggested_cols"] == []
    _assert_valid_hints(ev)


def test_concept_missed_mandatory_block(coach: Connect4Coach) -> None:
    ev = coach.evaluate_move("17273", 1)
    assert ev["primary_concept"] == "missed_mandatory_block"
    assert ev["quality"] == "blunder"
    assert ev["should_intervene"] is True
    _assert_valid_hints(ev)


def test_concept_suicide_move(coach: Connect4Coach) -> None:
    ev = coach.evaluate_move("2152737153", 4)
    assert ev["primary_concept"] == "suicide_move"
    assert ev["quality"] == "blunder"
    assert ev["should_intervene"] is True
    _assert_valid_hints(ev)
    # Print a 3-tier hint example for human review
    print("\n--- SAMPLE 3-TIER HINT (suicide_move) ---")
    print(json.dumps(ev["hints"], indent=2))


def test_concept_allows_opponent_fork(coach: Connect4Coach) -> None:
    # "1315": P1 to move. Playing col 7 lets P2 reply col 4 for an open 3-4-5 fork.
    ev = coach.evaluate_move("1315", 7, strictness="strict")
    assert ev["primary_concept"] == "allows_opponent_fork"
    assert ev["quality"] in ("blunder", "mistake", "inaccuracy")
    assert ev["should_intervene"] is True
    _assert_valid_hints(ev)


def test_concept_missed_fork(coach: Connect4Coach) -> None:
    # "3157": P1 to move. Col 4 creates open 3-4-5 fork (+18). Col 1 draws (0) -> mistake.
    ev = coach.evaluate_move("3157", 1)
    assert ev["primary_concept"] == "missed_fork"
    assert ev["quality"] == "mistake"
    assert ev["should_intervene"] is True
    assert ev["hints"][1]["suggested_cols"] == []
    _assert_valid_hints(ev)


def test_concept_center_control(coach: Connect4Coach) -> None:
    # Empty board: col 4 is unique best (+1). Playing col 1 loses (-2) -> blunder.
    ev = coach.evaluate_move("", 1)
    assert ev["primary_concept"] == "center_control"
    assert ev["quality"] == "blunder"
    assert ev["should_intervene"] is True
    assert ev["hints"][1]["suggested_cols"] == []
    _assert_valid_hints(ev)


def test_good_slower_win_does_not_intervene(coach: Connect4Coach) -> None:
    # "444335": best=[2,3,4,5] (+4). Col 7 scores +2 (same outcome win, score_drop=2 < 4).
    ev = coach.evaluate_move("444335", 7)
    assert ev["quality"] == "good"
    assert ev["should_intervene"] is False
    assert ev["hints"] == []


def test_praise_on_opening_center(coach: Connect4Coach) -> None:
    ev = coach.evaluate_move("", 4)
    assert ev["quality"] == "best"
    assert ev["should_intervene"] is False
    assert ev["praise"] is not None
    assert "Column 4" in ev["praise"]


def test_analyze_game_full_sample(coach: Connect4Coach) -> None:
    # 14-ply legal game (no early four-in-a-row)
    sample_game = "44433542565562"
    t0 = time.perf_counter()
    report = coach.analyze_game(sample_game, user_player=1)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(f"\n[analyze_game] 14-ply runtime: {elapsed_ms:.2f} ms, accuracy={report['accuracy_pct']}%")

    assert len(report["eval_timeline"]) == len(sample_game)
    assert 0.0 <= report["accuracy_pct"] <= 100.0
    assert isinstance(report["turning_points"], list)
    assert len(report["turning_points"]) <= 3
    assert isinstance(report["focus_recommendation"], str)
    assert len(report["focus_recommendation"]) > 0

    # Verify timeline p1_score sign normalization is consistent with user_score
    for entry in report["eval_timeline"]:
        assert entry["p1_score"] == entry["user_score"]
        assert "quality" in entry
        assert "ply" in entry

    # Also verify user_player == 2 flips user_score relative to p1_score
    report_p2 = coach.analyze_game(sample_game, user_player=2)
    for e1, e2 in zip(report["eval_timeline"], report_p2["eval_timeline"]):
        assert e1["p1_score"] == e2["p1_score"]
        assert e2["user_score"] == -e2["p1_score"]
