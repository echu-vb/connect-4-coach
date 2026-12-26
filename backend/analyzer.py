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
        elif fork_info["is_fork"] and fork_info["fork_type"] in ("multi_column", "stacked_vertical"):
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
            elif geom["extends_to_three"]:
                event_tag = "builds_connection"
                summary = (
                    f"{subject} {verb} Column {col} (Row {row_1}), building a connected threat."
                )
            elif geom["connects_friendly_pair"]:
                event_tag = "builds_pair"
                summary = (
                    f"{subject} {verb} Column {col} (Row {row_1}), building a 2-in-a-row pair."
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
        elif reply["event_tag"] in ("creates_immediate_threat", "builds_connection", "builds_pair"):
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


def _check_bottom_row_pair_info(
    board_before: Board, played_col: int, player: int
) -> dict[str, Any]:
    """Detect adjacent capped bottom-row pair or 1-square split gap on Row 0."""
    drop_row = board_before.get_drop_row(played_col)
    if drop_row != 0:
        return {"type": None}

    opponent = 3 - player
    row0 = board_before.grid[0]
    c0 = played_col - 1

    # Check adjacent friendly disc on left or right
    for dc in (-1, 1):
        friend_c = c0 + dc
        if 0 <= friend_c < COLS and row0[friend_c] == player:
            # Opposite sides of the pair [min_c, max_c]
            min_c, max_c = min(c0, friend_c), max(c0, friend_c)
            left_c = min_c - 1
            right_c = max_c + 1
            left_blocked = left_c < 0 or row0[left_c] == opponent
            right_blocked = right_c >= COLS or row0[right_c] == opponent
            if left_blocked and not right_blocked:
                return {
                    "type": "adjacent_capped",
                    "pair_cols": [min_c + 1, max_c + 1],
                    "blocked_col": left_c + 1 if left_c >= 0 else None,
                    "open_col": right_c + 1,
                }
            if right_blocked and not left_blocked:
                return {
                    "type": "adjacent_capped",
                    "pair_cols": [min_c + 1, max_c + 1],
                    "blocked_col": right_c + 1 if right_c < COLS else None,
                    "open_col": left_c + 1,
                }

    # Check split pair with a 1-square empty gap on Row 0
    for dc in (-2, 2):
        friend_c = c0 + dc
        mid_c = c0 + (dc // 2)
        if 0 <= friend_c < COLS and row0[friend_c] == player and row0[mid_c] == 0:
            min_c, max_c = min(c0, friend_c), max(c0, friend_c)
            return {
                "type": "split_gap",
                "pair_cols": [min_c + 1, max_c + 1],
                "gap_col": mid_c + 1,
            }

    return {"type": None}


def build_big_picture_note(
    board_before: Board,
    played_col: int,
    score_summary: dict[str, Any],
    tactics: dict[str, Any],
) -> str | None:
    """Generate a concise, honest, non-judgmental strategic note for committed moves."""
    player = board_before.current_player
    opponent = 3 - player

    if tactics.get("is_immediate_win"):
        return "Winning four-in-a-row completed."
    if tactics.get("creates_fork"):
        return (
            f"Strong tactic. Dropping in Column {played_col} creates two winning threats "
            "at once that your opponent cannot both stop."
        )
    opp_wins = tactics.get("opponent_immediate_win_cols") or []
    if opp_wins and played_col in opp_wins:
        return f"Good defensive read. Blocking Column {played_col} stopped an immediate four-in-a-row."

    move_count = len(board_before.move_history)
    drop_row = board_before.get_drop_row(played_col)

    if move_count < 6:
        if played_col == 4 and drop_row is not None and drop_row <= 1:
            return (
                "Claiming Column 4 anchors the center, where one disc participates in the most "
                "horizontal and diagonal lines."
            )
        pair_info = _check_bottom_row_pair_info(board_before, played_col, player)
        if pair_info["type"] == "adjacent_capped":
            p1, p2 = pair_info["pair_cols"]
            open_col = pair_info["open_col"]
            blocked_col = pair_info["blocked_col"]
            if blocked_col is not None:
                return (
                    f"Columns {p1} and {p2} form a pair on the bottom row, but your opponent already "
                    f"blocks Column {blocked_col}. Watch whether they cap Column {open_col} to close that line."
                )
        if pair_info["type"] == "split_gap":
            p1, p2 = pair_info["pair_cols"]
            return (
                f"Leaving an open gap between Columns {p1} and {p2} keeps both sides flexible "
                "and avoids getting boxed in on one edge."
            )
        col4_row = board_before.get_drop_row(4)
        if col4_row is not None and col4_row <= 1 and played_col in (1, 7):
            return (
                "Edge columns participate in fewer winning lines than the middle. "
                "Look to contest the center columns as the board develops."
            )
        if drop_row is not None and drop_row > 0 and board_before.grid[drop_row - 1][played_col - 1] == opponent:
            return (
                f"Stacking on top of your opponent's disc in Column {played_col} without a threat "
                "leaves the bottom row open for them to connect. Look to stay low near the center."
            )
        return None

    # Midgame / Endgame threat balance
    after = board_before.clone()
    if played_col in after.legal_moves():
        after.play(played_col)
    if after.is_terminal:
        return None

    before_positions = {(t["row"], t["col"]) for t in find_threats(board_before, player)}
    my_threats_after = find_threats(after, player)
    opp_threats_after = find_threats(after, opponent)

    for t in my_threats_after:
        if not t["playable_now"] and (t["row"], t["col"]) not in before_positions:
            return (
                f"Building a threat on Row {t['row'] + 1} in Column {t['col']} adds "
                "long-term pressure as the stacks rise."
            )

    my_count = len(my_threats_after)
    opp_count = len(opp_threats_after)
    if my_count > 0 or opp_count > 0:
        my_word = "threat" if my_count == 1 else "threats"
        opp_word = "threat" if opp_count == 1 else "threats"
        return (
            f"Board balance: you hold {my_count} future {my_word} while your opponent "
            f"holds {opp_count} {opp_word}."
        )
    return None


def _fmt_sq(row: int, col_0: int) -> str:
    return f"Col {col_0 + 1}, Row {row + 1}"


def _axis_direction_name(dr: int, dc: int) -> str:
    if dr == 0:
        return "horizontal"
    if dc == 0:
        return "vertical"
    return "diagonal"


def build_board_snapshot(board: Board) -> dict[str, Any]:
    """Return a pure-geometry full snapshot of the board for grounded Q&A."""
    grid = board.grid
    black_discs: list[str] = []
    white_discs: list[str] = []

    for col_0 in range(COLS):
        for row in range(ROWS):
            val = grid[row][col_0]
            if val == 1:
                black_discs.append(_fmt_sq(row, col_0))
            elif val == 2:
                white_discs.append(_fmt_sq(row, col_0))

    next_landing_by_col: dict[str, str] = {}
    for col_1 in range(1, COLS + 1):
        drop_r = board.get_drop_row(col_1)
        next_landing_by_col[f"Col {col_1}"] = "FULL" if drop_r is None else f"Row {drop_r + 1}"

    existing_lines: dict[str, list[dict[str, Any]]] = {"black": [], "white": []}
    seen: dict[int, set[tuple[str, tuple[str, ...]]]] = {1: set(), 2: set()}

    for dr, dc in _DIRECTIONS:
        direction = _axis_direction_name(dr, dc)
        for row in range(ROWS):
            for col_0 in range(COLS):
                r_end = row + (WIN_LENGTH - 1) * dr
                c_end = col_0 + (WIN_LENGTH - 1) * dc
                if not (0 <= r_end < ROWS and 0 <= c_end < COLS):
                    continue
                window = [(row + i * dr, col_0 + i * dc) for i in range(WIN_LENGTH)]
                vals = [grid[r][c] for r, c in window]
                for player, key in ((1, "black"), (2, "white")):
                    opponent = 3 - player
                    if opponent in vals:
                        continue
                    count = vals.count(player)
                    if count < 2:
                        continue
                    discs = [_fmt_sq(r, c) for r, c in window if grid[r][c] == player]
                    sig = (direction, tuple(sorted(discs)))
                    if sig in seen[player]:
                        continue
                    seen[player].add(sig)
                    open_squares = [_fmt_sq(r, c) for r, c in window if grid[r][c] == 0]
                    existing_lines[key].append(
                        {
                            "direction": direction,
                            "length": count,
                            "discs": discs,
                            "open_squares": open_squares,
                        }
                    )

    ascii_rows: list[str] = []
    symbol = {0: ".", 1: "B", 2: "W"}
    for row in range(ROWS - 1, -1, -1):
        cells = " ".join(symbol[grid[row][col_0]] for col_0 in range(COLS))
        ascii_rows.append(f"R{row + 1}: {cells}")
    ascii_rows.append("    C1 C2 C3 C4 C5 C6 C7")
    ascii_rows.append("B=Black(P1), W=White(P2), .=Empty")

    return {
        "black_discs": black_discs,
        "white_discs": white_discs,
        "next_landing_by_col": next_landing_by_col,
        "existing_lines": existing_lines,
        "ascii_grid": "\n".join(ascii_rows),
    }


def describe_move_lines(
    board: Board,
    col: int,
    player: int,
    refutation_line: list[int] | None = None,
) -> dict[str, Any]:
    """Describe exact line geometry after ``player`` drops in legal ``col`` (1..7)."""
    row = board.get_drop_row(col)
    if row is None:
        return {
            "active_axes": [],
            "new_winning_threats": [],
            "blocks_opponent_threats": [],
            "opponent_reply_reason": "column is full",
        }

    col_0 = col - 1
    opponent = 3 - player
    opp_threats_before = find_threats(board, opponent)
    blocks_opponent_threats = [
        _fmt_sq(t["row"], t["col"] - 1)
        for t in opp_threats_before
        if t["row"] == row and t["col"] == col
    ]
    my_threats_before_pos = {(t["row"], t["col"]) for t in find_threats(board, player)}

    after = board.clone()
    after.play(col)
    grid = after.grid

    best_by_axis: dict[tuple[int, int], dict[str, Any]] = {}
    for dr, dc in _DIRECTIONS:
        direction = _axis_direction_name(dr, dc)
        for offset in range(-(WIN_LENGTH - 1), 1):
            r0 = row + offset * dr
            c0 = col_0 + offset * dc
            r3 = r0 + (WIN_LENGTH - 1) * dr
            c3 = c0 + (WIN_LENGTH - 1) * dc
            if not (0 <= r0 < ROWS and 0 <= c0 < COLS and 0 <= r3 < ROWS and 0 <= c3 < COLS):
                continue
            window = [(r0 + i * dr, c0 + i * dc) for i in range(WIN_LENGTH)]
            vals = [grid[r][c] for r, c in window]
            if opponent in vals:
                continue
            friendly_count = vals.count(player)
            if friendly_count < 2:
                continue
            linked_discs = [
                _fmt_sq(r, c)
                for r, c in window
                if grid[r][c] == player and not (r == row and c == col_0)
            ]
            open_squares = [_fmt_sq(r, c) for r, c in window if grid[r][c] == 0]
            candidate = {
                "direction": direction,
                "friendly_count": friendly_count,
                "linked_discs": linked_discs,
                "open_squares": open_squares,
                "creates_winning_threat": friendly_count >= 3,
            }
            prev = best_by_axis.get((dr, dc))
            if prev is None or friendly_count > prev["friendly_count"]:
                best_by_axis[(dr, dc)] = candidate

    active_axes = list(best_by_axis.values())

    new_winning_threats: list[dict[str, Any]] = []
    if not after.is_terminal:
        for t in find_threats(after, player):
            if (t["row"], t["col"]) not in my_threats_before_pos:
                new_winning_threats.append(
                    {
                        "square": _fmt_sq(t["row"], t["col"] - 1),
                        "playable_now": bool(t["playable_now"]),
                    }
                )

    opponent_reply_reason = "general positional reply"
    if not after.is_terminal and refutation_line:
        reply_col = refutation_line[0]
        if reply_col in after.legal_moves():
            reply_geom = evaluate_square_geometry(after, reply_col, opponent)
            reply_fork = detect_fork_after_move(after, reply_col, opponent)
            reply_sim = after.clone()
            reply_row = reply_sim.play(reply_col)
            if reply_sim.is_terminal and reply_sim.winner == opponent:
                opponent_reply_reason = (
                    f"opponent wins immediately at Col {reply_col}, Row {reply_row + 1}"
                )
            elif reply_fork["is_fork"]:
                opponent_reply_reason = (
                    f"opponent replies at Col {reply_col}, Row {reply_row + 1} creating a fork"
                )
            elif reply_geom["extends_to_three"]:
                opponent_reply_reason = (
                    f"opponent replies at Col {reply_col}, Row {reply_row + 1} creating a 3-in-a-row threat"
                )
            elif reply_geom["connects_friendly_pair"]:
                opponent_reply_reason = (
                    f"opponent replies at Col {reply_col}, Row {reply_row + 1} building a 2-in-a-row pair"
                )
            elif reply_col == 4:
                opponent_reply_reason = (
                    f"opponent claims center at Col 4, Row {reply_row + 1}"
                )
            else:
                opponent_reply_reason = (
                    f"opponent replies at Col {reply_col}, Row {reply_row + 1} (general positional reply)"
                )

    return {
        "active_axes": active_axes,
        "new_winning_threats": new_winning_threats,
        "blocks_opponent_threats": blocks_opponent_threats,
        "opponent_reply_reason": opponent_reply_reason,
    }


def build_qa_position_context(
    board: Board,
    solver: Any,
    mentioned_cols: list[int],
    attempted_col: int | None,
    reveal_solution: bool,
) -> dict[str, Any]:
    """Build a compact, 100% solver-verified JSON fact bundle for Ask Coach Q&A."""
    from backend.solver_bridge import describe_solver_score

    player = board.current_player
    opponent = 3 - player
    move_count = len(board.move_history)
    if move_count < 8:
        game_phase = "opening"
    elif move_count < 24:
        game_phase = "midgame"
    else:
        game_phase = "endgame"

    player_label = "Black (Player 1)" if player == 1 else "White (Player 2)"

    board_snapshot = build_board_snapshot(board)

    if board.is_terminal:
        return {
            "is_terminal": True,
            "winner": board.winner,
            "current_player": player_label,
            "move_number": move_count,
            "game_phase": game_phase,
            "active_threats": {"you": [], "opponent": []},
            "best_score_desc": describe_solver_score(None, move_count),
            "best_moves": [],
            "board_snapshot": board_snapshot,
            "analyzed_columns": [],
        }

    analysis = solver.analyze_position(board.move_history)
    legal_moves = board.legal_moves()
    best_moves = analysis["best_moves"]
    best_score_desc = describe_solver_score(analysis["best_score"], move_count)

    my_threats = [
        {"col": t["col"], "row_1_indexed": t["row"] + 1, "playable_now": t["playable_now"]}
        for t in find_threats(board, player)
    ]
    opp_threats = [
        {"col": t["col"], "row_1_indexed": t["row"] + 1, "playable_now": t["playable_now"]}
        for t in find_threats(board, opponent)
    ]

    # Select up to 4 unique legal columns to analyze in detail
    candidate_cols: list[int] = []
    for c in mentioned_cols:
        if c in legal_moves and c not in candidate_cols:
            candidate_cols.append(c)
    if attempted_col is not None and attempted_col in legal_moves and attempted_col not in candidate_cols:
        candidate_cols.append(attempted_col)
    if reveal_solution:
        for c in best_moves[:2]:
            if c in legal_moves and c not in candidate_cols:
                candidate_cols.append(c)
    candidate_cols = candidate_cols[:4]

    analyzed_columns: list[dict[str, Any]] = []
    for col in candidate_cols:
        tactics = analyze_move_tactics(board, col, best_moves)
        geom = tactics["attempted_geometry"]
        score = analysis["column_scores"][col]
        score_desc = describe_solver_score(score, move_count)
        pair_info = _check_bottom_row_pair_info(board, col, player)

        after = board.clone()
        after.play(col)
        ref_narrative = ""
        pv: list[int] = []
        if not after.is_terminal:
            pv = solver.get_principal_variation(board.move_history + str(col), max_plies=3)
            if pv:
                ref_narrative = explain_refutation_line(board, col, pv, max_steps=3)["narrative"]
        line_details = describe_move_lines(board, col, player, refutation_line=pv)

        analyzed_columns.append(
            {
                "col": col,
                "row_1_indexed": geom["row_1_indexed"],
                "score": score,
                "score_label": score_desc["plain_label"],
                "horizon": score_desc["horizon"],
                "tactical_flags": {
                    "is_immediate_win": tactics["is_immediate_win"],
                    "blocks_immediate_win": bool(tactics["opponent_immediate_win_cols"])
                    and col in tactics["opponent_immediate_win_cols"],
                    "is_suicide_move": tactics["is_suicide_move"],
                    "suicide_cell": (
                        {
                            "col": tactics["suicide_cell"]["col"],
                            "row_1_indexed": tactics["suicide_cell"]["row"] + 1,
                        }
                        if tactics["suicide_cell"]
                        else None
                    ),
                    "creates_fork": tactics["creates_fork"],
                    "allows_opponent_fork": tactics["allows_opponent_fork"],
                },
                "geometry": {
                    "connects_friendly_pair": geom["connects_friendly_pair"],
                    "extends_to_three": geom["extends_to_three"],
                    "sits_on_opponent": geom["sits_on_opponent"],
                    "blocked_on_one_side": pair_info["type"] == "adjacent_capped",
                    "split_gap_pair": pair_info["type"] == "split_gap",
                },
                "line_details": line_details,
                "refutation_narrative": ref_narrative,
            }
        )

    exposed_best_moves = (
        best_moves
        if reveal_solution
        else [c for c in best_moves if c in mentioned_cols]
    )

    return {
        "is_terminal": False,
        "current_player": player_label,
        "move_number": move_count + 1,
        "game_phase": game_phase,
        "active_threats": {"you": my_threats[:6], "opponent": opp_threats[:6]},
        "best_score_desc": best_score_desc,
        "best_moves": exposed_best_moves,
        "board_snapshot": board_snapshot,
        "analyzed_columns": analyzed_columns,
    }
