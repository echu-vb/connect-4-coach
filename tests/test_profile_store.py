"""Deterministic unit tests for PlayerProfileStore (backend/profile_store.py)."""

from __future__ import annotations

from pathlib import Path

from backend.profile_store import MAX_RECENT_ITEMS, PlayerProfileStore


def test_profile_creation_and_persistence(tmp_path: Path) -> None:
    profile_path = tmp_path / "data" / "player_profile.json"
    store = PlayerProfileStore(profile_path)

    initial = store.load()
    assert initial["version"] == 1
    assert initial["games_played"] == 0
    assert initial["concept_stats"] == {}

    store.record_mistake("suicide_move", "blunder", 4, [5, 6, 7], "club")
    store.record_game("club", 1, "loss", blunders=1, mistakes=0)

    # Reload via a fresh instance to verify atomic disk persistence
    reloaded = PlayerProfileStore(profile_path).load()
    assert reloaded["games_played"] == 1
    assert reloaded["record_by_difficulty"]["club"] == {"wins": 0, "losses": 1, "draws": 0}
    assert reloaded["concept_stats"]["suicide_move"]["count"] == 1
    assert len(reloaded["recent_mistakes"]) == 1
    assert len(reloaded["recent_games"]) == 1


def test_ring_buffer_caps_at_25(tmp_path: Path) -> None:
    store = PlayerProfileStore(tmp_path / "profile.json")
    for i in range(30):
        store.record_mistake("missed_fork", "mistake", (i % 7) + 1, [4], "club")
        store.record_game("club", 1, "win", blunders=0, mistakes=1)

    loaded = store.load()
    assert len(loaded["recent_mistakes"]) == MAX_RECENT_ITEMS
    assert len(loaded["recent_games"]) == MAX_RECENT_ITEMS
    assert loaded["concept_stats"]["missed_fork"]["count"] == 30
    assert loaded["games_played"] == 30


def test_corrupted_json_recovers_gracefully(tmp_path: Path) -> None:
    profile_path = tmp_path / "profile.json"
    profile_path.write_text("{corrupt json!!!", encoding="utf-8")

    store = PlayerProfileStore(profile_path)
    recovered = store.load()
    assert recovered["games_played"] == 0
    assert recovered["concept_stats"] == {}
    # Ensure the file was rewritten with valid JSON
    assert PlayerProfileStore(profile_path).load()["version"] == 1


def test_habit_summary_and_reset(tmp_path: Path) -> None:
    store = PlayerProfileStore(tmp_path / "profile.json")
    store.record_mistake("suicide_move", "blunder", 4, [5], "club")
    store.record_mistake("suicide_move", "blunder", 3, [5], "club")
    store.record_mistake("suicide_move", "blunder", 2, [5], "club")
    store.record_mistake("missed_fork", "mistake", 1, [4], "club")
    store.record_mistake("missed_fork", "mistake", 2, [4], "club")
    store.record_mistake("center_control", "blunder", 1, [4], "club")
    store.record_mistake("missed_mandatory_block", "blunder", 7, [4], "club")

    summary = store.get_habit_summary(
        "suicide_move",
        session_mistakes=[
            {"ply": 5, "concept": "suicide_move", "col": 3},
            {"ply": 9, "concept": "missed_fork", "col": 1},
            {"ply": 11, "concept": "suicide_move", "col": 4},
        ],
    )
    assert summary["total_historical_count"] == 3
    assert summary["repeat_in_game_count"] == 2
    assert summary["previous_in_game_plies"] == [5, 11]
    assert len(summary["top_weaknesses"]) == 3
    assert summary["top_weaknesses"][0] == {"concept": "suicide_move", "count": 3}

    reset_profile = store.reset()
    assert reset_profile["games_played"] == 0
    assert reset_profile["concept_stats"] == {}
    assert reset_profile["recent_mistakes"] == []


def test_non_trackable_concepts_ignored_and_current_ply_filtered(tmp_path: Path) -> None:
    store = PlayerProfileStore(tmp_path / "profile.json")
    # deep_positional_drop and strategic_drop must NOT be recorded
    store.record_mistake("deep_positional_drop", "mistake", 5, [2], "club")
    store.record_mistake("strategic_drop", "mistake", 5, [2], "club")
    loaded = store.load()
    assert loaded["concept_stats"] == {}
    assert loaded["recent_mistakes"] == []

    # Trackable concept with metadata
    store.record_mistake(
        "suicide_move", "blunder", 4, [5], "club", game_phase="midgame", subtype="horizontal"
    )
    loaded = store.load()
    assert loaded["recent_mistakes"][0]["game_phase"] == "midgame"
    assert loaded["recent_mistakes"][0]["subtype"] == "horizontal"

    # current_ply filtering: same-ply retry (ply 5 when current_ply=5) must NOT count as repeat
    summary_same_ply = store.get_habit_summary(
        "suicide_move",
        session_mistakes=[{"ply": 5, "concept": "suicide_move", "col": 4}],
        current_ply=5,
    )
    assert summary_same_ply["repeat_in_game_count"] == 0
    assert summary_same_ply["previous_in_game_plies"] == []
    assert summary_same_ply["should_mention_habit"] is False

    # Earlier ply (ply 3 < current_ply=5) MUST count as repeat
    summary_earlier = store.get_habit_summary(
        "suicide_move",
        session_mistakes=[{"ply": 3, "concept": "suicide_move", "col": 2}],
        current_ply=5,
    )
    assert summary_earlier["repeat_in_game_count"] == 1
    assert summary_earlier["should_mention_habit"] is True
    assert summary_earlier["recent_matching_context"][0]["game_phase"] == "midgame"

    # Non-trackable concept always returns should_mention_habit=False
    summary_deep = store.get_habit_summary(
        "deep_positional_drop",
        session_mistakes=[{"ply": 1, "concept": "deep_positional_drop", "col": 5}],
        current_ply=5,
    )
    assert summary_deep["is_trackable_habit"] is False
    assert summary_deep["should_mention_habit"] is False
