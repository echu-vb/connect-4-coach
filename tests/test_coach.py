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
    # Empty board: col 4 is unique best (+1). In Fundamentals, opening long-term move does NOT pause.
    ev_fund = coach.evaluate_move("", 1, strictness="fundamentals")
    assert ev_fund["primary_concept"] == "center_control"
    assert ev_fund["should_intervene"] is False
    assert ev_fund["big_picture_note"] is not None

    # In Strict mode, it still intervenes with 3 structured hints.
    ev = coach.evaluate_move("", 1, strictness="strict")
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


def test_zero_em_or_en_dashes_in_deterministic_hints(coach: Connect4Coach) -> None:
    cases = [
        ("172737", 7),
        ("17273", 1),
        ("2152737153", 4),
        ("3157", 1),
        ("", 1),
        ("45", 5),
    ]
    for mh, col in cases:
        ev = coach.evaluate_move(mh, col, strictness="strict")
        assert "tactics_summary" in ev
        assert "refutation_explanation" in ev["tactics_summary"]
        for hint in ev["hints"]:
            for field in (hint["title"], hint["message"]):
                assert "\u2014" not in field, f"Em dash found in {field!r}"
                assert "\u2013" not in field, f"En dash found in {field!r}"


def test_fundamentals_skips_deep_positional_win_to_draw(
    coach: Connect4Coach, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend import coach as coach_module

    monkeypatch.setattr(
        coach_module, "_select_primary_concept", lambda *_args: "deep_positional_drop"
    )
    # "45": best=[2] (+2, win), col 5 (0, draw)
    ev_fund = coach.evaluate_move("45", 5, strictness="fundamentals")
    assert ev_fund["quality"] == "mistake"
    assert ev_fund["primary_concept"] == "deep_positional_drop"
    assert ev_fund["should_intervene"] is False

    ev_strict = coach.evaluate_move("45", 5, strictness="strict")
    assert ev_strict["should_intervene"] is True


def test_tier2_positional_highlights_never_leak_best_moves(coach: Connect4Coach) -> None:
    cases = [
        ("", 1),     # center_control / weak_edge_play
        ("45", 5),   # missed_bottom_row_connection / unnecessary_vertical_stack
        ("45", 7),   # weak_edge_play (-3 blunder vs +2 best)
    ]
    for mh, col in cases:
        ev = coach.evaluate_move(mh, col, strictness="strict")
        best_set = set(ev["best_moves"])
        tier2 = ev["hints"][1]
        assert tier2["suggested_cols"] == []
        for hc in tier2["highlight_cells"]:
            assert hc["col"] not in best_set, (
                f"Tier 2 leaked best move col {hc['col']} for {mh!r} col {col} ({ev['primary_concept']})"
            )


def test_no_jargon_and_no_danger_x_on_positional_drops(
    coach: Connect4Coach, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re
    from backend import coach as coach_module

    jargon_re = re.compile(r"\b(?:evaluation|eval|ply|plies|zugzwang)\b", re.IGNORECASE)
    for mh, col in [("", 1), ("45", 5), ("45", 7), ("172737", 7), ("2152737153", 4)]:
        ev = coach.evaluate_move(mh, col, strictness="strict")
        assert "score_summary" in ev
        assert "played" in ev["score_summary"]
        assert "best" in ev["score_summary"]
        for hint in ev["hints"]:
            assert not jargon_re.search(hint["title"]), hint["title"]
            assert not jargon_re.search(hint["message"]), hint["message"]
        if ev["primary_concept"] in (
            "center_control",
            "center_stack_conceded",
            "missed_bottom_row_connection",
            "weak_edge_play",
            "unnecessary_vertical_stack",
            "deep_positional_drop",
        ):
            assert all(hc["kind"] != "danger" for hc in ev["hints"][1]["highlight_cells"])

    # Explicitly test deep_positional_drop templates
    monkeypatch.setattr(
        coach_module, "_select_primary_concept", lambda *_args: "deep_positional_drop"
    )
    ev_deep = coach.evaluate_move("45", 5, strictness="strict")
    assert ev_deep["primary_concept"] == "deep_positional_drop"
    assert ev_deep["hints"][1]["highlight_cells"] == []
    assert "multi-move sequence" in ev_deep["hints"][0]["message"].lower()
    assert not jargon_re.search(ev_deep["hints"][0]["message"])
    assert not jargon_re.search(ev_deep["hints"][1]["message"])


def test_fundamentals_cutoff_on_opening_moves(coach: Connect4Coach) -> None:
    for mh, col in [("43", 4), ("43", 5), ("45", 5)]:
        ev_fund = coach.evaluate_move(mh, col, strictness="fundamentals")
        assert ev_fund["should_intervene"] is False, f"Expected no pause for {mh} col {col}"
        assert ev_fund["big_picture_note"] is not None
        ev_strict = coach.evaluate_move(mh, col, strictness="strict")
        assert ev_strict["should_intervene"] is True
