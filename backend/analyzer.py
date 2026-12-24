"""Pure-geometry Connect 4 tactical pattern detector.

Never invokes ``SolverBridge`` so tactical analysis remains well under 2 ms.

Coordinate conventions:
- External ``col`` values are 1-indexed (``1..7``).
- ``row`` values are 0-indexed from the bottom (``0..5``).
- Winning line segments use ``(row, col)`` tuples with 0-indexed ``row`` and
  1-indexed ``col``.
"""

from __future__ import annotations

from typing import Any

from backend.board import COLS, ROWS, WIN_LENGTH, Board

_DIRECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1),   # horizontal
    (1, 0),   # vertical
    (1, 1),   # diagonal up-right
    (1, -1),  # diagonal up-left
)


def _winning_segments_through(
    grid: list[list[int]],
    row: int,
    col_0: int,
    player: int,
) -> list[list[tuple[int, int]]]:
    """Return all 4-cell winning segments for ``player`` passing through ``(row, col_0)``.

    Returned coordinates use ``(row, col_1_indexed)``.
    """
    segments: list[list[tuple[int, int]]] = []
    for dr, dc in _DIRECTIONS:
        # Walk backward up to WIN_LENGTH - 1 steps to collect contiguous run
        r_start, c_start = row, col_0
        while (
            0 <= r_start - dr < ROWS
            and 0 <= c_start - dc < COLS
            and grid[r_start - dr][c_start - dc] == player
        ):
            r_start -= dr
            c_start -= dc

        run: list[tuple[int, int]] = []
        r, c = r_start, c_start
        while 0 <= r < ROWS and 0 <= c < COLS and grid[r][c] == player:
            run.append((r, c))
            r += dr
            c += dc

        if len(run) >= WIN_LENGTH:
            # Slice every length-4 window that includes (row, col_0)
            target_idx = run.index((row, col_0))
            first_start = max(0, target_idx - (WIN_LENGTH - 1))
            last_start = min(target_idx, len(run) - WIN_LENGTH)
            for s in range(first_start, last_start + 1):
                segments.append(
                    [(rr, cc + 1) for rr, cc in run[s : s + WIN_LENGTH]]
                )
    return segments


def find_threats(board: Board, player: int) -> list[dict[str, Any]]:
    """Find every empty cell where ``player`` would immediately complete 4-in-a-row."""
    drop_rows: list[int | None] = [
        board.get_drop_row(col_1) for col_1 in range(1, COLS + 1)
    ]
    threats: list[dict[str, Any]] = []
    grid = board.grid

    for row in range(ROWS):
        for col_0 in range(COLS):
            if grid[row][col_0] != 0:
                continue
            grid[row][col_0] = player
            lines = _winning_segments_through(grid, row, col_0, player)
            grid[row][col_0] = 0
            if lines:
                threats.append(
                    {
                        "row": row,
                        "col": col_0 + 1,
                        "playable_now": row == drop_rows[col_0],
                        "parity": "odd" if (row + 1) % 2 == 1 else "even",
                        "lines": lines,
                    }
                )
    return threats


def detect_fork_after_move(board: Board, col: int, player: int) -> dict[str, Any]:
    """Detect whether playing ``col`` creates a valid fork for ``player``."""
    no_fork: dict[str, Any] = {
        "is_fork": False,
        "fork_type": None,
        "threat_cells": [],
    }
    if board.is_terminal or col not in board.legal_moves():
        return no_fork

    after = board.clone()
    after.play(col)

    # Immediate win or draw is not a fork
    if after.is_terminal:
        return no_fork

    # Guard: a double threat is invalid if the opponent wins immediately next turn
    opponent = 3 - player
    opp_threats = find_threats(after, opponent)
    if any(t["playable_now"] for t in opp_threats):
        return no_fork

    player_threats = find_threats(after, player)
    playable_threats = [t for t in player_threats if t["playable_now"]]

    # Type 1: multi_column (2+ distinct columns with playable_now threats)
    playable_cols = sorted({t["col"] for t in playable_threats})
    if len(playable_cols) >= 2:
        return {
            "is_fork": True,
            "fork_type": "multi_column",
            "threat_cells": playable_threats,
        }

    # Type 2: stacked_vertical (playable_now threat at (r, c) AND threat at (r+1, c))
    threats_by_pos = {(t["row"], t["col"]): t for t in player_threats}
    for t in playable_threats:
        above = threats_by_pos.get((t["row"] + 1, t["col"]))
        if above is not None:
            return {
                "is_fork": True,
                "fork_type": "stacked_vertical",
                "threat_cells": [t, above],
            }

    return no_fork


def _opponent_fork_reply_cols(after_board: Board, opponent: int) -> list[int]:
    """Return legal reply columns for ``opponent`` that create a valid fork."""
    if after_board.is_terminal:
        return []
    replies: list[int] = []
    for opp_col in after_board.legal_moves():
        if detect_fork_after_move(after_board, opp_col, opponent)["is_fork"]:
            replies.append(opp_col)
    return replies


def analyze_move_tactics(
    board: Board,
    played_col: int,
    best_moves: list[int],
) -> dict[str, Any]:
    """Analyze the tactical properties of ``played_col`` on ``board`` (before move)."""
    player = board.current_player
    opponent = 3 - player
    legal_moves = board.legal_moves()

    player_threats_before = find_threats(board, player)
    opp_threats_before = find_threats(board, opponent)

    immediate_win_cols = sorted(
        {t["col"] for t in player_threats_before if t["playable_now"]}
    )
    opponent_threat_details = [t for t in opp_threats_before if t["playable_now"]]
    opponent_immediate_win_cols = sorted(
        {t["col"] for t in opponent_threat_details}
    )

    is_immediate_win = played_col in immediate_win_cols
    missed_immediate_win = bool(immediate_win_cols) and not is_immediate_win

    if is_immediate_win:
        return {
            "is_immediate_win": True,
            "missed_immediate_win": False,
            "immediate_win_cols": immediate_win_cols,
            "missed_mandatory_block": False,
            "opponent_immediate_win_cols": opponent_immediate_win_cols,
            "opponent_threat_details": opponent_threat_details,
            "is_suicide_move": False,
            "suicide_cell": None,
            "creates_fork": False,
            "fork_details": {"is_fork": False, "fork_type": None, "threat_cells": []},
            "missed_fork": False,
            "missed_fork_cols": [],
            "allows_opponent_fork": False,
            "opponent_fork_reply_cols": [],
            "center_control_neglected": False,
            "creates_favorable_parity_threat": False,
            "new_favorable_parity_cells": [],
        }

    missed_mandatory_block = bool(opponent_immediate_win_cols) and (
        played_col not in opponent_immediate_win_cols
    )

    played_row = board.get_drop_row(played_col)
    after = board.clone()
    after.play(played_col)

    opp_threats_after = find_threats(after, opponent) if not after.is_terminal else []
    opp_has_immediate_win_after = any(t["playable_now"] for t in opp_threats_after)

    # Suicide move: dropping at (played_row, played_col) enables opponent win at (played_row + 1, played_col)
    suicide_cell: dict[str, Any] | None = None
    is_suicide_move = False
    if played_row is not None and not after.is_terminal:
        for t in opp_threats_after:
            if t["playable_now"] and t["col"] == played_col and t["row"] == played_row + 1:
                is_suicide_move = True
                suicide_cell = {
                    "row": played_row + 1,
                    "col": played_col,
                    "lines": t["lines"],
                }
                break

    # Forks for player
    fork_details = detect_fork_after_move(board, played_col, player)
    creates_fork = bool(fork_details["is_fork"])

    missed_fork_cols_raw: list[int] = []
    if not creates_fork:
        for col in legal_moves:
            if col == played_col:
                continue
            if detect_fork_after_move(board, col, player)["is_fork"]:
                missed_fork_cols_raw.append(col)
    # Prefer columns that are also in best_moves
    best_set = set(best_moves)
    missed_fork_cols = sorted(
        missed_fork_cols_raw,
        key=lambda c: (0 if c in best_set else 1, c),
    )
    missed_fork = bool(missed_fork_cols) and not creates_fork

    # Opponent fork allowance (only flagged if player had a legal move preventing all immediate opponent forks)
    allows_opponent_fork = False
    opponent_fork_reply_cols: list[int] = []
    if not after.is_terminal and not opp_has_immediate_win_after:
        replies = _opponent_fork_reply_cols(after, opponent)
        if replies:
            has_preventing_alt = False
            for alt_col in legal_moves:
                if alt_col == played_col:
                    continue
                alt_after = board.clone()
                alt_after.play(alt_col)
                if alt_after.is_terminal:
                    has_preventing_alt = True
                    break
                alt_opp_threats = find_threats(alt_after, opponent)
                if any(t["playable_now"] for t in alt_opp_threats):
                    continue
                if not _opponent_fork_reply_cols(alt_after, opponent):
                    has_preventing_alt = True
                    break
            if has_preventing_alt:
                allows_opponent_fork = True
                opponent_fork_reply_cols = replies

    center_control_neglected = (
        len(board.move_history) < 6 and (4 in best_moves) and (played_col != 4)
    )

    # Favorable parity floating threats (odd row for P1, even row for P2)
    desired_parity = "odd" if player == 1 else "even"
    new_favorable_parity_cells: list[dict[str, Any]] = []
    if not after.is_terminal and not opp_has_immediate_win_after:
        before_positions = {(t["row"], t["col"]) for t in player_threats_before}
        player_threats_after = find_threats(after, player)
        for t in player_threats_after:
            if (
                not t["playable_now"]
                and t["parity"] == desired_parity
                and (t["row"], t["col"]) not in before_positions
            ):
                new_favorable_parity_cells.append(t)
    creates_favorable_parity_threat = bool(new_favorable_parity_cells)

    return {
        "is_immediate_win": False,
        "missed_immediate_win": missed_immediate_win,
        "immediate_win_cols": immediate_win_cols,
        "missed_mandatory_block": missed_mandatory_block,
        "opponent_immediate_win_cols": opponent_immediate_win_cols,
        "opponent_threat_details": opponent_threat_details,
        "is_suicide_move": is_suicide_move,
        "suicide_cell": suicide_cell,
        "creates_fork": creates_fork,
        "fork_details": fork_details,
        "missed_fork": missed_fork,
        "missed_fork_cols": missed_fork_cols,
        "allows_opponent_fork": allows_opponent_fork,
        "opponent_fork_reply_cols": opponent_fork_reply_cols,
        "center_control_neglected": center_control_neglected,
        "creates_favorable_parity_threat": creates_favorable_parity_threat,
        "new_favorable_parity_cells": new_favorable_parity_cells,
    }
