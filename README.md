# Connect 4 Coach

A local Connect 4 training studio built on a **neuro-symbolic architecture**. It pairs an exact C++-backed Connect 4 solver (`bitbully` with a 12-ply opening database) and a deterministic pure-geometry tactics engine with a provider-agnostic LLM narration and grounded Q&A layer.

Play against a 4-tier calibrated bot ladder, receive progressive 3-tier hints on short tactical errors, ask follow-up questions grounded in a full board snapshot, and review played or imported games with an interactive SVG evaluation chart and animated refutation playback.

<!-- Screenshot slots: add images under docs/screenshots/ and uncomment below -->
<!--
![Play Mode Dark Theme](docs/screenshots/play-dark.png)
![Live Coaching & Grounded Q&A](docs/screenshots/live-qa.png)
![Review & Archive Workspace](docs/screenshots/review-archive.png)
-->

## Why Neuro-Symbolic

Raw LLMs and raw game solvers each fail as coaches on their own:

- **Raw LLMs fail at spatial truth:** When asked to analyze a Connect 4 grid directly, language models drift on column/row coordinates, invent diagonals, and hallucinate threats that do not exist.
- **Raw solvers fail as teachers:** An exact integer score such as `+4` or `-1` tells you *which* column is optimal, but not *why* a move drops ground or what tactical concept to practice.

Connect 4 Coach separates **truth generation** from **natural-language explanation**:

```text
+-----------------------------------+
| Browser UI                        |
| Vanilla HTML/CSS/JS + Web Audio   |
+-----------------+-----------------+
                  | HTTP/JSON (stateless)
                  v
+-----------------------------------+
| FastAPI Backend (backend/api.py)  |
+-----------------+-----------------+
                  |
       +----------+----------+
       |                     |
       v                     v
+--------------+    +-------------------+
| Exact Solver |    | Pure-Geometry     |
| BitBully     |    | Analyzer          |
| (12-ply DB)  |    | (threats, forks,  |
| LRU cache    |    |  board snapshot)  |
+------+-------+    +---------+---------+
       |                      |
       +----------+-----------+
                  v
+-----------------------------------+
| Verified Fact Payload             |
| + Atomic Habit Memory (JSON)      |
+-----------------+-----------------+
                  |
                  v
+-----------------------------------+
| OpenAI-Compatible LLM Client      |
| Ollama (local) or Groq (cloud)    |
+-----------------+-----------------+
                  |
                  v
+-----------------------------------+
| Deterministic Guardrail Validator |
| + Instant Template Fallback       |
+-----------------------------------+
```

## Key Engineering Highlights

- **Exact Solver & Horizon Filtering:** `SolverBridge` wraps `bitbully` with a `4096`-entry LRU cache and principal-variation helper. In `Fundamentals` strictness mode, a 5-move tactical horizon filter pauses learners only on concrete, verifiable tactics (immediate wins/blocks, suicide moves, forks, short forced sequences) rather than deep 35-move opening-book drifts.
- **Deterministic LLM Guardrails:** Every LLM response passes through a validation pipeline before reaching the UI:
  - Tolerant JSON extraction (strips markdown fences and extracts valid JSON objects).
  - Physical omission of `best_moves` and `refutation_line` from Tier 1 prompt payloads so Tier 1 cannot leak answers.
  - Per-tier anti-leak checks on Tier 1 and Tier 2 outputs.
  - Impossible coordinate rejection (blocks `Column 0/8/9` and `Row 0/7/8/9`).
  - Banned engine-jargon filter (blocks `evaluation`, `eval`, `ply`, `plies`, `zugzwang`).
  - Ungrounded parity claim filter and false immediate-tactic filter on deep positional drops.
  - False habit-claim detection when `should_mention_habit` is `false`.
  - Text sanitizer that removes stray em/en dashes and emojis while preserving negative numbers, with automatic per-tier fallback to deterministic coaching templates.
- **Full-Board Grounded Q&A:** `POST /api/ask-coach` sends a Dual-Layer Board Snapshot (`black_discs`, `white_discs`, `next_landing_by_col`, deduplicated unobstructed `existing_lines`, per-column `line_details` distinguishing 2-in-a-row pairs from 3-in-a-row winning threats, plus a labeled ASCII reference grid). In the UI, Q&A threads are scoped per move number and archived as clickable `MOVE N` boxes so follow-up questions never bleed context from different board states.
- **Provider-Agnostic Inference & Quota Engineering:** A single `httpx`-based OpenAI-compatible client supports both local Ollama and hosted Groq via `.env`. Tier 2 and Tier 3 LLM narrations are fetched lazily on demand and cached per turn in the client, cutting API calls roughly in half compared to eager prefetching. Reasoning models on Groq (`gpt-oss`, `qwen3`) automatically receive `max_completion_tokens` and `reasoning_effort` overrides without polluting Ollama payloads.
- **Persistent Local Storage & Post-Game Studio:** Atomic JSON writes (`os.replace`) persist `data/player_profile.json` (rolling 25-entry mistake/game history) and `data/saved_games.json` (100-game archive with rename/copy/delete). Includes a 4-tier bot ladder (`Beginner`, `Club`, `Strong`, `Perfect`), zero-dependency SVG evaluation chart, move scrubber, animated refutation playback, and external move-string importer.
- **Zero-Framework UI & Acoustic Design:** Pure HTML, CSS, and JavaScript with monochrome Light (`Washi Paper & Sumi Ink`) and Dark (`Moonlit Obsidian`) themes, a flush desktop studio layout, and a pure Web Audio API filtered-noise modal synthesizer (`frontend/sound.js`) with zero external audio files.

## Measured Local Performance

All measurements below were collected on this Windows machine (Python 3.11.0, `bitbully==0.1.1`, `bitbully-databases==0.1.1` with 12-ply opening book loaded):

| Benchmark / Suite | Workload | Measured Result |
| --- | --- | --- |
| Empty board exact solve (cold) | `""` (opening book loaded) | `90.22 ms` (`best=[4]`, score `+1`) |
| Midgame exact solve (cold) | `"444443655374"` (12 moves played) | `68.42 ms` (`best=[5, 7]`, score `+4`) |
| Geometry + full board snapshot | `analyze_move_tactics` + `build_board_snapshot` (avg over 100 runs) | `3.504 ms` |
| Full post-game analysis (fresh cache) | `analyze_game("44433542565562", 1)` (14 moves) | `151.87 ms` |
| Offline pytest suite | All unit, guardrail, store, solver, and API tests | `114 passed, 1 warning in 3.93s` |

## Project Structure

```text
connect4-coach/
  backend/
    __init__.py
    board.py          # Zero-dependency 7x6 board (1-indexed cols, 0-indexed rows internally)
    solver_bridge.py  # BitBully wrapper, LRU cache, PV helper, horizon-aware score labels
    analyzer.py       # Pure-geometry threats, forks, refutation explainer, board snapshots
    coach.py          # Deterministic evaluator, 3-tier hints, post-game analysis
    bots.py           # 4-tier calibrated bot ladder (beginner, club, strong, perfect)
    profile_store.py  # Atomic JSON cross-game habit memory (data/player_profile.json)
    game_store.py     # Atomic JSON saved games archive (data/saved_games.json)
    llm_narrator.py   # OpenAI-compatible LLM client, guardrails, Q&A, post-game debrief
    api.py            # Stateless FastAPI backend + static frontend serving
  frontend/
    index.html        # Play and Review & Archive workspaces
    styles.css        # Monochrome Light/Dark design system and flush studio layout
    app.js            # Board rendering, coaching flow, per-turn Q&A log, SVG eval chart
    sound.js          # Web Audio API modal filtered-noise hardwood piece synthesizer
  tests/
    test_solver_bridge.py
    test_analyzer.py
    test_coach.py
    test_bots.py
    test_profile_store.py
    test_game_store.py
    test_llm_narrator.py
    test_api.py
  docs/
    screenshots/      # Placeholder folder for UI screenshots
  run.py              # Local uvicorn launcher (127.0.0.1:8000)
  requirements.txt
  .env.example
  .gitignore
```

## Quick Start

Requires Python 3.10+.

### 1. Create a virtual environment and install dependencies

Windows (PowerShell):

```powershell
cd connect4-coach
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

macOS / Linux:

```bash
cd connect4-coach
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

### 2. Configure an LLM backend (optional)

Edit `.env` to choose one of three modes:

- **Groq (Free Tier, fast hosted inference):** Uncomment the Groq preset in `.env.example`, set `LLM_API_KEY` to your Groq API key, and keep `LLM_MODEL=openai/gpt-oss-20b`.
- **Ollama (100% Local):** Keep the default Ollama preset (`LLM_BASE_URL=http://127.0.0.1:11434/v1`, `LLM_MODEL=phi4-mini`) and make sure Ollama is running with that model pulled.
- **Instant Mode (No LLM):** Set `LLM_ENABLED=false` to use deterministic solver-backed coaching templates with zero external calls.

### 3. Run the app

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe run.py
```

macOS / Linux:

```bash
python run.py
```

Open `http://127.0.0.1:8000` in your browser.

### 4. Run the offline test suite

Windows (PowerShell):

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

macOS / Linux:

```bash
pytest -v
```

All LLM tests use `httpx.MockTransport` and isolated temporary directories (`tmp_path`), so the test suite runs 100% offline without calling any live LLM API or modifying local `data/` files.

## API Reference

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/health` | Backend health check and opening-book status |
| `GET` | `/api/llm/status` | Non-blocking LLM reachability and model check |
| `POST` | `/api/board-state` | Replay a move string and return serialized board state |
| `POST` | `/api/move` | Evaluate and optionally intervene on a user move (`live` / `postgame`) |
| `POST` | `/api/bot-move` | Select and apply a move from the 4-tier bot ladder |
| `POST` | `/api/narrate-intervention` | Generate Tier 1 or Tier 2/3 LLM coaching with guardrails |
| `POST` | `/api/ask-coach` | Answer a question grounded in full board snapshot and per-turn history |
| `POST` | `/api/analyze-game` | Run full post-game review, turning points, and optional AI debrief |
| `GET` | `/api/games` | List saved games (newest first) |
| `POST` | `/api/games` | Validate and save a played or imported game |
| `PATCH` | `/api/games/{game_id}` | Rename a saved game label |
| `DELETE` | `/api/games/{game_id}` | Delete a saved game |
| `GET` | `/api/profile` | Read persistent habit stats and top weaknesses |
| `POST` | `/api/profile/mistake` | Record a mistake against habit memory |
| `POST` | `/api/profile/reset` | Reset persistent habit stats |
| `POST` | `/api/record-game` | Record a completed game result by difficulty |

## Design Tradeoffs & Future Work

- **Pure-geometry analyzer separate from solver calls:** Tactical pattern checks (`find_threats`, `detect_fork_after_move`, `build_board_snapshot`) never invoke the solver inside loops. This keeps geometry analysis around `3.5 ms` while keeping exact move scoring decoupled and cacheable.
- **Local GPU VRAM vs. hosted inference:** On 6 GB consumer GPUs, local quantized models can stall or fall back on cold loads, whereas Groq LPU inference responds in roughly half a second. The single OpenAI-compatible client lets users switch providers in `.env` without changing application code.
- **Zero-downtime fallbacks:** Free-tier cloud endpoints enforce rate limits and occasional schema errors. Every LLM call degrades gracefully to deterministic solver-backed templates with transparent fallback reporting instead of breaking gameplay.
- **Planned next steps:** Automated end-to-end browser tests (Playwright) covering coordinate alignment and per-turn Q&A archiving, plus exportable game review reports.
