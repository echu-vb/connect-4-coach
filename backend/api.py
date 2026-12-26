"""Stateless FastAPI backend for the local Connect 4 Coaching App."""

from __future__ import annotations

import os
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.analyzer import build_qa_position_context
from backend.board import Board
from backend.bots import choose_bot_move
from backend.coach import Connect4Coach
from backend.game_store import GameArchiveStore
from backend.llm_narrator import LLMConfig, LLMNarrator
from backend.profile_store import DIFFICULTIES, PlayerProfileStore
from backend.solver_bridge import SolverBridge

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

# Shared solver, coach, profile store, game archive & narrator instances.
solver = SolverBridge()
coach = Connect4Coach(solver)
profile_store = PlayerProfileStore()
game_store = GameArchiveStore()
narrator = LLMNarrator(LLMConfig.from_env())


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Preload local Ollama weights in the background without blocking startup.
    if narrator.config.enabled and "PYTEST_CURRENT_TEST" not in os.environ:
        threading.Thread(target=narrator.warmup, daemon=True).start()
    yield


app = FastAPI(title="Connect 4 Coach API", version="0.1.0", lifespan=_lifespan)


def _serialize_board(board: Board) -> dict[str, Any]:
    """Serialize ``Board`` using 0-indexed rows (0..5) and 1-indexed cols (1..7)."""
    return {
        "move_history": board.move_history,
        "grid": [row[:] for row in board.grid],
        "current_player": board.current_player,
        "legal_moves": board.legal_moves(),
        "is_terminal": board.is_terminal,
        "winner": board.winner,
        "winning_cells": [[r, c + 1] for r, c in board.winning_cells],
    }


def _parse_board(move_history: str) -> Board:
    try:
        return Board.from_move_string(move_history)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class BoardStateRequest(BaseModel):
    move_history: str = ""


class MoveRequest(BaseModel):
    move_history: str = ""
    col: int
    coaching_mode: str = "live"
    strictness: str = "fundamentals"
    force_play: bool = False


class BotMoveRequest(BaseModel):
    move_history: str = ""
    difficulty: str = "club"


class AnalyzeGameRequest(BaseModel):
    move_history: str = ""
    user_player: int
    include_ai_summary: bool = False


class RecordGameRequest(BaseModel):
    difficulty: str
    user_player: int
    result: str
    blunders: int = Field(..., ge=0)
    mistakes: int = Field(..., ge=0)


class RecordMistakeRequest(BaseModel):
    concept: str
    quality: str
    attempted_col: int
    best_moves: list[int]
    difficulty: str = "club"


class NarrateInterventionRequest(BaseModel):
    move_history: str = ""
    attempted_col: int
    strictness: str = "fundamentals"
    difficulty: str = "club"
    session_mistakes: list[dict[str, Any]] = Field(default_factory=list)
    prior_attempts_this_turn: list[int] = Field(default_factory=list)
    record_habit: bool = True
    stage: str = "all"


class SaveGameRequest(BaseModel):
    move_history: str = ""
    user_player: int
    difficulty: str = "external"
    result: str | None = None
    blunders: int = Field(0, ge=0)
    mistakes: int = Field(0, ge=0)
    source: str = "played"
    label: str | None = None


class RenameGameRequest(BaseModel):
    label: str


class AskCoachRequest(BaseModel):
    move_history: str = ""
    question: str
    attempted_col: int | None = None
    reveal_solution: bool = True
    conversation_history: list[dict[str, str]] = Field(default_factory=list)
    recent_coach_note: str | None = None


_QUESTION_COL_RE = re.compile(
    r"(?:\bcol(?:umn)?\s*([1-7])\b|\bc([1-7])\b|\b([1-7])\s*(?:vs\.?|versus|instead of|over)\s*(?:col(?:umn)?\s*)?([1-7])\b)",
    re.IGNORECASE,
)


def _extract_mentioned_cols(question: str) -> list[int]:
    cols: list[int] = []
    for match in _QUESTION_COL_RE.finditer(question):
        for grp in match.groups():
            if grp is not None:
                c = int(grp)
                if 1 <= c <= 7 and c not in cols:
                    cols.append(c)
    return cols


@app.post("/api/ask-coach")
def ask_coach_endpoint(req: AskCoachRequest) -> dict[str, Any]:
    cleaned_q = req.question.strip()
    if not cleaned_q:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")
    if len(cleaned_q) > 300:
        raise HTTPException(status_code=400, detail="Question must be 300 characters or fewer.")

    board = _parse_board(req.move_history)
    if req.attempted_col is not None and not (1 <= req.attempted_col <= 7):
        raise HTTPException(status_code=400, detail="attempted_col must be between 1 and 7.")

    cleaned_history: list[dict[str, str]] = []
    for entry in req.conversation_history:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        content = entry.get("content")
        if role in ("user", "assistant") and isinstance(content, str) and content.strip():
            cleaned_history.append({"role": role, "content": content.strip()[:400]})
    cleaned_history = cleaned_history[-8:]

    mentioned_cols = _extract_mentioned_cols(cleaned_q)
    if not mentioned_cols and cleaned_history:
        for entry in reversed(cleaned_history):
            prior_cols = _extract_mentioned_cols(entry["content"])
            if prior_cols:
                mentioned_cols = prior_cols
                break

    recent_note = (
        req.recent_coach_note.strip()[:400]
        if isinstance(req.recent_coach_note, str) and req.recent_coach_note.strip()
        else None
    )

    qa_context = build_qa_position_context(
        board=board,
        solver=solver,
        mentioned_cols=mentioned_cols,
        attempted_col=req.attempted_col,
        reveal_solution=req.reveal_solution,
    )
    return narrator.answer_coach_question(
        question=cleaned_q,
        qa_context=qa_context,
        reveal_solution=req.reveal_solution,
        mentioned_cols=mentioned_cols,
        conversation_history=cleaned_history,
        recent_coach_note=recent_note,
    )


@app.get("/api/games")
def list_saved_games() -> dict[str, Any]:
    games = game_store.list_games()
    return {"games": games, "count": len(games)}


@app.post("/api/games", status_code=201)
def save_game_endpoint(req: SaveGameRequest) -> dict[str, Any]:
    sanitized, final_board = _sanitize_and_validate_move_string(req.move_history)
    result = req.result
    if result is None:
        if final_board.winner == req.user_player:
            result = "win"
        elif final_board.winner == "draw":
            result = "draw"
        elif final_board.winner in (1, 2):
            result = "loss"
        else:
            result = "in_progress"

    try:
        return game_store.save_game(
            move_history=sanitized,
            user_player=req.user_player,
            difficulty=req.difficulty,
            result=result,
            blunders=req.blunders,
            mistakes=req.mistakes,
            source=req.source,
            label=req.label,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.patch("/api/games/{game_id}")
def rename_game_endpoint(game_id: str, req: RenameGameRequest) -> dict[str, Any]:
    try:
        updated = game_store.rename_game(game_id, req.label)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Game {game_id!r} not found.")
    return updated


@app.delete("/api/games/{game_id}")
def delete_game_endpoint(game_id: str) -> dict[str, Any]:
    deleted = game_store.delete_game(game_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Game {game_id!r} not found.")
    return {"deleted": True, "id": game_id}


def _profile_with_weaknesses(profile: dict[str, Any]) -> dict[str, Any]:
    out = dict(profile)
    out["top_weaknesses"] = profile_store.top_weaknesses(limit=3)
    return out


@app.get("/api/llm/status")
def llm_status() -> dict[str, Any]:
    return narrator.check_health()


@app.get("/api/profile")
def get_profile() -> dict[str, Any]:
    return _profile_with_weaknesses(profile_store.load())


@app.post("/api/profile/reset")
def reset_profile() -> dict[str, Any]:
    return _profile_with_weaknesses(profile_store.reset())


@app.post("/api/profile/mistake")
def record_mistake_endpoint(req: RecordMistakeRequest) -> dict[str, Any]:
    if not req.concept:
        raise HTTPException(status_code=400, detail="concept must be non-empty.")
    if not (1 <= req.attempted_col <= 7):
        raise HTTPException(status_code=400, detail="attempted_col must be in 1..7.")
    if req.difficulty not in DIFFICULTIES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid difficulty {req.difficulty!r}; expected one of {DIFFICULTIES}.",
        )
    profile = profile_store.record_mistake(
        concept=req.concept,
        quality=req.quality,
        attempted_col=req.attempted_col,
        best_moves=req.best_moves,
        difficulty=req.difficulty,
    )
    return _profile_with_weaknesses(profile)


@app.post("/api/record-game")
def record_game_endpoint(req: RecordGameRequest) -> dict[str, Any]:
    try:
        profile = profile_store.record_game(
            difficulty=req.difficulty,
            user_player=req.user_player,
            result=req.result,
            blunders=req.blunders,
            mistakes=req.mistakes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _profile_with_weaknesses(profile)


@app.post("/api/narrate-intervention")
def narrate_intervention_endpoint(req: NarrateInterventionRequest) -> dict[str, Any]:
    if req.strictness not in ("fundamentals", "strict"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid strictness {req.strictness!r}; expected 'fundamentals' or 'strict'.",
        )
    if req.stage not in ("all", "tier1", "details"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid stage {req.stage!r}; expected 'all', 'tier1', or 'details'.",
        )
    board = _parse_board(req.move_history)
    if board.is_terminal:
        raise HTTPException(status_code=400, detail="Game is already terminal.")
    if req.attempted_col not in board.legal_moves():
        raise HTTPException(
            status_code=400,
            detail=f"Column {req.attempted_col} is not a legal move in position {req.move_history!r}.",
        )

    attempted_drop_row = board.get_drop_row(req.attempted_col)
    if attempted_drop_row is None:
        raise HTTPException(status_code=400, detail=f"Column {req.attempted_col} is full.")

    try:
        evaluation = coach.evaluate_move(
            req.move_history, req.attempted_col, strictness=req.strictness
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    primary_concept = evaluation.get("primary_concept")
    tactics_summary = evaluation.get("tactics_summary", {})
    current_ply = len(req.move_history) + 1
    # Compute habit summary BEFORE recording the current mistake, strictly earlier plies
    habit_summary = profile_store.get_habit_summary(
        primary_concept, req.session_mistakes, current_ply=current_ply
    )

    if req.record_habit and evaluation.get("should_intervene") and primary_concept:
        profile_store.record_mistake(
            concept=primary_concept,
            quality=evaluation["quality"],
            attempted_col=req.attempted_col,
            best_moves=evaluation["best_moves"],
            difficulty=req.difficulty,
            game_phase=tactics_summary.get("game_phase"),
            subtype=tactics_summary.get("tactical_subtype"),
        )

    return narrator.narrate_intervention(
        evaluation=evaluation,
        attempted_col=req.attempted_col,
        attempted_drop_row=attempted_drop_row,
        habit_summary=habit_summary,
        move_history=req.move_history,
        stage=req.stage,
        prior_attempts_this_turn=req.prior_attempts_this_turn,
    )


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"status": "ok", "book_loaded": solver.is_book_loaded}


@app.post("/api/board-state")
def get_board_state(req: BoardStateRequest) -> dict[str, Any]:
    board = _parse_board(req.move_history)
    return _serialize_board(board)


@app.post("/api/move")
def submit_move(req: MoveRequest) -> dict[str, Any]:
    if req.coaching_mode not in ("live", "postgame"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid coaching_mode {req.coaching_mode!r}; expected 'live' or 'postgame'.",
        )
    if req.strictness not in ("fundamentals", "strict"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid strictness {req.strictness!r}; expected 'fundamentals' or 'strict'.",
        )
    board = _parse_board(req.move_history)
    if board.is_terminal:
        raise HTTPException(status_code=400, detail="Game is already terminal.")
    if req.col not in board.legal_moves():
        raise HTTPException(
            status_code=400,
            detail=f"Column {req.col} is not a legal move in position {req.move_history!r}.",
        )

    drop_row = board.get_drop_row(req.col)
    try:
        evaluation = coach.evaluate_move(
            req.move_history, req.col, strictness=req.strictness
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if (
        req.coaching_mode == "live"
        and evaluation["should_intervene"]
        and not req.force_play
    ):
        return {
            "status": "intervened",
            "attempted_col": req.col,
            "attempted_drop_row": drop_row,
            "score_summary": evaluation["score_summary"],
            "big_picture_note": evaluation["big_picture_note"],
            "evaluation": evaluation,
            "board": _serialize_board(board),
        }

    board.play(req.col)
    return {
        "status": "committed",
        "played_col": req.col,
        "drop_row": drop_row,
        "score_summary": evaluation["score_summary"],
        "big_picture_note": evaluation["big_picture_note"],
        "evaluation": evaluation,
        "board": _serialize_board(board),
    }


@app.post("/api/bot-move")
def make_bot_move(req: BotMoveRequest) -> dict[str, Any]:
    board = _parse_board(req.move_history)
    if board.is_terminal:
        raise HTTPException(status_code=400, detail="Game is already terminal.")

    try:
        choice = choose_bot_move(req.move_history, req.difficulty, solver)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    bot_col = choice["col"]
    drop_row = board.get_drop_row(bot_col)
    board.play(bot_col)
    return {
        "bot_col": bot_col,
        "drop_row": drop_row,
        "reason_tag": choice["reason_tag"],
        "board": _serialize_board(board),
    }


def _sanitize_and_validate_move_string(raw: str) -> tuple[str, Board]:
    """Strip whitespace/commas/hyphens and validate move legality with clear HTTP 400 messages."""
    sanitized = raw.replace(" ", "").replace("\t", "").replace("\n", "").replace("\r", "").replace(",", "").replace("-", "")
    if not sanitized:
        raise HTTPException(status_code=400, detail="Move string cannot be empty.")

    board = Board()
    for idx, ch in enumerate(sanitized):
        move_num = idx + 1
        if ch not in "1234567":
            raise HTTPException(
                status_code=400,
                detail=f"Invalid character at move {move_num}: only columns 1 through 7 are allowed.",
            )
        if board.is_terminal:
            raise HTTPException(
                status_code=400,
                detail=f"Move {move_num} occurs after the game has already ended.",
            )
        col = int(ch)
        if board.get_drop_row(col) is None:
            raise HTTPException(
                status_code=400,
                detail=f"Move {move_num} (Column {col}) is illegal because Column {col} is already full.",
            )
        board.play(col)
    return sanitized, board


@app.post("/api/analyze-game")
def analyze_game_endpoint(req: AnalyzeGameRequest) -> dict[str, Any]:
    if req.user_player not in (1, 2):
        raise HTTPException(
            status_code=400,
            detail=f"user_player must be 1 or 2, got {req.user_player}.",
        )
    sanitized, final_board = _sanitize_and_validate_move_string(req.move_history)
    try:
        analysis = coach.analyze_game(sanitized, req.user_player)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    ai_summary = None
    if req.include_ai_summary:
        profile_summary = {"top_weaknesses": profile_store.top_weaknesses(limit=3)}
        ai_summary = narrator.narrate_postgame_summary(
            game_analysis=analysis,
            profile_summary=profile_summary,
            user_player=req.user_player,
        )

    analysis["sanitized_move_history"] = sanitized
    analysis["final_winner"] = final_board.winner
    analysis["final_winning_cells"] = [[r, c + 1] for r, c in final_board.winning_cells]
    analysis["ai_summary"] = ai_summary
    return analysis


if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_path))
