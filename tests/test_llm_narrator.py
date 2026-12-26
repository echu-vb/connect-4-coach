"""Deterministic offline tests for LLMNarrator (backend/llm_narrator.py)."""

from __future__ import annotations

import json

import httpx
import pytest

from backend.coach import Connect4Coach
from backend.llm_narrator import (
    LLMConfig,
    LLMNarrator,
    build_intervention_payload,
    sanitize_coaching_text,
)
from backend.solver_bridge import SolverBridge


@pytest.fixture(scope="module")
def sample_eval() -> dict:
    solver = SolverBridge()
    coach = Connect4Coach(solver)
    # Suicide move: "2152737153" playing col 4 (best_moves = [5, 6, 7])
    return coach.evaluate_move("2152737153", 4)


def _mock_client(content: str, status_code: int = 200) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(
                status_code,
                json={"choices": [{"message": {"content": content}}]},
            )
        return httpx.Response(200, json={"models": []})

    return httpx.Client(transport=httpx.MockTransport(handler))


def _config(enabled: bool = True) -> LLMConfig:
    return LLMConfig(
        enabled=enabled,
        provider="ollama",
        base_url="http://127.0.0.1:11434/v1",
        api_key="ollama",
        model="phi4-mini",
        timeout_seconds=5.0,
    )


def test_happy_path_personalizes_all_tiers(sample_eval: dict) -> None:
    reply = json.dumps(
        {
            "tier1_message": "Notice this is a recurring habit—check the square directly above where you drop.",
            "tier2_message": "Dropping in Column 4 unlocks Row 2 right above it for your opponent.",
            "tier3_message": "Column 4 hands over Row 2 immediately. Play Column 5, 6, or 7 to stay safe.",
        }
    )
    narrator = LLMNarrator(_config(), client=_mock_client(reply))
    habit = {
        "is_trackable_habit": True,
        "should_mention_habit": True,
        "total_historical_count": 3,
        "repeat_in_game_count": 1,
        "previous_in_game_plies": [5],
        "top_weaknesses": [{"concept": "suicide_move", "count": 3}],
        "games_played": 2,
    }
    res = narrator.narrate_intervention(sample_eval, 4, 0, habit, "2152737153")
    assert res["source"] == "llm"
    assert res["fallback_reason"] is None
    assert res["guardrail_notes"] == []
    assert "recurring habit" in res["hints"][0]["message"]
    assert "Row 2" in res["hints"][1]["message"]
    assert "Column 5" in res["hints"][2]["message"]

    # Also print a compact factual prompt payload example for review
    payload = build_intervention_payload(sample_eval, 4, 0, habit, "2152737153")
    print("\n--- SAMPLE LLM FACTUAL PAYLOAD (repeated suicide_move) ---")
    print(json.dumps(payload, indent=2))


def test_markdown_fenced_json_parsed_cleanly(sample_eval: dict) -> None:
    fenced = (
        "```json\n"
        + json.dumps(
            {
                "tier1_message": "Pause and check what becomes playable right above your piece.",
                "tier2_message": "Focus on Column 4, Row 2 where your opponent completes four in a row.",
                "tier3_message": "Avoid Column 4 and play Column 5, Column 6, or Column 7 instead.",
            }
        )
        + "\n```"
    )
    narrator = LLMNarrator(_config(), client=_mock_client(fenced))
    res = narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153")
    assert res["source"] == "llm"
    assert res["guardrail_notes"] == []
    assert "becomes playable" in res["hints"][0]["message"]


def test_anti_leak_guardrail_rejects_only_tier1(sample_eval: dict) -> None:
    # Leaks Column 5 (in best_moves=[5,6,7]) in tier1_message!
    leaked_reply = json.dumps(
        {
            "tier1_message": "You should play Column 5 instead of that move.",
            "tier2_message": "Dropping into Column 4 activates Row 2 for your opponent.",
            "tier3_message": "Play Column 5, 6, or 7 to avoid handing over the winning square.",
        }
    )
    narrator = LLMNarrator(_config(), client=_mock_client(leaked_reply))
    res = narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153")
    assert res["source"] == "llm"
    # Tier 1 fell back to deterministic message
    assert res["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    # Tier 2 and Tier 3 preserved personalized LLM messages
    assert "activates Row 2" in res["hints"][1]["message"]
    assert "avoid handing over" in res["hints"][2]["message"]
    assert any("tier1_message" in n and "leaked" in n for n in res["guardrail_notes"])


def test_coordinate_hallucination_guardrail(sample_eval: dict) -> None:
    bad_reply = json.dumps(
        {
            "tier1_message": "Watch out for Column 8 winning next turn.",
            "tier2_message": "Look at Row 7 above your piece.",
            "tier3_message": "Avoid Column 4 and play Column 5, Column 6, or Column 7.",
        }
    )
    narrator = LLMNarrator(_config(), client=_mock_client(bad_reply))
    res = narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153")
    assert res["source"] == "llm"
    assert res["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    assert res["hints"][1]["message"] == sample_eval["hints"][1]["message"]
    assert "Avoid Column 4" in res["hints"][2]["message"]
    assert len(res["guardrail_notes"]) == 2


def test_timeout_falls_back_gracefully(sample_eval: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    narrator = LLMNarrator(_config(), client=client)
    res = narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153")
    assert res["source"] == "fallback"
    assert res["fallback_reason"] is not None
    assert "timed out" in res["fallback_reason"].lower()
    assert res["hints"][0]["message"] == sample_eval["hints"][0]["message"]


def test_stage_tier1_and_details_happy_paths_and_guardrails(sample_eval: dict) -> None:
    # Tier 1 happy path
    t1_reply = json.dumps(
        {"tier1_message": "Check the square directly above where your disc lands."}
    )
    narrator_t1 = LLMNarrator(_config(), client=_mock_client(t1_reply))
    res_t1 = narrator_t1.narrate_intervention(
        sample_eval, 4, 0, {}, "2152737153", stage="tier1"
    )
    assert res_t1["source"] == "llm"
    assert res_t1["stage"] == "tier1"
    assert res_t1["guardrail_notes"] == []
    assert "directly above" in res_t1["hints"][0]["message"]

    # Tier 1 anti-leak guardrail
    t1_leak = json.dumps({"tier1_message": "Try Column 6 instead of that move."})
    res_t1_leak = LLMNarrator(_config(), client=_mock_client(t1_leak)).narrate_intervention(
        sample_eval, 4, 0, {}, "2152737153", stage="tier1"
    )
    assert res_t1_leak["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    assert any("tier1_message" in n and "leaked" in n for n in res_t1_leak["guardrail_notes"])

    # Details happy path
    details_reply = json.dumps(
        {
            "tier2_message": "Column 4 unlocks Row 2 right above it for your opponent.",
            "tier3_message": "Avoid Column 4 and play Column 5, 6, or 7 to stay safe.",
        }
    )
    res_det = LLMNarrator(_config(), client=_mock_client(details_reply)).narrate_intervention(
        sample_eval, 4, 0, {}, "2152737153", stage="details"
    )
    assert res_det["source"] == "llm"
    assert res_det["stage"] == "details"
    assert res_det["guardrail_notes"] == []
    assert "unlocks Row 2" in res_det["hints"][1]["message"]
    assert "Column 5" in res_det["hints"][2]["message"]


def test_preamble_wrapped_json_extracted(sample_eval: dict) -> None:
    wrapped = (
        "Sure! Here is your coaching hint:\n"
        '{"tier1_message": "Look one row higher before dropping your disc."}\n'
        "Good luck!"
    )
    narrator = LLMNarrator(_config(), client=_mock_client(wrapped))
    res = narrator.narrate_intervention(
        sample_eval, 4, 0, {}, "2152737153", stage="tier1"
    )
    assert res["source"] == "llm"
    assert "Look one row higher" in res["hints"][0]["message"]


def test_check_health_verifies_model_installed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})
        return httpx.Response(404)

    narrator = LLMNarrator(_config(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    health = narrator.check_health()
    assert health["enabled"] is True
    assert health["reachable"] is False
    assert health["model_installed"] is False
    assert "phi4-mini" in health["detail"]

    def handler_match(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "phi4-mini:latest"}]})
        return httpx.Response(404)

    narrator_ok = LLMNarrator(_config(), client=httpx.Client(transport=httpx.MockTransport(handler_match)))
    health_ok = narrator_ok.check_health()
    assert health_ok["reachable"] is True
    assert health_ok["model_installed"] is True


def test_groq_reasoning_params_vs_ollama_params(sample_eval: dict) -> None:
    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"tier1_message": "Check above your piece."}'}}]},
        )

    groq_cfg = LLMConfig(
        enabled=True,
        provider="groq",
        base_url="https://api.groq.com/openai/v1",
        api_key="test-key",
        model="openai/gpt-oss-20b",
        timeout_seconds=10.0,
    )
    groq_narrator = LLMNarrator(groq_cfg, client=httpx.Client(transport=httpx.MockTransport(handler)))
    res_groq = groq_narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153", stage="tier1")
    assert res_groq["source"] == "llm"
    assert captured_bodies[0]["max_completion_tokens"] == 600
    assert captured_bodies[0]["reasoning_effort"] == "low"
    assert "max_tokens" not in captured_bodies[0]

    ollama_narrator = LLMNarrator(_config(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    res_ollama = ollama_narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153", stage="tier1")
    assert res_ollama["source"] == "llm"
    assert "reasoning_effort" not in captured_bodies[1]
    assert "max_completion_tokens" not in captured_bodies[1]
    assert captured_bodies[1]["max_tokens"] == 120


def test_http_status_error_extracts_upstream_message(sample_eval: dict) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"error": {"message": "Failed to validate JSON. Please adjust your prompt."}},
        )

    narrator = LLMNarrator(_config(), client=httpx.Client(transport=httpx.MockTransport(handler)))
    res = narrator.narrate_intervention(sample_eval, 4, 0, {}, "2152737153", stage="tier1")
    assert res["source"] == "fallback"
    assert res["fallback_reason"] == "HTTP 400: Failed to validate JSON. Please adjust your prompt."


def test_sanitize_coaching_text_strips_dashes_and_emojis() -> None:
    raw = "Watch out — Column 4 drops fast – check Row 2! 🔥"
    cleaned = sanitize_coaching_text(raw)
    assert "\u2014" not in cleaned
    assert "\u2013" not in cleaned
    assert "🔥" not in cleaned
    assert "Watch out, Column 4" in cleaned


def test_tier1_payload_omits_best_moves(sample_eval: dict) -> None:
    payload = build_intervention_payload(
        sample_eval,
        4,
        0,
        {"should_mention_habit": False},
        "2152737153",
        stage="tier1",
        prior_attempts_this_turn=[6],
    )
    assert "best_moves" not in payload
    assert "refutation_line" not in payload
    assert payload["prior_attempts_this_turn"] == [6]
    assert "move_comparison" in payload
    assert "best_move_benefits" in payload["move_comparison"]


def test_false_habit_claim_guardrail(sample_eval: dict) -> None:
    hallucinated = json.dumps(
        {
            "tier1_message": "You made this mistake before in past games. Check one row higher."
        }
    )
    # should_mention_habit=False -> rejected
    res_block = LLMNarrator(_config(), client=_mock_client(hallucinated)).narrate_intervention(
        sample_eval,
        4,
        0,
        {"should_mention_habit": False, "repeat_in_game_count": 0, "total_historical_count": 0},
        "2152737153",
        stage="tier1",
    )
    assert res_block["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    assert any("false_habit_claim" in n for n in res_block["guardrail_notes"])

    # should_mention_habit=True -> preserved
    res_allow = LLMNarrator(_config(), client=_mock_client(hallucinated)).narrate_intervention(
        sample_eval,
        4,
        0,
        {"should_mention_habit": True, "repeat_in_game_count": 1, "total_historical_count": 3},
        "2152737153",
        stage="tier1",
    )
    assert "made this mistake before" in res_allow["hints"][0]["message"]
    assert res_allow["guardrail_notes"] == []


def test_move_comparison_omits_active_windows_when_best_not_strictly_better() -> None:
    ev = {
        "quality": "mistake",
        "primary_concept": "missed_bottom_row_connection",
        "best_moves": [2],
        "refutation_line": [5],
        "hints": [
            {"tier": 1, "message": "Fact 1", "highlight_cells": []},
            {"tier": 2, "message": "Fact 2", "highlight_cells": []},
            {"tier": 3, "message": "Fact 3", "highlight_cells": []},
        ],
        "tactics_summary": {
            "game_phase": "opening",
            "tactical_subtype": None,
            "attempted_geometry": {"row": 1, "active_windows": 7, "sits_on_opponent": True},
            "best_move_geometry": {"row": 0, "active_windows": 3, "sits_on_opponent": False},
            "refutation_explanation": {"steps": [], "narrative": ""},
        },
    }
    payload = build_intervention_payload(ev, 5, 1, {}, "45", stage="details")
    assert "active_windows" not in payload["move_comparison"]["attempted"]
    assert "active_windows" not in payload["move_comparison"]["best_move_benefits"]


def test_narrate_postgame_summary_happy_path_guardrail_and_timeout() -> None:
    game_analysis = {
        "eval_timeline": [{"ply": 1}, {"ply": 2}],
        "accuracy_pct": 75.0,
        "quality_counts": {"best": 1, "good": 0, "inaccuracy": 0, "mistake": 1, "blunder": 0},
        "concept_counts": {"missed_bottom_row_connection": 1},
        "turning_points": [
            {
                "ply": 3,
                "played_col": 5,
                "best_moves": [2],
                "quality": "mistake",
                "primary_concept": "missed_bottom_row_connection",
                "refutation_narrative": "If you play Column 5, your opponent plays Column 4.",
            }
        ],
        "focus_recommendation": "Connect your bottom-row discs earlier.",
    }
    profile_summary = {"top_weaknesses": [{"concept": "missed_bottom_row_connection", "count": 2}]}

    # Happy path with em dash sanitization
    good_json = json.dumps(
        {
            "headline": "Sharp Play — Small Opening Slip",
            "summary": "You posted 75% accuracy across 2 plies. The main slip was Ply 3 in Column 5.",
            "next_game_drill": "Check Row 1 connections before stacking.",
        }
    )
    res_ok = LLMNarrator(_config(), client=_mock_client(good_json)).narrate_postgame_summary(
        game_analysis, profile_summary, 1
    )
    assert res_ok["source"] == "llm"
    assert "\u2014" not in res_ok["headline"]
    assert "Small Opening Slip" in res_ok["headline"]

    # Impossible coordinate rejected -> fallback
    bad_json = json.dumps(
        {
            "headline": "Watch Column 8",
            "summary": "Column 8 was winning.",
            "next_game_drill": "Check Row 7.",
        }
    )
    res_bad = LLMNarrator(_config(), client=_mock_client(bad_json)).narrate_postgame_summary(
        game_analysis, profile_summary, 1
    )
    assert res_bad["source"] == "fallback"
    assert res_bad["headline"] == "Post-Game Coaching Focus"

    # Timeout -> fallback
    def timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    res_to = LLMNarrator(
        _config(), client=httpx.Client(transport=httpx.MockTransport(timeout_handler))
    ).narrate_postgame_summary(game_analysis, profile_summary, 1)
    assert res_to["source"] == "fallback"
    assert "timed out" in res_to["fallback_reason"].lower()


def test_jargon_parity_and_false_immediate_tactic_guardrails(sample_eval: dict) -> None:
    # 1. banned_jargon
    jargon_reply = json.dumps(
        {"tier1_message": "Your evaluation drops on this ply, creating zugzwang."}
    )
    res_j = LLMNarrator(_config(), client=_mock_client(jargon_reply)).narrate_intervention(
        sample_eval, 4, 0, {"should_mention_habit": False}, "2152737153", stage="tier1"
    )
    assert res_j["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    assert any("banned_jargon" in n for n in res_j["guardrail_notes"])

    # 2. misleading_parity
    parity_reply = json.dumps(
        {"tier1_message": "Focus on odd row parity instead of playing there."}
    )
    res_p = LLMNarrator(_config(), client=_mock_client(parity_reply)).narrate_intervention(
        sample_eval, 4, 0, {"should_mention_habit": False}, "2152737153", stage="tier1"
    )
    assert res_p["hints"][0]["message"] == sample_eval["hints"][0]["message"]
    assert any("misleading_parity" in n for n in res_p["guardrail_notes"])

    # 3. false_immediate_tactic on deep_positional_drop
    deep_eval = dict(sample_eval)
    deep_eval["primary_concept"] = "deep_positional_drop"
    fake_tac_reply = json.dumps(
        {
            "tier1_message": "Your opponent has an immediate win next turn.",
            "tier2_message": "They threaten four-in-a-row right away.",
            "tier3_message": "Play Column 5, 6, or 7 to keep a stronger position.",
        }
    )
    res_t = LLMNarrator(_config(), client=_mock_client(fake_tac_reply)).narrate_intervention(
        deep_eval, 4, 0, {"should_mention_habit": False}, "2152737153", stage="all"
    )
    assert res_t["hints"][0]["message"] == deep_eval["hints"][0]["message"]
    assert res_t["hints"][1]["message"] == deep_eval["hints"][1]["message"]
    assert any("tier1_message: false_immediate_tactic" in n for n in res_t["guardrail_notes"])
    assert any("tier2_message: false_immediate_tactic" in n for n in res_t["guardrail_notes"])


def test_answer_coach_question_happy_guardrails_and_fallback() -> None:
    qa_context = {
        "is_terminal": False,
        "current_player": "Black (Player 1)",
        "move_number": 3,
        "game_phase": "opening",
        "active_threats": {"you": [], "opponent": []},
        "best_score_desc": {"plain_label": "Long-term winning edge (20 moves out)"},
        "best_moves": [4],
        "analyzed_columns": [
            {
                "col": 5,
                "row_1_indexed": 1,
                "score": -2,
                "score_label": "Long-term edge for opponent (20 moves out)",
                "horizon": "long",
                "tactical_flags": {},
                "geometry": {"blocked_on_one_side": True},
                "refutation_narrative": "If you drop in Column 5, your opponent replies in Column 4.",
            }
        ],
    }

    # Happy path
    ok_reply = json.dumps(
        {"answer": "Column 5 leaves your bottom-row pair capped on the left at Column 3."}
    )
    res_ok = LLMNarrator(_config(), client=_mock_client(ok_reply)).answer_coach_question(
        "Why is column 5 worse?", qa_context, reveal_solution=False, mentioned_cols=[5]
    )
    assert res_ok["source"] == "llm"
    assert res_ok["referenced_cols"] == [5]
    assert "Column 3" in res_ok["answer"]

    # Banned jargon guardrail -> deterministic fallback
    jargon_reply = json.dumps({"answer": "Your evaluation drops on this ply."})
    res_j = LLMNarrator(_config(), client=_mock_client(jargon_reply)).answer_coach_question(
        "Why is column 5 worse?", qa_context, reveal_solution=False, mentioned_cols=[5]
    )
    assert res_j["source"] == "fallback"
    assert any("banned_jargon" in n for n in res_j["guardrail_notes"])

    # Anti-leak guardrail when reveal_solution=False
    leak_reply = json.dumps({"answer": "Skip Column 5 and play Column 4 instead."})
    res_l = LLMNarrator(_config(), client=_mock_client(leak_reply)).answer_coach_question(
        "Why is column 5 worse?", qa_context, reveal_solution=False, mentioned_cols=[5]
    )
    assert res_l["source"] == "fallback"
    assert any("leaked" in n for n in res_l["guardrail_notes"])

    # Timeout fallback
    def timeout_handler(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    res_to = LLMNarrator(
        _config(), client=httpx.Client(transport=httpx.MockTransport(timeout_handler))
    ).answer_coach_question("Why column 5?", qa_context, reveal_solution=True, mentioned_cols=[5])
    assert res_to["source"] == "fallback"
    assert "Column 5" in res_to["answer"]


def test_answer_coach_question_multiturn_history_and_recent_note() -> None:
    captured_bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_bodies.append(json.loads(request.content.decode("utf-8")))
        content = json.dumps(
            {"answer": "Those open squares complete the horizontal pair in Column 5."}
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    history = [
        {"role": "user", "content": "How does Column 5 link up?"},
        {"role": "assistant", "content": "Column 5 builds a 2-in-a-row pair."},
    ]
    qa_context = {
        "is_terminal": False,
        "current_player": "Black (Player 1)",
        "move_number": 13,
        "game_phase": "midgame",
        "active_threats": {"you": [], "opponent": []},
        "best_score_desc": {"plain_label": "Long-term winning edge"},
        "best_moves": [5],
        "board_snapshot": {
            "black_discs": ["Col 4, Row 3"],
            "white_discs": ["Col 4, Row 6"],
            "next_landing_by_col": {"Col 4": "FULL", "Col 5": "Row 3"},
            "existing_lines": {"black": [], "white": []},
            "ascii_grid": "R6: . . . W . . .",
        },
        "analyzed_columns": [
            {
                "col": 5,
                "row_1_indexed": 3,
                "score": 1,
                "score_label": "Long-term winning edge",
                "horizon": "long",
                "tactical_flags": {},
                "geometry": {"connects_friendly_pair": True},
                "line_details": {
                    "active_axes": [
                        {
                            "direction": "horizontal",
                            "friendly_count": 2,
                            "linked_discs": ["Col 4, Row 3"],
                            "open_squares": ["Col 3, Row 3", "Col 6, Row 3"],
                            "creates_winning_threat": False,
                        }
                    ],
                    "new_winning_threats": [],
                    "blocks_opponent_threats": [],
                    "opponent_reply_reason": "general positional reply",
                },
                "refutation_narrative": "",
            }
        ],
    }

    res = LLMNarrator(
        _config(), client=httpx.Client(transport=httpx.MockTransport(handler))
    ).answer_coach_question(
        "Which exact squares do I need next?",
        qa_context,
        reveal_solution=True,
        mentioned_cols=[5],
        conversation_history=history,
        recent_coach_note="Board balance is close.",
    )
    assert res["source"] == "llm"
    assert len(captured_bodies) == 1
    msgs = captured_bodies[0]["messages"]
    assert msgs[0]["role"] == "system"
    assert msgs[1] == {"role": "user", "content": "How does Column 5 link up?"}
    assert msgs[2] == {"role": "assistant", "content": "Column 5 builds a 2-in-a-row pair."}
    user_payload = json.loads(msgs[3]["content"])
    assert user_payload["recent_coach_note"] == "Board balance is close."
    assert user_payload["position"]["board_snapshot"]["next_landing_by_col"]["Col 4"] == "FULL"
