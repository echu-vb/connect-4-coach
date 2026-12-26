"""Deterministic unit tests for GameArchiveStore (backend/game_store.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.game_store import MAX_SAVED_GAMES, GameArchiveStore


def test_save_list_newest_first_and_default_labels(tmp_path: Path) -> None:
    archive_path = tmp_path / "data" / "saved_games.json"
    store = GameArchiveStore(archive_path)

    assert store.list_games() == []

    g1 = store.save_game("4435", 1, "club", "win", blunders=0, mistakes=1, source="played")
    g2 = store.save_game("443521", 2, "external", "in_progress", source="imported")

    assert g1["label"] == "Win vs Club (4 moves)"
    assert g2["label"] == "Imported Game (6 moves)"

    # Reload via a fresh instance to verify atomic persistence
    reloaded = GameArchiveStore(archive_path).list_games()
    assert len(reloaded) == 2
    assert reloaded[0]["id"] == g2["id"]
    assert reloaded[1]["id"] == g1["id"]


def test_rename_delete_and_validation(tmp_path: Path) -> None:
    store = GameArchiveStore(tmp_path / "games.json")
    g = store.save_game("4435", 1, "strong", "loss", source="played")

    updated = store.rename_game(g["id"], "  My Tournament Match  ")
    assert updated is not None
    assert updated["label"] == "My Tournament Match"

    assert store.rename_game("missing-id", "Nope") is None
    with pytest.raises(ValueError):
        store.rename_game(g["id"], "   ")

    assert store.delete_game(g["id"]) is True
    assert store.delete_game(g["id"]) is False
    assert store.list_games() == []


def test_cap_at_100_entries(tmp_path: Path) -> None:
    store = GameArchiveStore(tmp_path / "games.json")
    for i in range(105):
        store.save_game("44", 1, "club", "draw", source="played", label=f"Game {i}")

    games = store.list_games()
    assert len(games) == MAX_SAVED_GAMES
    assert games[0]["label"] == "Game 104"
    assert games[-1]["label"] == "Game 5"


def test_corrupted_json_recovers_gracefully(tmp_path: Path) -> None:
    archive_path = tmp_path / "games.json"
    archive_path.write_text("{not valid json!!!", encoding="utf-8")

    store = GameArchiveStore(archive_path)
    assert store.list_games() == []
    assert GameArchiveStore(archive_path).list_games() == []
