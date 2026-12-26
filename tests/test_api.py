"""Verification tests for the stateless FastAPI backend (backend/api.py)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import api as api_module
from backend.api import app
from backend.game_store import GameArchiveStore
from backend.llm_narrator import LLMConfig, LLMNarrator
from backend.profile_store import PlayerProfileStore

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


def test_profile_and_record_game_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolated_store = PlayerProfileStore(tmp_path / "player_profile.json")
    monkeypatch.setattr(api_module, "profile_store", isolated_store)

    res = client.get("/api/profile")
    assert res.status_code == 200
    assert res.json()["games_played"] == 0
    assert res.json()["top_weaknesses"] == []

    res_rec = client.post(
        "/api/record-game",
        json={
            "difficulty": "club",
            "user_player": 1,
            "result": "win",
            "blunders": 1,
            "mistakes": 2,
        },
    )
    assert res_rec.status_code == 200
    assert res_rec.json()["games_played"] == 1
    assert res_rec.json()["record_by_difficulty"]["club"]["wins"] == 1

    res_bad = client.post(
        "/api/record-game",
        json={
            "difficulty": "club",
            "user_player": 1,
            "result": "forfeit",
            "blunders": 0,
            "mistakes": 0,
        },
    )
    assert res_bad.status_code == 400

    res_reset = client.post("/api/profile/reset")
    assert res_reset.status_code == 200
    assert res_reset.json()["games_played"] == 0


def test_llm_status_and_narrate_intervention_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolated_store = PlayerProfileStore(tmp_path / "player_profile.json")

    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "phi4-mini:latest"}]})
        if request.url.path.endswith("/chat/completions"):
            content = json.dumps(
                {
                    "tier1_message": "Watch the square directly above your landing spot.",
                    "tier2_message": "Column 4 enables Row 2 for your opponent right above your piece.",
                    "tier3_message": "Column 4 loses immediately. Play Column 5, 6, or 7 instead.",
                }
            )
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
        return httpx.Response(404)

    mock_narrator = LLMNarrator(
        LLMConfig(
            enabled=True,
            provider="ollama",
            base_url="http://127.0.0.1:11434/v1",
            api_key="ollama",
            model="phi4-mini",
            timeout_seconds=5.0,
        ),
        client=httpx.Client(transport=httpx.MockTransport(mock_handler)),
    )
    monkeypatch.setattr(api_module, "profile_store", isolated_store)
    monkeypatch.setattr(api_module, "narrator", mock_narrator)

    res_status = client.get("/api/llm/status")
    assert res_status.status_code == 200
    assert res_status.json()["reachable"] is True
    assert res_status.json()["model"] == "phi4-mini"

    res_narr = client.post(
        "/api/narrate-intervention",
        json={
            "move_history": "2152737153",
            "attempted_col": 4,
            "strictness": "fundamentals",
            "difficulty": "club",
            "session_mistakes": [{"ply": 3, "concept": "suicide_move", "col": 2}],
            "prior_attempts_this_turn": [1],
            "record_habit": True,
        },
    )
    assert res_narr.status_code == 200
    data = res_narr.json()
    assert data["source"] == "llm"
    assert data["habit_summary"]["repeat_in_game_count"] == 1
    assert data["habit_summary"]["total_historical_count"] == 0
    assert isolated_store.load()["concept_stats"]["suicide_move"]["count"] == 1

    # Invalid stage returns HTTP 400
    res_bad_stage = client.post(
        "/api/narrate-intervention",
        json={
            "move_history": "2152737153",
            "attempted_col": 4,
            "stage": "invalid_stage",
        },
    )
    assert res_bad_stage.status_code == 400


def test_analyze_game_sanitization_validation_and_ai_summary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolated_store = PlayerProfileStore(tmp_path / "player_profile.json")

    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            content = json.dumps(
                {
                    "headline": "Clean Game Review",
                    "summary": "Strong accuracy in this imported sequence.",
                    "next_game_drill": "Keep controlling Column 4 in the opening.",
                }
            )
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
        return httpx.Response(404)

    mock_narrator = LLMNarrator(
        LLMConfig(
            enabled=True,
            provider="ollama",
            base_url="http://127.0.0.1:11434/v1",
            api_key="ollama",
            model="phi4-mini",
            timeout_seconds=5.0,
        ),
        client=httpx.Client(transport=httpx.MockTransport(mock_handler)),
    )
    monkeypatch.setattr(api_module, "profile_store", isolated_store)
    monkeypatch.setattr(api_module, "narrator", mock_narrator)

    # Sanitization + include_ai_summary=False
    res_no_ai = client.post(
        "/api/analyze-game",
        json={"move_history": "4 4-3,5", "user_player": 1, "include_ai_summary": False},
    )
    assert res_no_ai.status_code == 200
    d1 = res_no_ai.json()
    assert d1["sanitized_move_history"] == "4435"
    assert d1["ai_summary"] is None
    assert "final_winner" in d1
    assert "final_winning_cells" in d1

    # include_ai_summary=True
    res_ai = client.post(
        "/api/analyze-game",
        json={"move_history": "44433542565562", "user_player": 1, "include_ai_summary": True},
    )
    assert res_ai.status_code == 200
    assert res_ai.json()["ai_summary"]["source"] == "llm"
    assert res_ai.json()["ai_summary"]["headline"] == "Clean Game Review"

    # Validation errors return clear HTTP 400 messages
    r_empty = client.post("/api/analyze-game", json={"move_history": "   ", "user_player": 1})
    assert r_empty.status_code == 400
    assert "empty" in r_empty.json()["detail"].lower()

    r_char = client.post("/api/analyze-game", json={"move_history": "448", "user_player": 1})
    assert r_char.status_code == 400
    assert "move 3" in r_char.json()["detail"].lower()

    r_full = client.post("/api/analyze-game", json={"move_history": "1111111", "user_player": 1})
    assert r_full.status_code == 400
    assert "full" in r_full.json()["detail"].lower()

    r_after_win = client.post("/api/analyze-game", json={"move_history": "17273745", "user_player": 1})
    assert r_after_win.status_code == 400
    assert "already ended" in r_after_win.json()["detail"].lower()


def test_saved_games_crud_and_sound_asset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    isolated_games = GameArchiveStore(tmp_path / "saved_games.json")
    monkeypatch.setattr(api_module, "game_store", isolated_games)

    res_sound = client.get("/static/sound.js")
    assert res_sound.status_code == 200
    assert "SoundEngine" in res_sound.text

    res_list0 = client.get("/api/games")
    assert res_list0.status_code == 200
    assert res_list0.json() == {"games": [], "count": 0}

    # Save played game with whitespace/hyphen formatting
    res_create = client.post(
        "/api/games",
        json={
            "move_history": "1 7-2,7 3 7 4",
            "user_player": 1,
            "difficulty": "club",
            "source": "played",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["move_history"] == "1727374"
    assert created["result"] == "win"
    gid = created["id"]

    # Illegal move string returns 400
    res_bad = client.post(
        "/api/games",
        json={"move_history": "1111111", "user_player": 1, "source": "imported"},
    )
    assert res_bad.status_code == 400

    # Rename game
    res_rename = client.patch(f"/api/games/{gid}", json={"label": "Clean Bottom Row Win"})
    assert res_rename.status_code == 200
    assert res_rename.json()["label"] == "Clean Bottom Row Win"

    assert client.patch("/api/games/doesnotexist", json={"label": "X"}).status_code == 404

    # Delete game
    res_del = client.delete(f"/api/games/{gid}")
    assert res_del.status_code == 200
    assert res_del.json() == {"deleted": True, "id": gid}
    assert client.delete(f"/api/games/{gid}").status_code == 404


def test_move_returns_score_summary_on_committed_and_intervened() -> None:
    res_commit = client.post(
        "/api/move",
        json={"move_history": "", "col": 4, "coaching_mode": "live", "strictness": "fundamentals"},
    )
    assert res_commit.status_code == 200
    dc = res_commit.json()
    assert dc["status"] == "committed"
    assert "score_summary" in dc
    assert dc["score_summary"]["played"]["formatted"] == "+1"

    res_int = client.post(
        "/api/move",
        json={"move_history": "2152737153", "col": 4, "coaching_mode": "live", "strictness": "fundamentals"},
    )
    assert res_int.status_code == 200
    di = res_int.json()
    assert di["status"] == "intervened"
    assert "score_summary" in di
    assert di["score_summary"]["played"]["outcome"] == "loss"
    assert di["score_summary"]["best"]["outcome"] == "win"


def test_ask_coach_and_fundamentals_move3_passthrough(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Fundamentals mode must NOT pause on "43" col 4 or col 5
    for col in (4, 5):
        res_m = client.post(
            "/api/move",
            json={"move_history": "43", "col": col, "coaching_mode": "live", "strictness": "fundamentals"},
        )
        assert res_m.status_code == 200
        dm = res_m.json()
        assert dm["status"] == "committed"
        assert "big_picture_note" in dm
        assert dm["big_picture_note"] is not None

    # Empty question returns HTTP 400
    assert client.post("/api/ask-coach", json={"move_history": "43", "question": "   "}).status_code == 400

    # Valid question with mocked narrator
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            content = json.dumps(
                {"answer": "Column 5 is capped on the left at Column 3 while Column 4 keeps the center open."}
            )
            return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})
        return httpx.Response(404)

    mock_narrator = LLMNarrator(
        LLMConfig(
            enabled=True,
            provider="ollama",
            base_url="http://127.0.0.1:11434/v1",
            api_key="ollama",
            model="phi4-mini",
            timeout_seconds=5.0,
        ),
        client=httpx.Client(transport=httpx.MockTransport(mock_handler)),
    )
    monkeypatch.setattr(api_module, "narrator", mock_narrator)

    res_qa = client.post(
        "/api/ask-coach",
        json={
            "move_history": "43",
            "question": "Why is column 5 worse than column 4 here?",
            "reveal_solution": True,
        },
    )
    assert res_qa.status_code == 200
    qa = res_qa.json()
    assert qa["source"] == "llm"
    assert 5 in qa["referenced_cols"] and 4 in qa["referenced_cols"]
    assert "Column 3" in qa["answer"]

    # Follow-up question omitting column number should recover col 5 from conversation_history
    res_followup = client.post(
        "/api/ask-coach",
        json={
            "move_history": "444443655374",
            "question": "Which exact squares would I need next?",
            "reveal_solution": True,
            "conversation_history": [
                {"role": "user", "content": "How does playing column 5 link up?"},
                {"role": "assistant", "content": "Column 5 connects a pair on Row 3."},
            ],
            "recent_coach_note": "Keep an eye on the center.",
        },
    )
    assert res_followup.status_code == 200
    fq = res_followup.json()
    assert fq["source"] == "llm"
    assert 5 in fq["referenced_cols"]
