"""Deterministic Connect 4 coaching engine (zero LLM / zero network).

All human-facing strings refer to columns as ``"Column 1"``..``"Column 7"``
and rows as ``"Row 1"`` (bottom)..``"Row 6"`` (top), i.e., ``row + 1``.
All structured data dicts use 1-indexed ``col`` (``1..7``) and 0-indexed
``row`` (``0..5``).
"""

from __future__ import annotations

from typing import Any

from backend.analyzer import (
    analyze_move_tactics,
    build_big_picture_note,
    detect_fork_after_move,
    explain_refutation_line,
    find_threats,
)
from backend.board import Board
from backend.solver_bridge import SolverBridge, describe_solver_score

FUNDAMENTALS_INTERVENTION_CONCEPTS: frozenset[str] = frozenset(
    {
        "missed_immediate_win",
        "missed_mandatory_block",
        "suicide_move",
        "allows_opponent_fork",
        "missed_fork",
        "missed_short_win",
        "short_horizon_loss",
    }
)

CONCRETE_CONCEPTS: frozenset[str] = FUNDAMENTALS_INTERVENTION_CONCEPTS | frozenset(
    {
        "center_control",
        "center_stack_conceded",
        "missed_bottom_row_connection",
        "weak_edge_play",
        "unnecessary_vertical_stack",
    }
)


def _outcome(score: int | None) -> str:
    if score is None:
        return "loss"
    if score > 0:
        return "win"
    if score == 0:
        return "draw"
    return "loss"


def _fmt_cols(cols: list[int]) -> str:
    unique = sorted(set(cols))
    if not unique:
        return "none"
    if len(unique) == 1:
        return f"Column {unique[0]}"
    if len(unique) == 2:
        return f"Column {unique[0]} or Column {unique[1]}"
    return ", ".join(f"Column {c}" for c in unique[:-1]) + f", or Column {unique[-1]}"


def _select_primary_concept(
    tactics: dict[str, Any],
    best_desc: dict[str, Any] | None = None,
    played_desc: dict[str, Any] | None = None,
) -> str:
    if tactics["missed_immediate_win"]:
        return "missed_immediate_win"
    if tactics["missed_mandatory_block"]:
        return "missed_mandatory_block"
    if tactics["is_suicide_move"]:
        return "suicide_move"
    if tactics["allows_opponent_fork"]:
        return "allows_opponent_fork"
    if tactics["missed_fork"]:
        return "missed_fork"
    if best_desc is not None and played_desc is not None:
        best_mte = best_desc.get("moves_to_end")
        played_mte = played_desc.get("moves_to_end")
        if (
            best_desc.get("outcome") == "win"
            and best_mte is not None
            and best_mte <= 5
            and played_desc.get("outcome") in ("draw", "loss")
        ):
            return "missed_short_win"
        if (
            played_desc.get("outcome") == "loss"
            and played_mte is not None
            and played_mte <= 5
            and (
                best_desc.get("outcome") in ("win", "draw")
                or (best_mte is not None and best_mte >= played_mte + 4)
            )
        ):
            return "short_horizon_loss"
    if tactics["center_control_neglected"]:
        return "center_control"
    if tactics["center_stack_conceded"]:
        return "center_stack_conceded"
    if tactics["missed_bottom_row_connection"]:
        return "missed_bottom_row_connection"
    if tactics["weak_edge_play"]:
        return "weak_edge_play"
    if tactics["unnecessary_vertical_stack"]:
        return "unnecessary_vertical_stack"
    return "deep_positional_drop"


def _dedupe_cells(cells: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[int, int, str]] = set()
    out: list[dict[str, Any]] = []
    for cell in cells:
        key = (cell["row"], cell["col"], cell["kind"])
        if key not in seen:
            seen.add(key)
            out.append(cell)
    return out


def _dedupe_lines(lines: list[list[tuple[int, int]]]) -> list[list[tuple[int, int]]]:
    seen: set[tuple[tuple[int, int], ...]] = set()
    out: list[list[tuple[int, int]]] = []
    for line in lines:
        key = tuple(line)
        if key not in seen:
            seen.add(key)
            out.append(line)
    return out


_FOCUS_RECOMMENDATIONS: dict[str, str] = {
    "missed_immediate_win": (
        "Before dropping a disc, scan every playable square for an instant four-in-a-row of your own. "
        "Missing winning shots flips games immediately."
    ),
    "missed_mandatory_block": (
        "After each opponent move, check every playable square that would complete four in a row for them. "
        "Block live threats before building your own attack."
    ),
    "suicide_move": (
        "Before playing in a column, inspect the square directly above your landing spot. "
        "Avoid handing your opponent an immediate win on the next row up."
    ),
    "allows_opponent_fork": (
        "Watch out for moves that let your opponent build two winning threats at once. "
        "Contest the center and neutralize open three-in-a-rows before they branch into forks."
    ),
    "missed_fork": (
        "Look for double-threat moves: an open three-in-a-row across two columns or two threats stacked vertically in one column. "
        "Forks force wins even against careful defense."
    ),
    "center_control": (
        "In the opening, prioritize Column 4. Center discs join far more horizontal and diagonal four-in-a-rows than edge discs."
    ),
    "center_stack_conceded": (
        "Hold onto Column 4 during the opening and early midgame when it is playable and safe. "
        "Conceding the center stack gives your opponent more open winning lines."
    ),
    "missed_bottom_row_connection": (
        "Early in the game, look for bottom-row squares that link with your existing discs. "
        "Connected horizontal pairs on Row 1 create threats that spread toward both sides of the board."
    ),
    "weak_edge_play": (
        "Avoid Columns 1 and 7 early unless they block a threat or complete a tactic. "
        "Edge squares open fewer winning lines than squares near the center."
    ),
    "unnecessary_vertical_stack": (
        "Avoid stacking on top of an opponent's disc unless it creates a threat or blocks one. "
        "Prefer squares that connect your own discs and keep more winning lines open."
    ),
    "deep_positional_drop": (
        "Focus on challenging your opponent's active diagonals and center space before their threats build over multiple turns."
    ),
}


class Connect4Coach:
    """Deterministic coaching engine built on ``SolverBridge`` and ``analyzer``."""

    def __init__(self, solver: SolverBridge) -> None:
        self.solver = solver

    def _build_hints(
        self,
        concept: str,
        board: Board,
        played_col: int,
        analysis: dict[str, Any],
        tactics: dict[str, Any],
        refutation_line: list[int],
        refutation_explanation: dict[str, Any],
    ) -> list[dict[str, Any]]:
        best_moves = analysis["best_moves"]
        player = board.current_player
        opponent = 3 - player
        best_cols_text = _fmt_cols(best_moves)
        ref_narrative = refutation_explanation.get("narrative", "")
        ref_suffix = f" {ref_narrative}" if ref_narrative else ""
        att_geom = tactics.get("attempted_geometry", {})
        best_geom = tactics.get("best_move_geometry")
        att_windows = att_geom.get("active_windows", 0)
        best_windows = best_geom.get("active_windows", 0) if best_geom else 0

        tier1_title = "Better Square Available"
        tier1_msg = (
            f"Column {played_col} weakens your position. Scan for a playable square with more open winning lines."
        )
        tier2_title = "Focus Area"
        tier2_msg = "Inspect the highlighted area closely before choosing your column."
        tier2_cells: list[dict[str, Any]] = []
        tier2_lines: list[list[tuple[int, int]]] = []
        tier3_title = "Best Move and Refutation"
        tier3_msg = f"Play {best_cols_text} instead of Column {played_col}.{ref_suffix}"

        if concept == "missed_immediate_win":
            win_threats = [
                t for t in find_threats(board, player)
                if t["playable_now"] and t["col"] in tactics["immediate_win_cols"]
            ]
            tier1_title = "Immediate Win Available"
            tier1_msg = (
                f"You can win right now instead of playing Column {played_col}. "
                "Scan every playable square for your own instant four-in-a-row."
            )
            tier2_title = "Winning Threat Highlighted"
            tier2_msg = (
                "The highlighted square completes your four-in-a-row immediately and is playable on this turn."
            )
            for t in win_threats:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "win"})
                tier2_lines.extend(t["lines"])
            win_rows = [f"Row {t['row'] + 1}" for t in win_threats[:1]]
            row_note = f" on {win_rows[0]}" if win_rows else ""
            tier3_title = "Immediate Win Missed"
            tier3_msg = (
                f"Playing {_fmt_cols(tactics['immediate_win_cols'])}{row_note} wins immediately on this turn. "
                f"Column {played_col} lets the game continue.{ref_suffix}"
            )

        elif concept == "missed_mandatory_block":
            opp_threats = tactics["opponent_threat_details"]
            tier1_title = "Block the Immediate Threat"
            tier1_msg = (
                f"Column {played_col} leaves your opponent's winning line open next turn. "
                "Find the playable square where your opponent has three in a row aligned."
            )
            tier2_title = "Must-Block Threat"
            tier2_msg = (
                "The highlighted square completes four in a row for your opponent and is playable right now."
            )
            for t in opp_threats:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "block"})
                tier2_lines.extend(t["lines"])
            tier3_title = "Mandatory Block Missed"
            tier3_msg = (
                f"Your opponent threatens an immediate win in {_fmt_cols(tactics['opponent_immediate_win_cols'])}. "
                f"Column {played_col} fails to block it.{ref_suffix}"
            )

        elif concept == "suicide_move":
            sc = tactics["suicide_cell"]
            danger_row = sc["row"] + 1 if sc else 0
            tier1_title = "Check One Row Higher"
            tier1_msg = (
                f"Dropping into Column {played_col} unlocks a winning square directly above your disc. "
                "Choose a column that does not hand your opponent an immediate win on the next row up."
            )
            tier2_title = "Dangerous Landing Spot"
            tier2_msg = (
                f"Dropping into Column {played_col} makes Row {danger_row} playable, completing your opponent's four-in-a-row."
            )
            if sc is not None:
                tier2_cells.append({"row": sc["row"], "col": sc["col"], "kind": "danger"})
                tier2_lines.extend(sc["lines"])
            tier3_title = "Avoid Giving Up the Winning Square"
            tier3_msg = (
                f"Play {best_cols_text} instead of Column {played_col}.{ref_suffix}"
            )

        elif concept == "allows_opponent_fork":
            reply_cols = tactics["opponent_fork_reply_cols"]
            first_reply = reply_cols[0]
            after_played = board.clone()
            after_played.play(played_col)
            opp_fork = detect_fork_after_move(after_played, first_reply, opponent)
            tier1_title = "Prevents an Opponent Double Threat"
            tier1_msg = (
                f"Column {played_col} lets your opponent set up two winning threats at once on the next turn. "
                "Look for a move that disrupts their open three-in-a-row or connected pair."
            )
            tier2_title = "Incoming Fork Danger"
            tier2_msg = (
                f"After Column {played_col}, your opponent can target the highlighted fork squares with an unstoppable double threat."
            )
            for t in opp_fork["threat_cells"]:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "danger"})
                tier2_lines.extend(t["lines"])
            tier3_title = "Opponent Fork Allowed"
            tier3_msg = (
                f"Play {best_cols_text} to stop the fork.{ref_suffix}"
            )

        elif concept == "missed_fork":
            fork_col = tactics["missed_fork_cols"][0]
            fork_info = detect_fork_after_move(board, fork_col, player)
            fork_label = (
                "stacked vertical fork"
                if fork_info["fork_type"] == "stacked_vertical"
                else "double threat across two columns"
            )
            tier1_title = "Double Threat Available"
            tier1_msg = (
                f"You can create two winning threats at once instead of playing Column {played_col}. "
                "Scan for a move that builds two separate win lines at the same time."
            )
            tier2_title = "Fork Opportunity"
            tier2_msg = (
                f"Aim for a {fork_label} targeting the highlighted squares. Your opponent can only block one threat at a time."
            )
            for t in fork_info["threat_cells"]:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "fork"})
                tier2_lines.extend(t["lines"])
            tier3_title = "Missed Fork"
            tier3_msg = (
                f"Playing {best_cols_text} creates a {fork_label} that your opponent cannot fully defend. "
                f"Column {played_col} misses that chance.{ref_suffix}"
            )

        elif concept == "missed_short_win":
            best_mte = describe_solver_score(analysis.get("best_score"), len(board.move_history)).get("moves_to_end")
            horizon_phrase = f"in {best_mte} moves" if best_mte else "within a few moves"
            tier1_title = "Forced Win Within Reach"
            tier1_msg = (
                f"You have a forced winning sequence {horizon_phrase}, and Column {played_col} lets it slip away. "
                "Look closely at the forcing moves that create immediate threats."
            )
            tier2_title = "Check Your Forcing Moves"
            if refutation_line:
                tier2_msg = (
                    f"After Column {played_col}, your opponent answers in Column {refutation_line[0]} and escapes the forced loss. "
                    "Look for a move that keeps the opponent on the defensive."
                )
            else:
                tier2_msg = (
                    f"Column {played_col} gives your opponent breathing room instead of keeping the attack forced."
                )
            tier3_title = "Keep the Forced Win"
            tier3_msg = (
                f"Play {best_cols_text} to preserve the forced win {horizon_phrase}.{ref_suffix}"
            )

        elif concept == "short_horizon_loss":
            played_mte = describe_solver_score(analysis["column_scores"].get(played_col), len(board.move_history)).get("moves_to_end")
            horizon_phrase = f"in {played_mte} moves" if played_mte else "within a few moves"
            tier1_title = "Short-Term Tactical Danger"
            tier1_msg = (
                f"Column {played_col} allows your opponent to force a win {horizon_phrase}. "
                "Pause and trace their strongest reply before committing this disc."
            )
            tier2_title = "Forced Sequence Incoming"
            if refutation_line:
                tier2_msg = (
                    f"After Column {played_col}, your opponent replies in Column {refutation_line[0]} to start a forced win {horizon_phrase}."
                )
            else:
                tier2_msg = (
                    f"Column {played_col} runs into a forcing attack {horizon_phrase}."
                )
            tier3_title = "Defend the Forced Line"
            tier3_msg = (
                f"Play {best_cols_text} instead of Column {played_col} to avoid the forced loss {horizon_phrase}.{ref_suffix}"
            )

        elif concept == "center_control":
            tier1_title = "Claim the Center Opening"
            tier1_msg = (
                f"Column {played_col} is far from the strongest opening lines. "
                "Look toward the middle column where your disc joins the most horizontal and diagonal lines."
            )
            tier2_title = "Weak Outside Opening"
            tier2_msg = (
                f"Dropping into Column {played_col} gives up central influence early. "
                "Focus on the middle columns instead of the outside edge."
            )
            tier3_title = "Claim Column 4"
            tier3_msg = (
                f"Playing Column 4 secures the strongest opening lines, while Column {played_col} gives up central influence.{ref_suffix}"
            )

        elif concept == "center_stack_conceded":
            tier1_title = "Hold the Center Stack"
            tier1_msg = (
                f"Column {played_col} leaves the center stack open for your opponent. "
                "In the opening, fight for the middle column while it is safe and playable."
            )
            tier2_title = "Center Stack Left Open"
            tier2_msg = (
                f"Playing Column {played_col} lets your opponent grab the middle column next turn."
            )
            tier3_title = "Take the Center Stack"
            tier3_msg = (
                f"Play {best_cols_text} to hold the center stack instead of Column {played_col}.{ref_suffix}"
            )

        elif concept == "missed_bottom_row_connection":
            tier1_title = "Build Connected Lines"
            tier1_msg = (
                f"Column {played_col} misses a chance to link with your existing bottom-row disc. "
                "Look for a Row 1 square that starts a horizontal pair toward the open side."
            )
            tier2_title = "Missed Row 1 Connection"
            tier2_msg = (
                f"Dropping into Column {played_col} leaves your bottom-row disc disconnected. "
                "Scan Row 1 for a square that builds a linked pair."
            )
            tier3_title = "Connect on the Bottom Row"
            tier3_msg = (
                f"Play {best_cols_text} to build a stronger bottom-row connection instead of Column {played_col}.{ref_suffix}"
            )

        elif concept == "weak_edge_play":
            tier1_title = "Stay Off the Edges Early"
            tier1_msg = (
                f"Column {played_col} is an edge square with limited winning lines. "
                "Look closer to Columns 3, 4, or 5 where your discs stay active across more directions."
            )
            tier2_title = "Passive Edge Square"
            tier2_msg = (
                f"Dropping into Column {played_col} puts your disc on the edge and gives up central flexibility."
            )
            tier3_title = "Play Closer to the Center"
            tier3_msg = (
                f"Play {best_cols_text} instead of the edge Column {played_col}.{ref_suffix}"
            )

        elif concept == "unnecessary_vertical_stack":
            tier1_title = "Avoid Stacking Without a Threat"
            tier1_msg = (
                f"Dropping in Column {played_col} stacks directly on your opponent's disc without creating a threat. "
                "Look for a square that connects with your existing discs or stays lower on the board."
            )
            tier2_title = "Unproductive Vertical Stack"
            tier2_msg = (
                f"Dropping into Column {played_col} stacks on top of your opponent's piece without threatening four in a row."
            )
            tier3_title = "Build Instead of Stacking"
            tier3_msg = (
                f"Play {best_cols_text} instead of stacking in Column {played_col}.{ref_suffix}"
            )

        else:  # deep_positional_drop
            best_outcome_word = _outcome(analysis.get("best_score"))
            played_outcome_word = _outcome(analysis["column_scores"].get(played_col))
            best_label = {"win": "winning", "draw": "drawn", "loss": "losing"}.get(best_outcome_word, best_outcome_word)
            played_label = {"win": "winning", "draw": "drawn", "loss": "losing"}.get(played_outcome_word, played_outcome_word)
            tier1_title = "Multi-Move Slip"
            tier1_msg = (
                f"Column {played_col} slips from a {best_label} position to a {played_label} position because of a deeper multi-move sequence, not an immediate 1-move trap. "
                "Look for a move that challenges your opponent's active diagonals or center space rather than playing passively."
            )
            tier2_title = "Opponent Takes the Initiative"
            if refutation_line:
                reply_col = refutation_line[0]
                tier2_msg = (
                    f"If you play Column {played_col}, your opponent answers immediately in Column {reply_col} to seize the initiative. "
                    "Look for a move that disrupts their follow-up before it starts."
                )
            else:
                tier2_msg = (
                    f"Column {played_col} gives your opponent comfortable follow-up pressure over the next several turns. "
                    "Scan the middle columns for a more active reply."
                )
            tier3_title = "Stronger Continuation"
            tier3_msg = (
                f"Play {best_cols_text} over Column {played_col} to keep the stronger position.{ref_suffix}"
            )

        tier2_cells = _dedupe_cells(tier2_cells)
        tier2_lines = _dedupe_lines(tier2_lines)

        return [
            {
                "tier": 1,
                "title": tier1_title,
                "message": tier1_msg,
                "highlight_cells": [],
                "highlight_lines": [],
                "suggested_cols": [],
            },
            {
                "tier": 2,
                "title": tier2_title,
                "message": tier2_msg,
                "highlight_cells": tier2_cells,
                "highlight_lines": tier2_lines,
                "suggested_cols": [],
            },
            {
                "tier": 3,
                "title": tier3_title,
                "message": tier3_msg,
                "highlight_cells": tier2_cells,
                "highlight_lines": tier2_lines,
                "suggested_cols": list(best_moves),
            },
        ]

    def _build_praise(
        self,
        move_history: str,
        played_col: int,
        tactics: dict[str, Any],
    ) -> str | None:
        if tactics["is_immediate_win"]:
            return f"Nice finish! Column {played_col} completes four in a row for the win."
        if tactics["creates_fork"]:
            fork_type = tactics["fork_details"]["fork_type"]
            label = "stacked vertical fork" if fork_type == "stacked_vertical" else "double threat"
            return f"Strong move! Column {played_col} creates a {label} your opponent cannot fully block."
        if tactics["opponent_immediate_win_cols"] and played_col in tactics["opponent_immediate_win_cols"]:
            return f"Good defense! Column {played_col} blocks your opponent's immediate winning threat."
        if len(move_history) < 6 and played_col == 4:
            return "Great opening move! Claiming Column 4 maximizes your horizontal and diagonal lines."
        if tactics["creates_favorable_parity_threat"]:
            cell = tactics["new_favorable_parity_cells"][0]
            return (
                f"Nice positional move! Column {played_col} sets up a useful threat "
                f"at Column {cell['col']}, Row {cell['row'] + 1}."
            )
        return None

    def evaluate_move(
        self,
        move_history: str,
        played_col: int,
        strictness: str = "fundamentals",
    ) -> dict[str, Any]:
        """Evaluate ``played_col`` on ``move_history`` with deterministic coaching output."""
        if strictness not in ("fundamentals", "strict"):
            raise ValueError(f"Unknown strictness {strictness!r}; expected 'fundamentals' or 'strict'.")

        board = Board.from_move_string(move_history)
        if board.is_terminal:
            raise ValueError("Cannot evaluate a move on a terminal board.")
        if played_col not in board.legal_moves():
            raise ValueError(f"Column {played_col} is not a legal move in position {move_history!r}.")

        analysis = self.solver.analyze_position(move_history)
        tactics = analyze_move_tactics(board, played_col, analysis["best_moves"])

        best_score = analysis["best_score"]
        played_score = analysis["column_scores"][played_col]
        score_drop = best_score - played_score

        best_outcome = _outcome(best_score)
        played_outcome = _outcome(played_score)

        existed_safe_move = False
        if tactics["missed_mandatory_block"] or tactics["is_suicide_move"]:
            opponent = 3 - board.current_player
            for alt_col in board.legal_moves():
                alt = board.clone()
                alt.play(alt_col)
                if alt.is_terminal:
                    existed_safe_move = True
                    break
                if not any(t["playable_now"] for t in find_threats(alt, opponent)):
                    existed_safe_move = True
                    break

        if played_col in analysis["best_moves"]:
            quality = "best"
        elif (
            tactics["missed_immediate_win"]
            or ((tactics["missed_mandatory_block"] or tactics["is_suicide_move"]) and existed_safe_move)
            or (best_outcome == "win" and played_outcome == "loss")
            or (tactics["allows_opponent_fork"] and best_outcome in ("win", "draw") and played_outcome == "loss")
        ):
            quality = "blunder"
        elif (
            (best_outcome == "win" and played_outcome == "draw")
            or (best_outcome == "draw" and played_outcome == "loss")
            or (tactics["missed_fork"] and best_outcome == "win" and score_drop >= 2)
        ):
            quality = "mistake"
        elif best_outcome == played_outcome and score_drop >= 4:
            quality = "inaccuracy"
        else:
            quality = "good"

        plies_played = len(move_history)
        played_desc = describe_solver_score(played_score, plies_played)
        best_desc = describe_solver_score(best_score, plies_played)

        score_summary = {
            "played_col": played_col,
            "played_score": played_score,
            "played": played_desc,
            "best_score": best_score,
            "best": best_desc,
            "score_drop": score_drop,
        }

        primary_concept: str | None = None
        hints: list[dict[str, Any]] = []
        refutation_line: list[int] = []
        refutation_explanation: dict[str, Any] = {"steps": [], "narrative": ""}
        praise: str | None = None

        if quality in ("blunder", "mistake", "inaccuracy"):
            primary_concept = _select_primary_concept(tactics, best_desc, played_desc)
            after_played = board.clone()
            after_played.play(played_col)
            if not after_played.is_terminal:
                refutation_line = self.solver.get_principal_variation(
                    move_history + str(played_col),
                    max_plies=4,
                )
            if refutation_line:
                refutation_explanation = explain_refutation_line(
                    board, played_col, refutation_line, max_steps=4
                )
            hints = self._build_hints(
                primary_concept,
                board,
                played_col,
                analysis,
                tactics,
                refutation_line,
                refutation_explanation,
            )
        else:
            praise = self._build_praise(move_history, played_col, tactics)

        if strictness == "fundamentals":
            should_intervene = (
                primary_concept in FUNDAMENTALS_INTERVENTION_CONCEPTS
                if primary_concept is not None
                else False
            )
        else:
            should_intervene = quality in ("blunder", "mistake", "inaccuracy")

        big_picture_note = build_big_picture_note(board, played_col, score_summary, tactics)

        tactics_summary = {
            "game_phase": tactics["game_phase"],
            "tactical_subtype": tactics["tactical_subtype"],
            "attempted_geometry": tactics["attempted_geometry"],
            "best_move_geometry": tactics["best_move_geometry"],
            "refutation_explanation": refutation_explanation,
        }

        return {
            "move_history": move_history,
            "current_player": board.current_player,
            "played_col": played_col,
            "best_moves": analysis["best_moves"],
            "best_score": best_score,
            "played_score": played_score,
            "score_drop": score_drop,
            "score_summary": score_summary,
            "big_picture_note": big_picture_note,
            "quality": quality,
            "should_intervene": should_intervene,
            "primary_concept": primary_concept,
            "hints": hints,
            "refutation_line": refutation_line,
            "praise": praise,
            "tactics": tactics,
            "tactics_summary": tactics_summary,
        }

    def analyze_game(self, move_history: str, user_player: int) -> dict[str, Any]:
        """Produce a full post-game coaching breakdown for ``user_player``."""
        if user_player not in (1, 2):
            raise ValueError(f"user_player must be 1 or 2, got {user_player!r}.")

        final_board = Board.from_move_string(move_history)

        eval_timeline: list[dict[str, Any]] = []
        quality_counts: dict[str, int] = {
            "best": 0,
            "good": 0,
            "inaccuracy": 0,
            "mistake": 0,
            "blunder": 0,
        }
        concept_counts: dict[str, int] = {}
        user_errors: list[dict[str, Any]] = []
        total_user_moves = 0

        prefix = ""
        for idx, ch in enumerate(move_history):
            ply = idx + 1
            col = int(ch)
            ev = self.evaluate_move(prefix, col, strictness="fundamentals")
            player = ev["current_player"]
            played_score = ev["played_score"]

            p1_score = played_score if player == 1 else -played_score
            user_score = p1_score if user_player == 1 else -p1_score

            eval_timeline.append(
                {
                    "ply": ply,
                    "player": player,
                    "col": col,
                    "p1_score": p1_score,
                    "user_score": user_score,
                    "quality": ev["quality"],
                    "primary_concept": ev["primary_concept"],
                }
            )

            if player == user_player:
                total_user_moves += 1
                q = ev["quality"]
                quality_counts[q] += 1
                if q in ("blunder", "mistake"):
                    concept = ev["primary_concept"] or "deep_positional_drop"
                    concept_counts[concept] = concept_counts.get(concept, 0) + 1
                    tier3 = ev["hints"][2] if len(ev["hints"]) >= 3 else None
                    user_errors.append(
                        {
                            "ply": ply,
                            "move_history_before": prefix,
                            "played_col": col,
                            "best_moves": ev["best_moves"],
                            "quality": q,
                            "score_drop": ev["score_drop"],
                            "primary_concept": concept,
                            "explanation": tier3["message"] if tier3 else "",
                            "refutation_line": ev["refutation_line"],
                            "refutation_narrative": ev["tactics_summary"]["refutation_explanation"].get("narrative", ""),
                            "highlight_cells": tier3["highlight_cells"] if tier3 else [],
                            "highlight_lines": tier3["highlight_lines"] if tier3 else [],
                        }
                    )

            prefix += ch

        accuracy_pct = (
            round(100.0 * (quality_counts["best"] + quality_counts["good"]) / total_user_moves, 1)
            if total_user_moves > 0
            else 100.0
        )

        user_errors.sort(
            key=lambda e: (0 if e["quality"] == "blunder" else 1, -e["score_drop"], e["ply"])
        )
        turning_points = [
            {
                "ply": e["ply"],
                "move_history_before": e["move_history_before"],
                "played_col": e["played_col"],
                "best_moves": e["best_moves"],
                "quality": e["quality"],
                "primary_concept": e["primary_concept"],
                "explanation": e["explanation"],
                "refutation_line": e["refutation_line"],
                "refutation_narrative": e["refutation_narrative"],
                "highlight_cells": e["highlight_cells"],
                "highlight_lines": e["highlight_lines"],
            }
            for e in user_errors[:3]
        ]

        if concept_counts:
            top_concept = max(concept_counts.items(), key=lambda kv: kv[1])[0]
            focus_recommendation = _FOCUS_RECOMMENDATIONS.get(
                top_concept, _FOCUS_RECOMMENDATIONS["deep_positional_drop"]
            )
        else:
            focus_recommendation = (
                "Clean game with zero mistakes or blunders! Consider stepping up the bot difficulty "
                "to test your tactical scanning under stronger pressure."
            )

        return {
            "move_history": move_history,
            "user_player": user_player,
            "winner": final_board.winner,
            "eval_timeline": eval_timeline,
            "quality_counts": quality_counts,
            "concept_counts": concept_counts,
            "accuracy_pct": accuracy_pct,
            "turning_points": turning_points,
            "focus_recommendation": focus_recommendation,
        }
