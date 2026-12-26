"""Persistent local JSON store for cross-game Connect 4 habit memory."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_PROFILE_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "player_profile.json"
)
MAX_RECENT_ITEMS = 25
DIFFICULTIES = ("beginner", "club", "strong", "perfect")

TRACKABLE_HABIT_CONCEPTS: frozenset[str] = frozenset(
    {
        "missed_immediate_win",
        "missed_mandatory_block",
        "suicide_move",
        "allows_opponent_fork",
        "missed_fork",
        "center_control",
        "center_stack_conceded",
        "missed_bottom_row_connection",
        "weak_edge_play",
        "unnecessary_vertical_stack",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _empty_profile() -> dict[str, Any]:
    return {
        "version": 1,
        "games_played": 0,
        "record_by_difficulty": {
            diff: {"wins": 0, "losses": 0, "draws": 0} for diff in DIFFICULTIES
        },
        "concept_stats": {},
        "recent_mistakes": [],
        "recent_games": [],
    }


def _compute_top_weaknesses(profile: dict[str, Any], limit: int = 3) -> list[dict[str, Any]]:
    stats = profile.get("concept_stats", {})
    items = [
        {"concept": concept, "count": int(info.get("count", 0))}
        for concept, info in stats.items()
        if concept in TRACKABLE_HABIT_CONCEPTS
        and isinstance(info, dict)
        and int(info.get("count", 0)) > 0
    ]
    items.sort(key=lambda item: (-item["count"], item["concept"]))
    return items[:limit]


class PlayerProfileStore:
    """Stores player habits, concept counts, and recent games in a JSON file."""

    def __init__(self, file_path: Path | str | None = None) -> None:
        self.file_path = Path(file_path) if file_path is not None else DEFAULT_PROFILE_PATH

    def _save_atomic(self, profile: dict[str, Any]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.file_path.parent),
            prefix=".profile_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(profile, fh, indent=2)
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

    def load(self) -> dict[str, Any]:
        """Load profile JSON, recovering cleanly with a fresh profile if missing or corrupt."""
        if not self.file_path.is_file():
            return _empty_profile()
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            profile = _empty_profile()
            self._save_atomic(profile)
            return profile

        if not isinstance(raw, dict):
            profile = _empty_profile()
            self._save_atomic(profile)
            return profile

        base = _empty_profile()
        base["games_played"] = int(raw.get("games_played", 0))
        if isinstance(raw.get("record_by_difficulty"), dict):
            for diff in DIFFICULTIES:
                rec = raw["record_by_difficulty"].get(diff)
                if isinstance(rec, dict):
                    base["record_by_difficulty"][diff] = {
                        "wins": int(rec.get("wins", 0)),
                        "losses": int(rec.get("losses", 0)),
                        "draws": int(rec.get("draws", 0)),
                    }
        if isinstance(raw.get("concept_stats"), dict):
            base["concept_stats"] = raw["concept_stats"]
        if isinstance(raw.get("recent_mistakes"), list):
            base["recent_mistakes"] = raw["recent_mistakes"][-MAX_RECENT_ITEMS:]
        if isinstance(raw.get("recent_games"), list):
            base["recent_games"] = raw["recent_games"][-MAX_RECENT_ITEMS:]
        return base

    def record_mistake(
        self,
        concept: str,
        quality: str,
        attempted_col: int,
        best_moves: list[int],
        difficulty: str,
        game_phase: str | None = None,
        subtype: str | None = None,
    ) -> dict[str, Any]:
        """Record a trackable habit mistake into concept_stats and recent_mistakes."""
        profile = self.load()
        if concept not in TRACKABLE_HABIT_CONCEPTS:
            return profile

        now = _utc_now_iso()
        stats = profile["concept_stats"].get(concept)
        if not isinstance(stats, dict):
            stats = {"count": 0, "last_seen": now}
        stats["count"] = int(stats.get("count", 0)) + 1
        stats["last_seen"] = now
        profile["concept_stats"][concept] = stats

        entry: dict[str, Any] = {
            "timestamp": now,
            "concept": concept,
            "quality": quality,
            "attempted_col": int(attempted_col),
            "best_moves": [int(c) for c in best_moves],
            "difficulty": difficulty,
        }
        if game_phase is not None:
            entry["game_phase"] = game_phase
        if subtype is not None:
            entry["subtype"] = subtype

        profile["recent_mistakes"].append(entry)
        profile["recent_mistakes"] = profile["recent_mistakes"][-MAX_RECENT_ITEMS:]

        self._save_atomic(profile)
        return profile

    def record_game(
        self,
        difficulty: str,
        user_player: int,
        result: str,
        blunders: int,
        mistakes: int,
    ) -> dict[str, Any]:
        """Record a completed game in the profile and update difficulty win/loss/draw totals."""
        if difficulty not in DIFFICULTIES:
            raise ValueError(f"Unknown difficulty {difficulty!r}; expected one of {DIFFICULTIES}.")
        if user_player not in (1, 2):
            raise ValueError(f"user_player must be 1 or 2, got {user_player!r}.")
        if result not in ("win", "loss", "draw"):
            raise ValueError(f"result must be 'win', 'loss', or 'draw', got {result!r}.")

        profile = self.load()
        profile["games_played"] = int(profile["games_played"]) + 1
        result_key = {"win": "wins", "loss": "losses", "draw": "draws"}[result]
        profile["record_by_difficulty"][difficulty][result_key] += 1

        profile["recent_games"].append(
            {
                "timestamp": _utc_now_iso(),
                "difficulty": difficulty,
                "user_player": int(user_player),
                "result": result,
                "blunders": int(blunders),
                "mistakes": int(mistakes),
            }
        )
        profile["recent_games"] = profile["recent_games"][-MAX_RECENT_ITEMS:]

        self._save_atomic(profile)
        return profile

    def get_habit_summary(
        self,
        current_concept: str | None,
        session_mistakes: list[dict[str, Any]],
        current_ply: int | None = None,
    ) -> dict[str, Any]:
        """Build a compact habit summary strictly filtering to earlier plies."""
        profile = self.load()
        top_weaknesses = _compute_top_weaknesses(profile, limit=3)
        games_played = int(profile["games_played"])

        if not current_concept or current_concept not in TRACKABLE_HABIT_CONCEPTS:
            return {
                "is_trackable_habit": False,
                "should_mention_habit": False,
                "total_historical_count": 0,
                "repeat_in_game_count": 0,
                "previous_in_game_plies": [],
                "recent_matching_context": [],
                "top_weaknesses": top_weaknesses,
                "games_played": games_played,
            }

        stats = profile["concept_stats"].get(current_concept, {})
        total_historical_count = int(stats.get("count", 0)) if isinstance(stats, dict) else 0

        previous_in_game_plies: list[int] = []
        for item in session_mistakes:
            if item.get("concept") != current_concept:
                continue
            ply = item.get("ply")
            if not isinstance(ply, int):
                continue
            if current_ply is not None and ply >= current_ply:
                continue
            previous_in_game_plies.append(ply)

        repeat_in_game_count = len(previous_in_game_plies)
        should_mention_habit = bool(repeat_in_game_count > 0 or total_historical_count >= 2)

        matching_recent = [
            {
                "game_phase": entry.get("game_phase"),
                "subtype": entry.get("subtype"),
            }
            for entry in reversed(profile.get("recent_mistakes", []))
            if isinstance(entry, dict) and entry.get("concept") == current_concept
        ][:2]

        return {
            "is_trackable_habit": True,
            "should_mention_habit": should_mention_habit,
            "total_historical_count": total_historical_count,
            "repeat_in_game_count": repeat_in_game_count,
            "previous_in_game_plies": previous_in_game_plies,
            "recent_matching_context": matching_recent,
            "top_weaknesses": top_weaknesses,
            "games_played": games_played,
        }

    def top_weaknesses(self, limit: int = 3) -> list[dict[str, Any]]:
        return _compute_top_weaknesses(self.load(), limit=limit)

    def reset(self) -> dict[str, Any]:
        """Reset profile back to a clean empty state."""
        profile = _empty_profile()
        self._save_atomic(profile)
        return profile
