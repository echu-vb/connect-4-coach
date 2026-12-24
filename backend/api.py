"""Stateless FastAPI backend for the local Connect 4 Coaching App."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.board import Board
from backend.bots import choose_bot_move
from backend.coach import Connect4Coach
from backend.solver_bridge import SolverBridge

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="Connect 4 Coach API", version="0.1.0")

# Shared solver & coach instances so the LRU cache stays warm across requests.
solver = SolverBridge()
coach = Connect4Coach(solver)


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
    move_history: str = Field(..., min_length=1)
    user_player: int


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
            "evaluation": evaluation,
            "board": _serialize_board(board),
        }

    board.play(req.col)
    return {
        "status": "committed",
        "played_col": req.col,
        "drop_row": drop_row,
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


@app.post("/api/analyze-game")
def analyze_game_endpoint(req: AnalyzeGameRequest) -> dict[str, Any]:
    if req.user_player not in (1, 2):
        raise HTTPException(
            status_code=400,
            detail=f"user_player must be 1 or 2, got {req.user_player}.",
        )
    _parse_board(req.move_history)
    try:
        return coach.analyze_game(req.move_history, req.user_player)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


if FRONTEND_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_path))
