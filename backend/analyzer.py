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


def _direction_name(lines: list[list[tuple[int, int]]]) -> str | None:
    """Infer primary threat direction from a list of 4-cell winning segments."""
    if not lines or len(lines[0]) < 2:
        return None
    (r0, c0), (r1, c1) = lines[0][0], lines[0][1]
    dr = r1 - r0
    dc = c1 - c0
    if dr == 0:
        return "horizontal"
    if dc == 0:
        return "vertical"
    return "diagonal"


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
            target_idx = run.index((row, col_0))
            first_start = max(0, target_idx - (WIN_LENGTH - 1))
            last_start = min(target_idx, len(run) - WIN_LENGTH)
            for s in range(first_start, last_start + 1):
                segments.append(
                    [(rr, cc + 1) for rr, cc in run[s : s + WIN_LENGTH]]
                )
    return segments


def _all_windows_through(row: int, col_0: int) -> list[list[tuple[int, int]]]:
    """Return every valid 4-cell segment on the 6x7 board containing ``(row, col_0)``."""
    windows: list[list[tuple[int, int]]] = []
    for dr, dc in _DIRECTIONS:
        for offset in range(-(WIN_LENGTH - 1), 1):
            r0 = row + offset * dr
            c0 = col_0 + offset * dc
            r3 = r0 + (WIN_LENGTH - 1) * dr
            c3 = c0 + (WIN_LENGTH - 1) * dc
            if 0 <= r0 < ROWS and 0 <= c0 < COLS and 0 <= r3 < ROWS and 0 <= c3 < COLS:
                windows.append(
                    [(r0 + i * dr, c0 + i * dc) for i in range(WIN_LENGTH)]
                )
    return windows


def evaluate_square_geometry(board: Board, col: int, player: int) -> dict[str, Any]:
    """Compute pure-geometry positional metrics for dropping ``player`` in ``col`` (1..7)."""
    row = board.get_drop_row(col)
    if row is None:
        raise ValueError(f"Column {col} is full.")
    col_0 = col - 1
    opponent = 3 - player
    grid = board.grid

    active_windows = 0
    max_line_after = 1
    connects_friendly_pair = False
    extends_to_three = False

    for window in _all_windows_through(row, col_0):
        vals = [grid[r][c] for r, c in window]
        if opponent in vals:
            continue
        active_windows += 1
        before_count = vals.count(player)
        after_count = before_count + 1
        if after_count > max_line_after:
            max_line_after = after_count
        if after_count >= 2 and before_count < 2:
            connects_friendly_pair = True
        if after_count >= 3 and before_count < 3:
            extends_to_three = True

    sits_on_opponent = row > 0 and grid[row - 1][col_0] == opponent

    return {
        "col": col,
        "row": row,
        "row_1_indexed": row + 1,
        "active_windows": active_windows,
        "max_line_after": max_line_after,
        "connects_friendly_pair": connects_friendly_pair,
        "extends_to_three": extends_to_three,
        "sits_on_opponent": sits_on_opponent,
        "is_edge_col": col in (1, 7),
        "is_center_zone": col in (3, 4, 5),
    }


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

    if after.is_terminal:
        return no_fork

    opponent = 3 - player
    opp_threats = find_threats(after, opponent)
    if any(t["playable_now"] for t in opp_threats):
        return no_fork

    player_threats = find_threats(after, player)
    playable_threats = [t for t in player_threats if t["playable_now"]]

    playable_cols = sorted({t["col"] for t in playable_threats})
    if len(playable_cols) >= 2:
        return {
            "is_fork": True,
            "fork_type": "multi_column",
            "threat_cells": playable_threats,
        }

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


def explain_refutation_line(
    board: Board,
    played_col: int,
    refutation_line: list[int],
    max_steps: int = 4,
) -> dict[str, Any]:
    """Simulate ``played_col`` followed by ``refutation_line`` using pure geometry."""
    if board.is_terminal or played_col not in board.legal_moves():
        return {"steps": [], "narrative": ""}

    sim = board.clone()
    sequence = [played_col] + list(refutation_line[:max_steps])
    steps: list[dict[str, Any]] = []

    for idx, col in enumerate(sequence):
        if sim.is_terminal or col not in sim.legal_moves():
            break
        actor = "you" if idx % 2 == 0 else "opponent"
        mover = sim.current_player
        other = 3 - mover

        # Inspect before playing
        opp_threats_before = find_threats(sim, other)
        opp_playable_before = {t["col"] for t in opp_threats_before if t["playable_now"]}
        my_threats_before = find_threats(sim, mover)
        my_playable_before = {t["col"] for t in my_threats_before if t["playable_now"]}
        geom = evaluate_square_geometry(sim, col, mover)
        fork_info = detect_fork_after_move(sim, col, mover)

        landing_row = sim.play(col)
        row_1 = landing_row + 1
        subject = "You" if actor == "you" else "Your opponent"
        verb = "play" if actor == "you" else "replies in"

        if sim.is_terminal and sim.winner == mover:
            event_tag = "immediate_win"
            if actor == "opponent":
                summary = f"Your opponent immediately wins at Column {col}, Row {row_1}."
            else:
                summary = f"You win immediately at Column {col}, Row {row_1}."
        elif fork_info["is_fork"]:
            event_tag = "creates_fork"
            fork_kind = (
                "a stacked vertical double threat"
                if fork_info["fork_type"] == "stacked_vertical"
                else "a double threat across two columns"
            )
            summary = f"{subject} {verb} Column {col} (Row {row_1}), creating {fork_kind}."
        elif col in opp_playable_before and col not in my_playable_before:
            event_tag = "forced_block"
            summary = f"{subject} must block at Column {col}, Row {row_1}."
        else:
            my_threats_after = find_threats(sim, mover) if not sim.is_terminal else []
            has_new_live_threat = any(t["playable_now"] for t in my_threats_after)
            if has_new_live_threat:
                event_tag = "creates_immediate_threat"
                summary = f"{subject} {verb} Column {col} (Row {row_1}), creating an immediate threat."
            elif col == 4 and geom["active_windows"] >= 6:
                event_tag = "takes_center_stack"
                summary = (
                    f"{subject} {verb} Column {col} (Row {row_1}), taking control of the center stack."
                )
            elif geom["connects_friendly_pair"]:
                event_tag = "builds_connection"
                summary = (
                    f"{subject} {verb} Column {col} (Row {row_1}), building a connected threat."
                )
            else:
                event_tag = "normal_reply"
                summary = f"{subject} {verb} Column {col} (Row {row_1})."

        steps.append(
            {
                "actor": actor,
                "col": col,
                "row_1_indexed": row_1,
                "event_tag": event_tag,
                "summary": summary,
            }
        )

    # Build a crisp 1-3 sentence plain-English narrative (no em dashes)
    narrative = ""
    if len(steps) >= 2:
        first = steps[0]
        reply = steps[1]
        if reply["event_tag"] == "immediate_win":
            narrative = (
                f"If you drop in Column {first['col']}, your opponent immediately wins "
                f"at Column {reply['col']}, Row {reply['row_1_indexed']}."
            )
        elif reply["event_tag"] == "creates_fork":
            narrative = (
                f"If you drop in Column {first['col']} (Row {first['row_1_indexed']}), "
                f"your opponent replies in Column {reply['col']} (Row {reply['row_1_indexed']}) "
                f"to create a double threat that cannot be blocked."
            )
        elif reply["event_tag"] == "takes_center_stack":
            narrative = (
                f"If you drop in Column {first['col']} (Row {first['row_1_indexed']}), "
                f"your opponent replies in Column {reply['col']} (Row {reply['row_1_indexed']}), "
                f"taking control of the center stack."
            )
            if len(steps) >= 3:
                narrative += f" Next, {steps[2]['summary'][0].lower() + steps[2]['summary'][1:]}"
        elif reply["event_tag"] in ("creates_immediate_threat", "builds_connection"):
            narrative = (
                f"If you drop in Column {first['col']} (Row {first['row_1_indexed']}), "
                f"{reply['summary'][0].lower() + reply['summary'][1:]}"
            )
            if len(steps) >= 3 and steps[2]["event_tag"] in ("forced_block", "immediate_win", "creates_fork"):
                narrative += f" Then {steps[2]['summary'][0].lower() + steps[2]['summary'][1:]}"
        else:
            narrative = (
                f"If you drop in Column {first['col']} (Row {first['row_1_indexed']}), "
                f"your opponent replies in Column {reply['col']} (Row {reply['row_1_indexed']})."
            )
            if len(steps) >= 3:
                narrative += f" {steps[2]['summary']}"
    elif len(steps) == 1:
        narrative = steps[0]["summary"]

    return {"steps": steps, "narrative": narrative}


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
    """Analyze the tactical and positional properties of ``played_col`` on ``board``."""
    player = board.current_player
    opponent = 3 - player
    legal_moves = board.legal_moves()
    ply_count = len(board.move_history)

    if ply_count < 8:
        game_phase = "opening"
    elif ply_count < 24:
        game_phase = "midgame"
    else:
        game_phase = "endgame"

    attempted_geometry = evaluate_square_geometry(board, played_col, player)
    best_move_geometry = (
        evaluate_square_geometry(board, best_moves[0], player)
        if best_moves and best_moves[0] in legal_moves
        else None
    )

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
            "game_phase": game_phase,
            "tactical_subtype": None,
            "attempted_geometry": attempted_geometry,
            "best_move_geometry": best_move_geometry,
            "center_stack_conceded": False,
            "missed_bottom_row_connection": False,
            "weak_edge_play": False,
            "unnecessary_vertical_stack": False,
        }

    missed_mandatory_block = bool(opponent_immediate_win_cols) and (
        played_col not in opponent_immediate_win_cols
    )

    played_row = board.get_drop_row(played_col)
    after = board.clone()
    after.play(played_col)

    opp_threats_after = find_threats(after, opponent) if not after.is_terminal else []
    opp_has_immediate_win_after = any(t["playable_now"] for t in opp_threats_after)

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

    fork_details = detect_fork_after_move(board, played_col, player)
    creates_fork = bool(fork_details["is_fork"])

    missed_fork_cols_raw: list[int] = []
    if not creates_fork:
        for col in legal_moves:
            if col == played_col:
                continue
            if detect_fork_after_move(board, col, player)["is_fork"]:
                missed_fork_cols_raw.append(col)
    best_set = set(best_moves)
    missed_fork_cols = sorted(
        missed_fork_cols_raw,
        key=lambda c: (0 if c in best_set else 1, c),
    )
    missed_fork = bool(missed_fork_cols) and not creates_fork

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
        ply_count < 6 and (4 in best_moves) and (played_col != 4)
    )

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

    # Tactical subtype for highest-priority active tactic
    tactical_subtype: str | None = None
    if missed_immediate_win:
        win_t = [t for t in player_threats_before if t["playable_now"]]
        if win_t:
            tactical_subtype = _direction_name(win_t[0]["lines"])
    elif missed_mandatory_block and opponent_threat_details:
        tactical_subtype = _direction_name(opponent_threat_details[0]["lines"])
    elif is_suicide_move and suicide_cell is not None:
        tactical_subtype = _direction_name(suicide_cell["lines"])
    elif allows_opponent_fork and opponent_fork_reply_cols:
        opp_fork = detect_fork_after_move(after, opponent_fork_reply_cols[0], opponent)
        if opp_fork["fork_type"] == "stacked_vertical":
            tactical_subtype = "stacked_vertical_fork"
        elif opp_fork["fork_type"] == "multi_column":
            tactical_subtype = "multi_column_fork"
    elif missed_fork and missed_fork_cols:
        my_fork = detect_fork_after_move(board, missed_fork_cols[0], player)
        if my_fork["fork_type"] == "stacked_vertical":
            tactical_subtype = "stacked_vertical_fork"
        elif my_fork["fork_type"] == "multi_column":
            tactical_subtype = "multi_column_fork"

    # Concrete positional flags (evaluated when no immediate tactical blunder/fork occurred)
    has_tactical_event = (
        missed_immediate_win
        or missed_mandatory_block
        or is_suicide_move
        or allows_opponent_fork
        or missed_fork
    )
    center_stack_conceded = False
    missed_bottom_row_connection = False
    weak_edge_play = False
    unnecessary_vertical_stack = False

    if not has_tactical_event:
        center_stack_conceded = (
            ply_count < 10
            and (4 in best_moves)
            and (played_col != 4)
            and (board.get_drop_row(4) is not None)
        )
        if best_move_geometry is not None:
            missed_bottom_row_connection = (
                ply_count < 10
                and best_move_geometry["row"] == 0
                and best_move_geometry["connects_friendly_pair"]
                and (
                    not (attempted_geometry["row"] == 0 and attempted_geometry["connects_friendly_pair"])
                    or (best_move_geometry["active_windows"] - attempted_geometry["active_windows"] >= 2)
                )
            )
            if played_col in (1, 7):
                for bm in best_moves:
                    if bm in (3, 4, 5):
                        bm_geom = evaluate_square_geometry(board, bm, player)
                        if bm_geom["active_windows"] - attempted_geometry["active_windows"] >= 3:
                            weak_edge_play = True
                            break
            unnecessary_vertical_stack = (
                attempted_geometry["sits_on_opponent"]
                and not attempted_geometry["extends_to_three"]
                and (
                    best_move_geometry["active_windows"] > attempted_geometry["active_windows"]
                    or (best_move_geometry["connects_friendly_pair"] and not best_move_geometry["sits_on_opponent"])
                )
            )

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
        "game_phase": game_phase,
        "tactical_subtype": tactical_subtype,
        "attempted_geometry": attempted_geometry,
        "best_move_geometry": best_move_geometry,
        "center_stack_conceded": center_stack_conceded,
        "missed_bottom_row_connection": missed_bottom_row_connection,
        "weak_edge_play": weak_edge_play,
        "unnecessary_vertical_stack": unnecessary_vertical_stack,
    }
