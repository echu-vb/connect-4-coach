"""Verification tests for the stateless FastAPI backend (backend/api.py)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.api import app

client = TestClient(app)


def test_index_and_health() -> None:
    res_index = client.get("/")
    assert res_index.status_code == 200
    assert "Connect 4 Coach" in res_index.text

    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    data = res_health.json()
    assert data["status"] == "ok"
    assert data["book_loaded"] is True


def test_move_live_intervenes_on_blunder() -> None:
    # Suicide move: "2152737153" col 4
    res = client.post(
        "/api/move",
        json={
            "move_history": "2152737153",
            "col": 4,
            "coaching_mode": "live",
            "strictness": "fundamentals",
            "force_play": False,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "intervened"
    assert data["attempted_col"] == 4
    assert data["attempted_drop_row"] == 0
    assert data["board"]["move_history"] == "2152737153"
    hints = data["evaluation"]["hints"]
    assert len(hints) == 3
    assert hints[0]["suggested_cols"] == []
    assert hints[1]["suggested_cols"] == []
    assert len(hints[2]["suggested_cols"]) > 0


def test_move_force_play_commits_blunder() -> None:
    res = client.post(
        "/api/move",
        json={
            "move_history": "2152737153",
            "col": 4,
            "coaching_mode": "live",
            "strictness": "fundamentals",
            "force_play": True,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "committed"
    assert data["played_col"] == 4
    assert data["board"]["move_history"] == "21527371534"


def test_move_postgame_commits_immediately() -> None:
    res = client.post(
        "/api/move",
        json={
            "move_history": "2152737153",
            "col": 4,
            "coaching_mode": "postgame",
            "strictness": "fundamentals",
            "force_play": False,
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "committed"
    assert data["board"]["move_history"] == "21527371534"


@pytest.mark.parametrize("difficulty", ("beginner", "club", "strong", "perfect"))
def test_bot_move_all_difficulties(difficulty: str) -> None:
    res = client.post(
        "/api/bot-move",
        json={"move_history": "4435", "difficulty": difficulty},
    )
    assert res.status_code == 200
    data = res.json()
    assert 1 <= data["bot_col"] <= 7
    assert 0 <= data["drop_row"] <= 5
    assert data["board"]["move_history"] == f"4435{data['bot_col']}"


def test_analyze_game_endpoint() -> None:
    res = client.post(
        "/api/analyze-game",
        json={"move_history": "44433542565562", "user_player": 1},
    )
    assert res.status_code == 200
    data = res.json()
    assert 0.0 <= data["accuracy_pct"] <= 100.0
    assert len(data["eval_timeline"]) == 14
    assert isinstance(data["turning_points"], list)


def test_winning_cells_are_1_indexed_col() -> None:
    res = client.post("/api/board-state", json={"move_history": "1727374"})
    assert res.status_code == 200
    data = res.json()
    assert data["is_terminal"] is True
    assert data["winner"] == 1
    assert data["winning_cells"] == [[0, 1], [0, 2], [0, 3], [0, 4]]


@pytest.mark.parametrize(
    "payload",
    [
        {"move_history": "", "col": 0},
        {"move_history": "", "col": 8},
        {"move_history": "111111", "col": 1},
        {"move_history": "1727374", "col": 5},
    ],
)
def test_invalid_moves_return_400(payload: dict) -> None:
    res = client.post("/api/move", json=payload)
    assert res.status_code == 400


def test_invalid_difficulty_returns_400() -> None:
    res = client.post(
        "/api/bot-move",
        json={"move_history": "", "difficulty": "impossible"},
    )
    assert res.status_code == 400


@pytest.mark.parametrize(
    ("col", "expected_grid_col"),
    [(1, 0), (4, 3), (7, 6)],
)
def test_move_maps_1_indexed_col_to_exact_grid_index(
    col: int, expected_grid_col: int
) -> None:
    res = client.post(
        "/api/move",
        json={
            "move_history": "",
            "col": col,
            "coaching_mode": "postgame",
            "strictness": "fundamentals",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["played_col"] == col
    assert data["drop_row"] == 0
    grid = data["board"]["grid"]
    assert grid[0][expected_grid_col] == 1
    assert sum(grid[0]) == 1


def test_all_api_coordinates_are_1_indexed_col_and_0_indexed_row() -> None:
    # Intervened suicide move: check attempted_col, highlight_cells, highlight_lines
    res = client.post(
        "/api/move",
        json={
            "move_history": "2152737153",
            "col": 4,
            "coaching_mode": "live",
            "strictness": "fundamentals",
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert 1 <= data["attempted_col"] <= 7
    assert 0 <= data["attempted_drop_row"] <= 5
    tier2 = data["evaluation"]["hints"][1]
    for hc in tier2["highlight_cells"]:
        assert 0 <= hc["row"] <= 5
        assert 1 <= hc["col"] <= 7
    for line in tier2["highlight_lines"]:
        for r, c in line:
            assert 0 <= r <= 5
            assert 1 <= c <= 7

    # Bot move coordinates
    res_bot = client.post("/api/bot-move", json={"move_history": "4", "difficulty": "club"})
    assert res_bot.status_code == 200
    bot_data = res_bot.json()
    assert 1 <= bot_data["bot_col"] <= 7
    assert 0 <= bot_data["drop_row"] <= 5
    assert bot_data["board"]["grid"][bot_data["drop_row"]][bot_data["bot_col"] - 1] == 2

    # Winning cells coordinates
    res_win = client.post("/api/board-state", json={"move_history": "1727374"})
    assert res_win.status_code == 200
    for r, c in res_win.json()["winning_cells"]:
        assert 0 <= r <= 5
        assert 1 <= c <= 7
