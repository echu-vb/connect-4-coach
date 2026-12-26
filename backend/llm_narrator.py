"""Provider-agnostic OpenAI-compatible LLM narration layer with strict guardrails.

Designed around a reusable ``_call_chat_completion`` helper so future features
(e.g., interactive Q&A) can reuse the exact same transport and config.
"""

from __future__ import annotations

import copy
import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

NarrationStage = Literal["all", "tier1", "details"]

_SYSTEM_PROMPT_ALL = (
    "You are a direct, practical Connect 4 coach. Give concrete observations and actionable "
    "board-scan clues. No cryptic riddles, no rhetorical fluff, no emojis, and STRICTLY no em dashes "
    "or en dashes. Use only facts present in the JSON. "
    "BANNED JARGON: NEVER use the words 'evaluation', 'eval', 'ply', 'plies', or 'zugzwang'. "
    "Say 'winning edge', 'advantage', 'position', 'move', or 'turn'. "
    "PARITY RULE: NEVER mention 'row parity', 'odd row', 'even row', or 'parity'. "
    "DEEP POSITIONAL RULE: When primary_concept is deep_positional_drop, NEVER claim the opponent "
    "has an immediate win next turn, a 4-in-a-row next turn, or a 1-move fork; state plainly that "
    "the move loses ground over a multi-move sequence. "
    "Return ONLY valid JSON with keys tier1_message, tier2_message, tier3_message. "
    "Each message must be 1 to 2 crisp plain-text sentences. "
    "SUICIDE MOVE RULE: For suicide_move, you cannot block a floating threat square directly above an "
    "empty slot in Connect 4. NEVER tell the player to block that floating square; tell them to avoid "
    "playing in the column underneath it and pick a safe column elsewhere. "
    "TIER 1 RULE: Focus ONLY on why attempted_col runs into trouble (or what immediate win, block, or fork "
    "is currently on the board). STRICTLY forbid vague directional riddles like 'look for a horizontal pair "
    "on the open side', 'target active diagonals', or 'keep row parity'. Do NOT reveal any answer column. "
    "If prior_attempts_this_turn is non-empty, you may briefly contrast with the earlier column tried on this "
    "turn without calling it a past-game habit. "
    "HABIT RULE: When habit_memory.should_mention_habit is true, Tier 1 MUST include one brief explicit "
    "sentence referencing the repeat pattern (citing previous_in_game_plies if repeat_in_game_count > 0, "
    "or noting total_historical_count). When should_mention_habit is false, NEVER claim the player made "
    "this move or mistake before, in earlier turns, or in earlier games. "
    "TIER 2 RULE: Focus the player on the exact danger or threat area from highlight_cells without "
    "revealing best_moves. "
    "TIER 3 RULE: Walk through refutation_explanation.narrative to show how the opponent punishes "
    "attempted_col, and contrast that with why best_moves works."
)

_SYSTEM_PROMPT_TIER1 = (
    "You are a direct, practical Connect 4 coach. Give concrete observations and actionable "
    "board-scan clues. No cryptic riddles, no rhetorical fluff, no emojis, and STRICTLY no em dashes "
    "or en dashes. Use only facts present in the JSON. "
    "BANNED JARGON: NEVER use the words 'evaluation', 'eval', 'ply', 'plies', or 'zugzwang'. "
    "Say 'winning edge', 'advantage', 'position', 'move', or 'turn'. "
    "PARITY RULE: NEVER mention 'row parity', 'odd row', 'even row', or 'parity'. "
    "DEEP POSITIONAL RULE: When primary_concept is deep_positional_drop, NEVER claim the opponent "
    "has an immediate win next turn, a 4-in-a-row next turn, or a 1-move fork; state plainly that "
    "the move loses ground over a multi-move sequence. "
    "Return ONLY valid JSON with a single key: tier1_message (1 to 2 crisp plain-text sentences). "
    "SUICIDE MOVE RULE: For suicide_move, you cannot block a floating threat square directly above an "
    "empty slot in Connect 4. NEVER tell the player to block that floating square; tell them to avoid "
    "playing in the column underneath it and pick a safe column elsewhere. "
    "Focus ONLY on the exact consequence of attempted_col (or the immediate win, block, or fork currently "
    "on the board). STRICTLY forbid vague directional riddles like 'look for a horizontal pair on the open side' "
    "or 'target active diagonals'. Do NOT ask vague rhetorical questions. "
    "If prior_attempts_this_turn is non-empty, you may briefly note you also looked at that column "
    "on this turn, without calling it a past-game habit. "
    "HABIT RULE: When habit_memory.should_mention_habit is true, you MUST include one brief explicit "
    "sentence referencing the repeat pattern (citing previous_in_game_plies if repeat_in_game_count > 0, "
    "or noting the recurring habit count from total_historical_count). When should_mention_habit is false, "
    "NEVER claim the player made this move or mistake before, in earlier turns, or in earlier games."
)

_SYSTEM_PROMPT_DETAILS = (
    "You are a direct, practical Connect 4 coach. Give concrete observations and actionable "
    "explanations. No cryptic riddles, no rhetorical fluff, no emojis, and STRICTLY no em dashes "
    "or en dashes. Use only facts present in the JSON. "
    "BANNED JARGON: NEVER use the words 'evaluation', 'eval', 'ply', 'plies', or 'zugzwang'. "
    "Say 'winning edge', 'advantage', 'position', 'move', or 'turn'. "
    "PARITY RULE: NEVER mention 'row parity', 'odd row', 'even row', or 'parity'. "
    "DEEP POSITIONAL RULE: When primary_concept is deep_positional_drop, NEVER claim the opponent "
    "has an immediate win next turn, a 4-in-a-row next turn, or a 1-move fork; state plainly that "
    "the move loses ground over a multi-move sequence. "
    "Return ONLY valid JSON with keys tier2_message and tier3_message (each 1 to 2 crisp plain-text sentences). "
    "SUICIDE MOVE RULE: For suicide_move, you cannot block a floating threat square directly above an "
    "empty slot in Connect 4. NEVER tell the player to block that floating square; tell them to avoid "
    "playing in the column underneath it and pick a safe column elsewhere. "
    "TIER 2 RULE: Focus the player on the exact danger or threat area from highlight_cells and "
    "move_comparison, WITHOUT revealing the answer columns in best_moves. "
    "TIER 3 RULE: Explicitly walk through refutation_explanation.narrative to show how the opponent "
    "punishes attempted_col, and explain why best_moves solves the position."
)

_SYSTEM_PROMPT_QA = (
    "You are a calm, candid Connect 4 coach answering the player's specific question using ONLY "
    "the verified board snapshot and solver facts in the JSON payload. "
    "ANSWER FIRST: Directly answer what the player asked (specific squares, columns, whether a "
    "column is full, which discs are in a column, or how a line works). "
    "GROUND-TRUTH HIERARCHY: Trust position.board_snapshot (black_discs, white_discs, "
    "next_landing_by_col, existing_lines, ascii_grid) and position.analyzed_columns[].line_details "
    "for exact disc locations and lines. NEVER invent discs, empty squares, links, or threats not "
    "listed in the JSON. "
    "PAIR VS THREAT RULE: Strictly distinguish a 2-in-a-row pair (friendly_count == 2, "
    "creates_winning_threat is false) from a 3-in-a-row winning threat (friendly_count >= 3, "
    "creates_winning_threat is true). If a move only forms a 2-in-a-row pair, say plainly that it "
    "builds a pair, NOT a winning threat. "
    "MULTI-TURN RULE: Use prior conversation turns to resolve pronouns like 'that', 'it', or 'those "
    "squares', while verifying every board fact against the current JSON snapshot. "
    "PLAIN LANGUAGE: Never echo internal JSON field names (like board_snapshot, line_details, "
    "friendly_count, active_threats, next_landing_by_col). "
    "Write 2 to 4 concise plain-text sentences. "
    "NO em dashes, NO en dashes, NO emojis, NO markdown bullets, NO banned jargon "
    "(evaluation, eval, ply, plies, zugzwang), and NO row parity claims. "
    "If reveal_solution is false, explain honestly why the column(s) the user asked about work "
    "or struggle without revealing any unmentioned column from best_moves. "
    "Return ONLY valid JSON with a single key: answer."
)
_SYSTEM_PROMPT_POSTGAME = (
    "You are a direct, encouraging Connect 4 coach writing a concise post-game debrief. "
    "Use ONLY the exact stats, turning points, and concepts in the JSON. "
    "NEVER invent coordinates, columns, rows, or numbers not present in the JSON. "
    "No emojis and STRICTLY no em dashes or en dashes. "
    "Return ONLY valid JSON with keys headline, summary, next_game_drill. "
    "headline: 3 to 6 words. summary: 2 concise sentences covering accuracy and the main turning point. "
    "next_game_drill: 1 concrete actionable habit to practice next game."
)

_IMPOSSIBLE_COORD_RE = re.compile(
    r"\b(?:col(?:umn)?\s*(?:0|[89])|row\s*(?:0|[789]))\b",
    re.IGNORECASE,
)
_MENTIONED_COL_RE = re.compile(r"\bcol(?:umn)?\s*([1-7])\b", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_FALSE_HABIT_RE = re.compile(
    r"\b(?:made this (?:move|mistake) before|earlier games?|past games?|same mistake (?:again|before)|"
    r"again this game|you(?:'ve| have) (?:done|made|played) this before|recurring habit)\b",
    re.IGNORECASE,
)
_BANNED_JARGON_RE = re.compile(
    r"\b(?:evaluation|eval|ply|plies|zugzwang)\b",
    re.IGNORECASE,
)
_MISLEADING_PARITY_RE = re.compile(
    r"\b(?:row parity|odd[- ]row|even[- ]row|parity)\b",
    re.IGNORECASE,
)
_FALSE_IMMEDIATE_TACTIC_RE = re.compile(
    r"\b(?:next turn|immediate win|four-in-a-row|4-in-a-row|win in one)\b",
    re.IGNORECASE,
)
_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001F9FF"
    "\U0001FA00-\U0001FAFF"
    "\U00002600-\U000027BF"
    "]+",
    flags=re.UNICODE,
)


def sanitize_coaching_text(text: str) -> str:
    """Remove em/en dashes and emojis and tidy whitespace/punctuation.

    Preserves negative numbers written with en/em dash or Unicode minus (e.g. ``–2`` -> ``-2``).
    """
    cleaned = text.replace("\u2212", "-").replace("\u2011", "-")
    cleaned = re.sub(r"[\u2013\u2014](?=\d)", "-", cleaned)
    cleaned = cleaned.replace(" — ", ", ").replace("—", ", ")
    cleaned = cleaned.replace(" – ", ", ").replace("–", ", ")
    cleaned = _EMOJI_RE.sub("", cleaned)
    cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned)
    cleaned = re.sub(r"\.\s*,", ".", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    return cleaned.strip()


def _extract_json_object(text: str) -> dict[str, Any]:
    """Extract and parse a JSON object, tolerating markdown fences or brief preamble."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = _CODE_FENCE_RE.sub("", cleaned).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("LLM response did not contain a valid JSON object.")


def _normalize_model_name(name: str) -> str:
    cleaned = name.strip().lower()
    if cleaned.endswith(":latest"):
        cleaned = cleaned[: -len(":latest")]
    return cleaned


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


@dataclass
class LLMConfig:
    enabled: bool = True
    provider: str = "ollama"
    base_url: str = "http://127.0.0.1:11434/v1"
    api_key: str = "ollama"
    model: str = "phi4-mini"
    timeout_seconds: float = 20.0

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> LLMConfig:
        load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"), override=False)
        timeout_raw = os.getenv("LLM_TIMEOUT_SECONDS", "20")
        try:
            timeout = float(timeout_raw)
        except ValueError:
            timeout = 20.0
        return cls(
            enabled=_parse_bool(os.getenv("LLM_ENABLED"), default=True),
            provider=os.getenv("LLM_PROVIDER", "ollama").strip() or "ollama",
            base_url=os.getenv("LLM_BASE_URL", "http://127.0.0.1:11434/v1").strip().rstrip("/"),
            api_key=os.getenv("LLM_API_KEY", "ollama").strip() or "ollama",
            model=os.getenv("LLM_MODEL", "phi4-mini").strip() or "phi4-mini",
            timeout_seconds=timeout,
        )


def build_intervention_payload(
    evaluation: dict[str, Any],
    attempted_col: int,
    attempted_drop_row: int,
    habit_summary: dict[str, Any],
    move_history: str,
    stage: NarrationStage = "all",
    prior_attempts_this_turn: list[int] | None = None,
) -> dict[str, Any]:
    """Build the compact, strictly factual JSON payload sent to the LLM.

    For ``stage="tier1"``, ``best_moves`` and the best move column number are
    intentionally omitted so it is physically impossible for Tier 1 to leak them.
    """
    hints = evaluation.get("hints", [])
    tier1 = hints[0] if len(hints) >= 1 else {}
    tier2 = hints[1] if len(hints) >= 2 else {}
    tier3 = hints[2] if len(hints) >= 3 else {}

    tactics_summary = evaluation.get("tactics_summary", {})
    att_geom = tactics_summary.get("attempted_geometry") or {}
    best_geom = tactics_summary.get("best_move_geometry") or {}
    ref_explanation = tactics_summary.get("refutation_explanation") or {
        "steps": [],
        "narrative": "",
    }

    att_windows = att_geom.get("active_windows")
    best_windows = best_geom.get("active_windows")
    include_windows = (
        isinstance(att_windows, int)
        and isinstance(best_windows, int)
        and best_windows > att_windows
    )

    attempted_block: dict[str, Any] = {
        "sits_on_opponent": att_geom.get("sits_on_opponent"),
        "connects_friendly_pair": att_geom.get("connects_friendly_pair"),
        "extends_to_three": att_geom.get("extends_to_three"),
        "is_edge_col": att_geom.get("is_edge_col"),
        "on_bottom_row": att_geom.get("row") == 0 if "row" in att_geom else None,
    }
    best_benefits_block: dict[str, Any] = {
        "sits_on_opponent": best_geom.get("sits_on_opponent"),
        "connects_friendly_pair": best_geom.get("connects_friendly_pair"),
        "extends_to_three": best_geom.get("extends_to_three"),
        "on_bottom_row": best_geom.get("row") == 0 if "row" in best_geom else None,
    }
    if include_windows:
        attempted_block["active_windows"] = att_windows
        best_benefits_block["active_windows"] = best_windows

    move_comparison = {
        "attempted": attempted_block,
        "best_move_benefits": best_benefits_block,
    }

    highlight_cells_1idx = [
        {"col": int(hc["col"]), "row": int(hc["row"]) + 1, "kind": hc["kind"]}
        for hc in tier2.get("highlight_cells", [])
    ]

    habit_block = {
        "is_trackable_habit": bool(habit_summary.get("is_trackable_habit", False)),
        "should_mention_habit": bool(habit_summary.get("should_mention_habit", False)),
        "repeat_in_game_count": int(habit_summary.get("repeat_in_game_count", 0)),
        "previous_in_game_plies": list(habit_summary.get("previous_in_game_plies", [])),
        "total_historical_count": int(habit_summary.get("total_historical_count", 0)),
        "recent_matching_context": list(habit_summary.get("recent_matching_context", [])),
    }

    base: dict[str, Any] = {
        "ply": len(move_history) + 1,
        "game_phase": tactics_summary.get("game_phase"),
        "quality": evaluation.get("quality"),
        "primary_concept": evaluation.get("primary_concept"),
        "tactical_subtype": tactics_summary.get("tactical_subtype"),
        "attempted_col": int(attempted_col),
        "attempted_row_1_indexed": int(attempted_drop_row) + 1,
        "prior_attempts_this_turn": list(prior_attempts_this_turn or []),
        "move_comparison": move_comparison,
        "habit_memory": habit_block,
    }

    if stage == "tier1":
        # Never include best_moves or refutation_line in Tier 1 payload
        base["tactical_summary"] = {
            "tier1_fact": sanitize_coaching_text(tier1.get("message", "")),
        }
        return base

    base["best_moves"] = list(evaluation.get("best_moves", []))
    base["refutation_line"] = list(evaluation.get("refutation_line", []))
    base["refutation_explanation"] = ref_explanation

    if stage == "details":
        base["tactical_summary"] = {
            "tier2_fact": sanitize_coaching_text(tier2.get("message", "")),
            "tier3_fact": sanitize_coaching_text(tier3.get("message", "")),
            "highlight_cells": highlight_cells_1idx,
        }
        return base

    base["tactical_summary"] = {
        "tier1_fact": sanitize_coaching_text(tier1.get("message", "")),
        "tier2_fact": sanitize_coaching_text(tier2.get("message", "")),
        "tier3_fact": sanitize_coaching_text(tier3.get("message", "")),
        "highlight_cells": highlight_cells_1idx,
    }
    return base


def validate_narrated_hints(
    parsed: dict[str, Any],
    deterministic_hints: list[dict[str, Any]],
    attempted_col: int,
    best_moves: list[int],
    stage: NarrationStage = "all",
    should_mention_habit: bool = False,
    primary_concept: str | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Validate LLM-generated tier messages per tier and fall back on any violation."""
    updated = copy.deepcopy(deterministic_hints)
    notes: list[str] = []

    best_set = {int(c) for c in best_moves}
    tier2_highlights = updated[1].get("highlight_cells", []) if len(updated) >= 2 else []
    allowed_t2_cols = {int(attempted_col)} | {int(hc["col"]) for hc in tier2_highlights}

    if stage == "tier1":
        tier_specs = [(0, "tier1_message")]
    elif stage == "details":
        tier_specs = [(1, "tier2_message"), (2, "tier3_message")]
    else:
        tier_specs = [(0, "tier1_message"), (1, "tier2_message"), (2, "tier3_message")]

    for idx, key in tier_specs:
        if idx >= len(updated):
            break
        raw_val = parsed.get(key)
        if not isinstance(raw_val, str) or not raw_val.strip():
            notes.append(f"{key}: missing or empty; used fallback")
            continue

        msg = sanitize_coaching_text(raw_val)
        if not msg:
            notes.append(f"{key}: empty after sanitization; used fallback")
            continue
        if len(msg) > 500:
            notes.append(f"{key}: exceeded 500 characters; used fallback")
            continue

        if _IMPOSSIBLE_COORD_RE.search(msg):
            notes.append(f"{key}: impossible board coordinate detected; used fallback")
            continue

        if _BANNED_JARGON_RE.search(msg):
            notes.append(f"{key}: banned_jargon; used fallback")
            continue

        if _MISLEADING_PARITY_RE.search(msg):
            notes.append(f"{key}: misleading_parity; used fallback")
            continue

        if (
            primary_concept == "deep_positional_drop"
            and idx in (0, 1)
            and _FALSE_IMMEDIATE_TACTIC_RE.search(msg)
        ):
            notes.append(f"{key}: false_immediate_tactic; used fallback")
            continue

        if not should_mention_habit and _FALSE_HABIT_RE.search(msg):
            notes.append(f"{key}: false_habit_claim; used fallback")
            continue

        mentioned_cols = {int(m) for m in _MENTIONED_COL_RE.findall(msg)}
        if idx == 0:
            leaked = sorted(c for c in mentioned_cols if c in best_set and c != int(attempted_col))
            if leaked:
                notes.append(f"{key}: leaked best_moves column(s) {leaked}; used fallback")
                continue
        elif idx == 1:
            leaked = sorted(c for c in mentioned_cols if c in best_set and c not in allowed_t2_cols)
            if leaked:
                notes.append(f"{key}: leaked best_moves column(s) {leaked}; used fallback")
                continue

        updated[idx]["message"] = msg

    return updated, notes


class LLMNarrator:
    """OpenAI-compatible narration layer with deterministic guardrails and fallback."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.config = config or LLMConfig.from_env()
        self._external_client = client

    def _is_local_ollama(self) -> tuple[bool, str]:
        parsed_url = urlparse(self.config.base_url)
        is_ollama = (
            self.config.provider.lower() == "ollama"
            or (
                parsed_url.hostname in ("127.0.0.1", "localhost")
                and parsed_url.port == 11434
            )
        )
        origin = f"{parsed_url.scheme}://{parsed_url.netloc}" if parsed_url.netloc else ""
        return is_ollama, origin

    def _is_groq_reasoning_model(self) -> str | None:
        """Return reasoning effort override for Groq reasoning models, else None."""
        host = (urlparse(self.config.base_url).hostname or "").lower()
        model = self.config.model.lower()
        if "api.groq.com" not in host:
            return None
        if "gpt-oss" in model:
            return "low"
        if "qwen3" in model:
            return "none"
        return None

    def _get_client(self, timeout: float) -> tuple[httpx.Client, bool]:
        if self._external_client is not None:
            return self._external_client, False
        return httpx.Client(timeout=timeout), True

    def _call_chat_completion(
        self,
        system_prompt: str,
        user_payload: dict[str, Any],
        expect_json: bool = True,
        max_tokens: int = 450,
        history_messages: list[dict[str, str]] | None = None,
    ) -> tuple[str, float]:
        """Reusable OpenAI-compatible ``/chat/completions`` transport helper."""
        url = f"{self.config.base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.config.api_key}",
        }
        messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        if history_messages:
            messages.extend(history_messages)
        messages.append({"role": "user", "content": json.dumps(user_payload)})
        body: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "temperature": 0.4,
        }
        reasoning_effort = self._is_groq_reasoning_model()
        if reasoning_effort is not None:
            body["max_completion_tokens"] = max_tokens
            body["reasoning_effort"] = reasoning_effort
        else:
            body["max_tokens"] = max_tokens

        if expect_json:
            body["response_format"] = {"type": "json_object"}

        client, should_close = self._get_client(self.config.timeout_seconds)
        start = time.perf_counter()
        try:
            response = client.post(
                url,
                headers=headers,
                json=body,
                timeout=self.config.timeout_seconds,
            )
            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("LLM response content is not a string.")
            latency_ms = (time.perf_counter() - start) * 1000.0
            return content, latency_ms
        finally:
            if should_close:
                client.close()

    def check_health(self) -> dict[str, Any]:
        """Quick non-blocking reachability + model verification check."""
        base_result: dict[str, Any] = {
            "enabled": self.config.enabled,
            "reachable": False,
            "model_installed": False,
            "provider": self.config.provider,
            "model": self.config.model,
            "detail": "",
        }
        if not self.config.enabled:
            base_result["detail"] = "LLM narration disabled via LLM_ENABLED=false"
            return base_result

        is_ollama, origin = self._is_local_ollama()
        if is_ollama and origin:
            probe_url = f"{origin}/api/tags"
        else:
            probe_url = f"{self.config.base_url}/models"

        headers = {"Authorization": f"Bearer {self.config.api_key}"}
        client, should_close = self._get_client(2.0)
        try:
            resp = client.get(probe_url, headers=headers, timeout=2.0)
            resp.raise_for_status()
            data = resp.json()

            target = _normalize_model_name(self.config.model)
            installed_names: list[str] = []
            if is_ollama and isinstance(data.get("models"), list):
                for m in data["models"]:
                    if isinstance(m, dict) and isinstance(m.get("name"), str):
                        installed_names.append(_normalize_model_name(m["name"]))
                model_ok = target in installed_names
                base_result["model_installed"] = model_ok
                if not model_ok:
                    base_result["detail"] = (
                        f"Ollama reachable, but model '{self.config.model}' is not installed."
                    )
                    return base_result
            else:
                if isinstance(data.get("data"), list) and data["data"]:
                    cloud_ids = [
                        _normalize_model_name(m["id"])
                        for m in data["data"]
                        if isinstance(m, dict) and isinstance(m.get("id"), str)
                    ]
                    if cloud_ids and target not in cloud_ids:
                        base_result["model_installed"] = False
                        base_result["detail"] = (
                            f"{self.config.provider} reachable, but model '{self.config.model}' not listed."
                        )
                        return base_result
                base_result["model_installed"] = True

            base_result["reachable"] = True
            base_result["detail"] = f"{self.config.provider} ready ({self.config.model})"
            return base_result
        except Exception as exc:
            base_result["detail"] = f"Offline: {type(exc).__name__}"
            return base_result
        finally:
            if should_close:
                client.close()

    def warmup(self) -> dict[str, Any]:
        """Preload Ollama weights into VRAM with ``keep_alive: '15m'``."""
        if not self.config.enabled:
            return {"warmed": False, "detail": "LLM disabled"}
        is_ollama, origin = self._is_local_ollama()
        if not is_ollama or not origin:
            return {"warmed": False, "detail": "Non-Ollama provider; warmup skipped"}

        client, should_close = self._get_client(20.0)
        start = time.perf_counter()
        try:
            resp = client.post(
                f"{origin}/api/generate",
                json={"model": self.config.model, "prompt": "", "keep_alive": "15m"},
                timeout=20.0,
            )
            resp.raise_for_status()
            ms = (time.perf_counter() - start) * 1000.0
            return {"warmed": True, "latency_ms": round(ms, 2), "detail": "Model loaded in VRAM"}
        except Exception as exc:
            return {"warmed": False, "detail": f"Warmup failed: {type(exc).__name__}"}
        finally:
            if should_close:
                client.close()

    def narrate_intervention(
        self,
        evaluation: dict[str, Any],
        attempted_col: int,
        attempted_drop_row: int,
        habit_summary: dict[str, Any],
        move_history: str,
        stage: NarrationStage = "all",
        prior_attempts_this_turn: list[int] | None = None,
    ) -> dict[str, Any]:
        """Personalize deterministic 3-tier hints with strict anti-leak guardrails."""
        deterministic_hints = copy.deepcopy(evaluation.get("hints", []))

        def _fallback(reason: str, latency_ms: float = 0.0) -> dict[str, Any]:
            return {
                "hints": deterministic_hints,
                "stage": stage,
                "source": "fallback",
                "model": self.config.model,
                "latency_ms": round(latency_ms, 2),
                "guardrail_notes": [],
                "fallback_reason": reason,
                "habit_summary": habit_summary,
            }

        if not self.config.enabled:
            return _fallback("LLM narration disabled")

        if not deterministic_hints:
            return _fallback("No deterministic hints available")

        is_groq_reasoning = self._is_groq_reasoning_model() is not None
        if stage == "tier1":
            system_prompt = _SYSTEM_PROMPT_TIER1
            max_tokens = 600 if is_groq_reasoning else 120
        elif stage == "details":
            system_prompt = _SYSTEM_PROMPT_DETAILS
            max_tokens = 900 if is_groq_reasoning else 280
        else:
            system_prompt = _SYSTEM_PROMPT_ALL
            max_tokens = 1200 if is_groq_reasoning else 450

        payload = build_intervention_payload(
            evaluation=evaluation,
            attempted_col=attempted_col,
            attempted_drop_row=attempted_drop_row,
            habit_summary=habit_summary,
            move_history=move_history,
            stage=stage,
            prior_attempts_this_turn=prior_attempts_this_turn,
        )

        try:
            raw_content, latency_ms = self._call_chat_completion(
                system_prompt, payload, expect_json=True, max_tokens=max_tokens
            )
            parsed = _extract_json_object(raw_content)
        except httpx.TimeoutException:
            return _fallback("LLM request timed out")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = ""
            try:
                err_json = exc.response.json()
                if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                    detail = str(err_json["error"].get("message", "")).strip()
            except ValueError:
                pass
            if not detail:
                detail = exc.response.text.strip()[:200]
            return _fallback(f"HTTP {status}: {detail}")
        except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError, ValueError) as exc:
            return _fallback(f"LLM error: {type(exc).__name__}: {exc}")

        should_mention_habit = bool(habit_summary.get("should_mention_habit", False))
        validated_hints, guardrail_notes = validate_narrated_hints(
            parsed=parsed,
            deterministic_hints=deterministic_hints,
            attempted_col=attempted_col,
            best_moves=evaluation.get("best_moves", []),
            stage=stage,
            should_mention_habit=should_mention_habit,
            primary_concept=evaluation.get("primary_concept"),
        )

        return {
            "hints": validated_hints,
            "stage": stage,
            "source": "llm",
            "model": self.config.model,
            "latency_ms": round(latency_ms, 2),
            "guardrail_notes": guardrail_notes,
            "fallback_reason": None,
            "habit_summary": habit_summary,
        }

    def narrate_postgame_summary(
        self,
        game_analysis: dict[str, Any],
        profile_summary: dict[str, Any],
        user_player: int,
    ) -> dict[str, Any]:
        """Generate a concise post-game AI debrief with strict validation and fallback."""
        turning_points = game_analysis.get("turning_points", [])[:3]
        top_concept = (
            turning_points[0].get("primary_concept")
            if turning_points
            else None
        )
        drill_map = {
            "missed_immediate_win": "Before every move, scan all 7 columns for an instant four-in-a-row of your own.",
            "missed_mandatory_block": "After every opponent move, check if they have three in a row aligned with a playable space.",
            "suicide_move": "Before dropping in any column, inspect the square directly above your landing spot for an opponent win.",
            "allows_opponent_fork": "Neutralize opponent open three-in-a-rows before they branch into two simultaneous threats.",
            "missed_fork": "Look for moves that build two playable winning threats at once.",
            "center_control": "Claim Column 4 in your first two moves whenever it is safe and open.",
            "center_stack_conceded": "Contest Column 4 in the opening before developing outer columns.",
            "missed_bottom_row_connection": "Link two discs on Row 1 early to open threats toward both sides of the board.",
            "weak_edge_play": "Keep opening moves in Columns 3, 4, and 5 unless an edge move blocks a threat.",
            "unnecessary_vertical_stack": "Avoid stacking on top of an opponent disc unless it creates or blocks a threat.",
        }
        default_headline = "Post-Game Coaching Focus"
        default_summary = sanitize_coaching_text(
            game_analysis.get("focus_recommendation", "Review your turning points below.")
        )
        default_drill = drill_map.get(
            top_concept or "",
            "Step through each turning point on the board and verify the best column before checking the refutation.",
        )

        def _fallback(reason: str, latency_ms: float = 0.0) -> dict[str, Any]:
            return {
                "headline": default_headline,
                "summary": default_summary,
                "next_game_drill": default_drill,
                "source": "fallback",
                "model": self.config.model,
                "latency_ms": round(latency_ms, 2),
                "fallback_reason": reason,
            }

        if not self.config.enabled:
            return _fallback("LLM narration disabled")

        payload = {
            "user_player": int(user_player),
            "total_plies": len(game_analysis.get("eval_timeline", [])),
            "accuracy_pct": game_analysis.get("accuracy_pct"),
            "quality_counts": game_analysis.get("quality_counts", {}),
            "concept_counts": game_analysis.get("concept_counts", {}),
            "turning_points": [
                {
                    "ply": tp.get("ply"),
                    "played_col": tp.get("played_col"),
                    "best_moves": tp.get("best_moves", []),
                    "quality": tp.get("quality"),
                    "primary_concept": tp.get("primary_concept"),
                    "refutation_narrative": tp.get("refutation_narrative", ""),
                }
                for tp in turning_points
            ],
            "top_historical_weaknesses": profile_summary.get("top_weaknesses", []),
            "deterministic_focus": default_summary,
        }

        is_groq_reasoning = self._is_groq_reasoning_model() is not None
        max_tokens = 900 if is_groq_reasoning else 300

        try:
            raw_content, latency_ms = self._call_chat_completion(
                _SYSTEM_PROMPT_POSTGAME, payload, expect_json=True, max_tokens=max_tokens
            )
            parsed = _extract_json_object(raw_content)
        except httpx.TimeoutException:
            return _fallback("LLM request timed out")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = ""
            try:
                err_json = exc.response.json()
                if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                    detail = str(err_json["error"].get("message", "")).strip()
            except ValueError:
                pass
            if not detail:
                detail = exc.response.text.strip()[:200]
            return _fallback(f"HTTP {status}: {detail}")
        except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError, ValueError) as exc:
            return _fallback(f"LLM error: {type(exc).__name__}: {exc}")

        out_fields: dict[str, str] = {}
        for key in ("headline", "summary", "next_game_drill"):
            val = parsed.get(key)
            if not isinstance(val, str) or not val.strip():
                return _fallback(f"Missing or empty {key}", latency_ms)
            cleaned = sanitize_coaching_text(val)
            if not cleaned or _IMPOSSIBLE_COORD_RE.search(cleaned):
                return _fallback(f"Invalid coordinate or empty text in {key}", latency_ms)
            out_fields[key] = cleaned

        return {
            "headline": out_fields["headline"],
            "summary": out_fields["summary"],
            "next_game_drill": out_fields["next_game_drill"],
            "source": "llm",
            "model": self.config.model,
            "latency_ms": round(latency_ms, 2),
            "fallback_reason": None,
        }

    def answer_coach_question(
        self,
        question: str,
        qa_context: dict[str, Any],
        reveal_solution: bool = True,
        mentioned_cols: list[int] | None = None,
        conversation_history: list[dict[str, str]] | None = None,
        recent_coach_note: str | None = None,
    ) -> dict[str, Any]:
        """Answer a player's question strictly grounded in verified solver facts."""
        mentioned = list(mentioned_cols or [])
        analyzed = qa_context.get("analyzed_columns", [])
        referenced_cols = [int(c["col"]) for c in analyzed if isinstance(c.get("col"), int)]
        history_msgs: list[dict[str, str]] = []
        for entry in (conversation_history or [])[-8:]:
            role = entry.get("role")
            content = entry.get("content")
            if role in ("user", "assistant") and isinstance(content, str) and content.strip():
                history_msgs.append(
                    {"role": role, "content": sanitize_coaching_text(content)[:400]}
                )

        def _build_fallback_answer() -> str:
            if qa_context.get("is_terminal"):
                winner = qa_context.get("winner")
                if winner == "draw":
                    return "This game has already ended in a draw. Start a new game or review turning points in the Archive tab."
                return f"This game has already ended with Player {winner} winning. Review the key moments in the Archive tab."

            q_low = question.lower()
            snapshot = qa_context.get("board_snapshot") or {}
            next_land = snapshot.get("next_landing_by_col") or {}
            if ("full" in q_low or "pieces" in q_low or "discs" in q_low) and mentioned:
                bits: list[str] = []
                black_set = snapshot.get("black_discs") or []
                white_set = snapshot.get("white_discs") or []
                for c in mentioned[:2]:
                    prefix = f"Col {c},"
                    b_in = [d for d in black_set if d.startswith(prefix)]
                    w_in = [d for d in white_set if d.startswith(prefix)]
                    land = next_land.get(f"Col {c}", "unknown")
                    state_txt = "full" if land == "FULL" else f"open (next landing {land})"
                    bits.append(
                        f"Column {c} is {state_txt}, with Black at {b_in or 'none'} and White at {w_in or 'none'}."
                    )
                return sanitize_coaching_text(" ".join(bits))

            if analyzed:
                parts: list[str] = []
                for col_info in analyzed[:2]:
                    sc_fmt = f"+{col_info['score']}" if col_info["score"] > 0 else str(col_info["score"])
                    sentence = f"Column {col_info['col']} (Row {col_info['row_1_indexed']}) scores {sc_fmt}: {col_info['score_label']}."
                    ld = col_info.get("line_details") or {}
                    axes = ld.get("active_axes") or []
                    if axes:
                        top_ax = axes[0]
                        if top_ax.get("creates_winning_threat"):
                            sentence += (
                                f" It forms a {top_ax['direction']} 3-in-a-row threat linking "
                                f"{', '.join(top_ax.get('linked_discs', []))}."
                            )
                        else:
                            sentence += (
                                f" It builds a {top_ax['direction']} 2-in-a-row pair linking "
                                f"{', '.join(top_ax.get('linked_discs', []))} "
                                f"(open squares: {', '.join(top_ax.get('open_squares', []))})."
                            )
                    elif col_info.get("refutation_narrative"):
                        sentence += f" {col_info['refutation_narrative']}"
                    parts.append(sentence)
                return sanitize_coaching_text(" ".join(parts))

            my_t = qa_context.get("active_threats", {}).get("you", [])
            opp_t = qa_context.get("active_threats", {}).get("opponent", [])
            best_desc = qa_context.get("best_score_desc", {})
            base = f"Overall position: {best_desc.get('plain_label', 'balanced')}."
            if my_t or opp_t:
                base += f" You currently have {len(my_t)} threat(s) on the board while your opponent has {len(opp_t)}."
            else:
                base += " Focus on controlling the middle columns and building connected lines without leaving threats right above your moves."
            return sanitize_coaching_text(base)

        def _fallback(reason: str, latency_ms: float = 0.0, notes: list[str] | None = None) -> dict[str, Any]:
            return {
                "answer": _build_fallback_answer(),
                "referenced_cols": referenced_cols,
                "source": "fallback",
                "model": self.config.model,
                "latency_ms": round(latency_ms, 2),
                "guardrail_notes": notes or [],
                "fallback_reason": reason,
            }

        if not self.config.enabled:
            return _fallback("LLM narration disabled")

        payload: dict[str, Any] = {
            "question": sanitize_coaching_text(question),
            "reveal_solution": bool(reveal_solution),
            "position": qa_context,
        }
        if recent_coach_note:
            payload["recent_coach_note"] = sanitize_coaching_text(recent_coach_note)[:400]

        is_groq_reasoning = self._is_groq_reasoning_model() is not None
        max_tokens = 900 if is_groq_reasoning else 300

        try:
            raw_content, latency_ms = self._call_chat_completion(
                _SYSTEM_PROMPT_QA,
                payload,
                expect_json=True,
                max_tokens=max_tokens,
                history_messages=history_msgs,
            )
            parsed = _extract_json_object(raw_content)
        except httpx.TimeoutException:
            return _fallback("LLM request timed out")
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            detail = ""
            try:
                err_json = exc.response.json()
                if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
                    detail = str(err_json["error"].get("message", "")).strip()
            except ValueError:
                pass
            if not detail:
                detail = exc.response.text.strip()[:200]
            return _fallback(f"HTTP {status}: {detail}")
        except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError, ValueError) as exc:
            return _fallback(f"LLM error: {type(exc).__name__}: {exc}")

        raw_answer = parsed.get("answer")
        if not isinstance(raw_answer, str) or not raw_answer.strip():
            return _fallback("Missing or empty answer", latency_ms)

        answer = sanitize_coaching_text(raw_answer)
        notes: list[str] = []
        if _IMPOSSIBLE_COORD_RE.search(answer):
            notes.append("answer: impossible_coordinate; used fallback")
            return _fallback("Guardrail rejected impossible coordinate", latency_ms, notes)
        if _BANNED_JARGON_RE.search(answer):
            notes.append("answer: banned_jargon; used fallback")
            return _fallback("Guardrail rejected banned jargon", latency_ms, notes)
        if _MISLEADING_PARITY_RE.search(answer):
            notes.append("answer: misleading_parity; used fallback")
            return _fallback("Guardrail rejected misleading parity", latency_ms, notes)

        if not reveal_solution:
            mentioned_set = {int(c) for c in mentioned}
            best_set = {int(c) for c in qa_context.get("best_moves", [])}
            found_cols = {int(m) for m in _MENTIONED_COL_RE.findall(answer)}
            leaked = sorted(c for c in found_cols if c in best_set and c not in mentioned_set)
            if leaked:
                notes.append(f"answer: leaked best_moves {leaked}; used fallback")
                return _fallback("Guardrail prevented answer leak", latency_ms, notes)

        return {
            "answer": answer,
            "referenced_cols": referenced_cols,
            "source": "llm",
            "model": self.config.model,
            "latency_ms": round(latency_ms, 2),
            "guardrail_notes": notes,
            "fallback_reason": None,
        }
