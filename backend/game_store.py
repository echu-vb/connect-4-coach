"""Persistent local JSON archive for saved and imported Connect 4 games."""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_GAMES_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "saved_games.json"
)
MAX_SAVED_GAMES = 100
MAX_LABEL_LEN = 80
VALID_DIFFICULTIES = ("beginner", "club", "strong", "perfect", "external")
VALID_RESULTS = ("win", "loss", "draw", "in_progress")
VALID_SOURCES = ("played", "imported")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _default_label(
    move_count: int,
    difficulty: str,
    result: str,
    source: str,
) -> str:
    moves_word = "move" if move_count == 1 else "moves"
    if source == "imported":
        return f"Imported Game ({move_count} {moves_word})"
    result_word = {
        "win": "Win",
        "loss": "Loss",
        "draw": "Draw",
        "in_progress": "Game",
    }.get(result, "Game")
    diff_word = difficulty.capitalize()
    return f"{result_word} vs {diff_word} ({move_count} {moves_word})"


class GameArchiveStore:
    """Stores played and imported Connect 4 games newest-first in a JSON file."""

    def __init__(self, file_path: Path | str | None = None) -> None:
        self.file_path = Path(file_path) if file_path is not None else DEFAULT_GAMES_PATH

    def _save_atomic(self, games: list[dict[str, Any]]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.file_path.parent),
            prefix=".games_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"version": 1, "games": games[:MAX_SAVED_GAMES]}, fh, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_name, self.file_path)
        except Exception:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def list_games(self) -> list[dict[str, Any]]:
        """Return all saved games newest-first, recovering cleanly on corrupt JSON."""
        if not self.file_path.is_file():
            return []
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._save_atomic([])
            return []

        if isinstance(raw, dict) and isinstance(raw.get("games"), list):
            return [g for g in raw["games"] if isinstance(g, dict)][:MAX_SAVED_GAMES]
        self._save_atomic([])
        return []

    def get_game(self, game_id: str) -> dict[str, Any] | None:
        for game in self.list_games():
            if game.get("id") == game_id:
                return game
        return None

    def save_game(
        self,
        move_history: str,
        user_player: int,
        difficulty: str,
        result: str,
        blunders: int = 0,
        mistakes: int = 0,
        source: str = "played",
        label: str | None = None,
    ) -> dict[str, Any]:
        """Save a new game at the front of the archive (capped at 100 entries)."""
        if user_player not in (1, 2):
            raise ValueError(f"user_player must be 1 or 2, got {user_player!r}.")
        if difficulty not in VALID_DIFFICULTIES:
            raise ValueError(
                f"Invalid difficulty {difficulty!r}; expected one of {VALID_DIFFICULTIES}."
            )
        if result not in VALID_RESULTS:
            raise ValueError(
                f"Invalid result {result!r}; expected one of {VALID_RESULTS}."
            )
        if source not in VALID_SOURCES:
            raise ValueError(
                f"Invalid source {source!r}; expected one of {VALID_SOURCES}."
            )

        move_count = len(move_history)
        cleaned_label = (label or "").strip()[:MAX_LABEL_LEN]
        if not cleaned_label:
            cleaned_label = _default_label(move_count, difficulty, result, source)

        entry: dict[str, Any] = {
            "id": uuid.uuid4().hex[:12],
            "timestamp": _utc_now_iso(),
            "label": cleaned_label,
            "move_history": move_history,
            "move_count": move_count,
            "user_player": int(user_player),
            "difficulty": difficulty,
            "result": result,
            "blunders": int(blunders),
            "mistakes": int(mistakes),
            "source": source,
        }

        games = self.list_games()
        games.insert(0, entry)
        games = games[:MAX_SAVED_GAMES]
        self._save_atomic(games)
        return entry

    def rename_game(self, game_id: str, new_label: str) -> dict[str, Any] | None:
        cleaned = new_label.strip()[:MAX_LABEL_LEN]
        if not cleaned:
            raise ValueError("Label cannot be empty.")

        games = self.list_games()
        for game in games:
            if game.get("id") == game_id:
                game["label"] = cleaned
                self._save_atomic(games)
                return game
        return None

    def delete_game(self, game_id: str) -> bool:
        games = self.list_games()
        filtered = [g for g in games if g.get("id") != game_id]
        if len(filtered) == len(games):
            return False
        self._save_atomic(filtered)
        return True

    def clear(self) -> None:
        self._save_atomic([])
