"""Deterministic Connect 4 coaching engine (zero LLM / zero network).

All human-facing strings refer to columns as ``"Column 1"``..``"Column 7"``
and rows as ``"Row 1"`` (bottom)..``"Row 6"`` (top), i.e., ``row + 1``.
All structured data dicts use 1-indexed ``col`` (``1..7``) and 0-indexed
``row`` (``0..5``).
"""

from __future__ import annotations

from typing import Any

from backend.analyzer import analyze_move_tactics, detect_fork_after_move, find_threats
from backend.board import Board
from backend.solver_bridge import SolverBridge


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


def _fmt_pv(pv: list[int]) -> str:
    if not pv:
        return ""
    return " -> ".join(f"Column {c}" for c in pv)


def _select_primary_concept(tactics: dict[str, Any]) -> str:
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
    if tactics["center_control_neglected"]:
        return "center_control"
    return "strategic_drop"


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
        "Make it a habit to check your opponent's live threats after every move they play. "
        "Always identify every playable square that would give them four-in-a-row."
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
        "In the opening, prioritize Column 4. Center discs participate in far more horizontal and diagonal four-in-a-rows than edge discs."
    ),
    "strategic_drop": (
        "Focus on long-term threat geometry and odd-even parity: as Player 1, aim to build threats on odd rows (Row 1, Row 3, Row 5); "
        "as Player 2, favor even rows (Row 2, Row 4, Row 6)."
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
    ) -> tuple[list[dict[str, Any]], list[int]]:
        best_moves = analysis["best_moves"]
        move_history = board.move_history
        after_played = board.clone()
        after_played.play(played_col)

        refutation_line: list[int] = []
        if not after_played.is_terminal:
            refutation_line = self.solver.get_principal_variation(
                move_history + str(played_col),
                max_plies=4,
            )

        pv_text = _fmt_pv(refutation_line)
        refutation_suffix = (
            f" Forced continuation: {pv_text}."
            if pv_text
            else ""
        )

        player = board.current_player
        opponent = 3 - player
        best_cols_text = _fmt_cols(best_moves)

        tier1_title = "Pause and Look Again"
        tier1_msg = "There is a stronger tactical move available in this position."
        tier2_title = "Focus Area"
        tier2_msg = "Inspect the highlighted area closely before choosing your column."
        tier2_cells: list[dict[str, Any]] = []
        tier2_lines: list[list[tuple[int, int]]] = []
        tier2_suggested_cols: list[int] = []
        tier3_title = "Best Move & Refutation"
        tier3_msg = f"Play {best_cols_text} instead of Column {played_col}.{refutation_suffix}"

        if concept == "missed_immediate_win":
            win_threats = [
                t for t in find_threats(board, player)
                if t["playable_now"] and t["col"] in tactics["immediate_win_cols"]
            ]
            tier1_title = "You Have a Winning Shot"
            tier1_msg = (
                "Before defending or developing, scan the board for your own instant four-in-a-row. "
                "You can end the game right now!"
            )
            tier2_title = "Winning Threat Highlighted"
            tier2_msg = (
                "Look at the highlighted winning square—you already have three in a row aligned with an immediately playable space."
            )
            for t in win_threats:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "win"})
                tier2_lines.extend(t["lines"])
            tier2_suggested_cols = []  # player should still click it themselves
            win_rows = [f"Row {t['row'] + 1}" for t in win_threats[:1]]
            row_note = f" on {win_rows[0]}" if win_rows else ""
            tier3_title = "Immediate Win Missed"
            tier3_msg = (
                f"Playing {_fmt_cols(tactics['immediate_win_cols'])}{row_note} wins immediately on this turn. "
                f"Column {played_col} lets the game continue unnecessarily.{refutation_suffix}"
            )

        elif concept == "missed_mandatory_block":
            opp_threats = tactics["opponent_threat_details"]
            tier1_title = "Danger on the Board"
            tier1_msg = (
                "Your opponent is threatening to win immediately on their very next turn. "
                "Find the live threat before making your own plans."
            )
            tier2_title = "Must-Block Threat"
            tier2_msg = (
                "The highlighted square completes four in a row for your opponent and is playable right now."
            )
            for t in opp_threats:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "block"})
                tier2_lines.extend(t["lines"])
            tier2_suggested_cols = list(tactics["opponent_immediate_win_cols"])
            tier3_title = "Mandatory Block Missed"
            tier3_msg = (
                f"Your opponent threatens an immediate win in {_fmt_cols(tactics['opponent_immediate_win_cols'])}. "
                f"Playing Column {played_col} leaves that threat open.{refutation_suffix}"
            )

        elif concept == "suicide_move":
            sc = tactics["suicide_cell"]
            danger_row = sc["row"] + 1 if sc else 0
            tier1_title = "Look One Square Higher"
            tier1_msg = (
                "Every disc creates a new landing spot directly above it. "
                "Check whether your move sets up an immediate win for your opponent on the next turn."
            )
            tier2_title = "Dangerous Landing Spot"
            tier2_msg = (
                f"Dropping into Column {played_col} makes Row {danger_row} playable—completing your opponent's four-in-a-row right above your disc."
            )
            if sc is not None:
                tier2_cells.append({"row": sc["row"], "col": sc["col"], "kind": "danger"})
                tier2_lines.extend(sc["lines"])
            tier2_suggested_cols = list(best_moves)
            tier3_title = "Avoid Giving Up the Winning Square"
            tier3_msg = (
                f"Column {played_col} hands your opponent an immediate win at Column {played_col}, Row {danger_row}. "
                f"Play {best_cols_text} instead to stay safe.{refutation_suffix}"
            )

        elif concept == "allows_opponent_fork":
            reply_cols = tactics["opponent_fork_reply_cols"]
            first_reply = reply_cols[0]
            opp_fork = detect_fork_after_move(after_played, first_reply, opponent)
            tier1_title = "Watch Out for a Double Threat"
            tier1_msg = (
                "Your move lets your opponent create two simultaneous winning threats next turn. "
                "Look for a move that keeps their attack under control."
            )
            tier2_title = "Incoming Fork Danger"
            tier2_msg = (
                f"If you play Column {played_col}, your opponent can reply in {_fmt_cols(reply_cols)} to set up the highlighted fork."
            )
            for t in opp_fork["threat_cells"]:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "danger"})
                tier2_lines.extend(t["lines"])
            tier2_suggested_cols = list(best_moves)
            tier3_title = "Opponent Fork Allowed"
            tier3_msg = (
                f"Column {played_col} allows your opponent to answer with {_fmt_cols(reply_cols)}, creating an unstoppable double threat. "
                f"Play {best_cols_text} to prevent the fork.{refutation_suffix}"
            )

        elif concept == "missed_fork":
            fork_col = tactics["missed_fork_cols"][0]
            fork_info = detect_fork_after_move(board, fork_col, player)
            fork_label = (
                "stacked vertical fork"
                if fork_info["fork_type"] == "stacked_vertical"
                else "double threat across two columns"
            )
            tier1_title = "Look for a Double Threat"
            tier1_msg = (
                "You can create two winning threats at the same time—forcing a win that your opponent cannot block in one move."
            )
            tier2_title = "Fork Opportunity"
            tier2_msg = (
                f"Aim for a {fork_label} targeting the highlighted squares. Your opponent can only block one threat at a time."
            )
            for t in fork_info["threat_cells"]:
                tier2_cells.append({"row": t["row"], "col": t["col"], "kind": "fork"})
                tier2_lines.extend(t["lines"])
            tier2_suggested_cols = []
            tier3_title = "Missed Fork"
            tier3_msg = (
                f"Playing {best_cols_text} creates a {fork_label} that your opponent cannot fully defend. "
                f"Column {played_col} misses the winning fork.{refutation_suffix}"
            )

        elif concept == "center_control":
            drop_r = board.get_drop_row(4)
            tier1_title = "Fight for the Center"
            tier1_msg = (
                "In the opening, edge columns create far fewer winning lines than the center. "
                "Try to anchor your position around the middle of the board."
            )
            tier2_title = "Center Column Priority"
            tier2_msg = (
                "The highlighted center square connects to the maximum number of horizontal and diagonal four-in-a-rows."
            )
            if drop_r is not None:
                tier2_cells.append({"row": drop_r, "col": 4, "kind": "target"})
            tier2_suggested_cols = []
            tier3_title = "Claim Column 4"
            tier3_msg = (
                f"Playing Column 4 secures the highest-value squares in the opening, while Column {played_col} cedes central influence.{refutation_suffix}"
            )

        else:  # strategic_drop
            best_c = best_moves[0]
            drop_r = board.get_drop_row(best_c)
            tier1_title = "Check the Bigger Picture"
            tier1_msg = (
                "There is no single immediate blunder here, but your move gives up long-term winning chances. "
                "Think about which squares control the future parity of the board."
            )
            tier2_title = "Better Long-Term Square"
            tier2_msg = (
                "Focus on the highlighted region to improve your threat structure and control odd-even row parity."
            )
            if drop_r is not None:
                tier2_cells.append({"row": drop_r, "col": best_c, "kind": "target"})
            tier2_suggested_cols = []
            tier3_title = "Stronger Continuation"
            tier3_msg = (
                f"The exact solver prefers {best_cols_text} over Column {played_col} to maintain optimal winning/drawing chances.{refutation_suffix}"
            )

        tier2_cells = _dedupe_cells(tier2_cells)
        tier2_lines = _dedupe_lines(tier2_lines)

        hints: list[dict[str, Any]] = [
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
        return hints, refutation_line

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
                f"Nice positional move! Column {played_col} sets up a favorable {cell['parity']}-row threat "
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

        # Check if any legal move prevented an immediate opponent win next turn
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

        if strictness == "fundamentals":
            should_intervene = quality in ("blunder", "mistake")
        else:
            should_intervene = quality in ("blunder", "mistake", "inaccuracy")

        primary_concept: str | None = None
        hints: list[dict[str, Any]] = []
        refutation_line: list[int] = []
        praise: str | None = None

        if quality in ("blunder", "mistake", "inaccuracy"):
            primary_concept = _select_primary_concept(tactics)
            hints, refutation_line = self._build_hints(
                primary_concept, board, played_col, analysis, tactics
            )
        else:
            praise = self._build_praise(move_history, played_col, tactics)

        return {
            "move_history": move_history,
            "current_player": board.current_player,
            "played_col": played_col,
            "best_moves": analysis["best_moves"],
            "best_score": best_score,
            "played_score": played_score,
            "score_drop": score_drop,
            "quality": quality,
            "should_intervene": should_intervene,
            "primary_concept": primary_concept,
            "hints": hints,
            "refutation_line": refutation_line,
            "praise": praise,
            "tactics": tactics,
        }

    def analyze_game(self, move_history: str, user_player: int) -> dict[str, Any]:
        """Produce a full post-game coaching breakdown for ``user_player``."""
        if user_player not in (1, 2):
            raise ValueError(f"user_player must be 1 or 2, got {user_player!r}.")

        # Validate move string upfront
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

            # Normalize to Player 1's perspective so evaluation charts never flip signs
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
                    concept = ev["primary_concept"] or "strategic_drop"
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
                            "highlight_cells": tier3["highlight_cells"] if tier3 else [],
                        }
                    )

            prefix += ch

        accuracy_pct = (
            round(100.0 * (quality_counts["best"] + quality_counts["good"]) / total_user_moves, 1)
            if total_user_moves > 0
            else 100.0
        )

        # Top 3 worst turning points: blunders before mistakes, then largest score_drop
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
                "highlight_cells": e["highlight_cells"],
            }
            for e in user_errors[:3]
        ]

        if concept_counts:
            top_concept = max(concept_counts.items(), key=lambda kv: kv[1])[0]
            focus_recommendation = _FOCUS_RECOMMENDATIONS.get(
                top_concept, _FOCUS_RECOMMENDATIONS["strategic_drop"]
            )
        else:
            focus_recommendation = (
                "Clean game with zero mistakes or blunders! Consider stepping up the bot difficulty "
                "or studying odd-even parity traps to sharpen your endgame further."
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
