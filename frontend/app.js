"use strict";

const ROWS = 6;
const COLS = 7;
const BOT_DELAY_MS = 350;

const state = {
  board: {
    move_history: "",
    grid: Array.from({ length: ROWS }, () => Array(COLS).fill(0)),
    current_player: 1,
    legal_moves: [1, 2, 3, 4, 5, 6, 7],
    is_terminal: false,
    winner: null,
    winning_cells: [],
  },
  userPlayer: 1,
  difficulty: "club",
  coachingMode: "live",
  strictness: "fundamentals",
  locked: false,
  hoveredCol: null,
  lastDrop: null, // { row, col }
  intervention: null, // { attemptedCol, attemptedDropRow, evaluation, tier }
  botTimerId: null,
};

// DOM references
const boardEl = document.getElementById("board");
const colHeadersEl = document.getElementById("col-headers");
const colMarkersEl = document.getElementById("col-markers");
const rowLabelsEl = document.getElementById("row-labels");
const statusDotEl = document.getElementById("status-dot");
const statusTextEl = document.getElementById("status-text");
const moveCountEl = document.getElementById("move-count");

const sideSelect = document.getElementById("side-select");
const difficultySelect = document.getElementById("difficulty-select");
const modeSelect = document.getElementById("mode-select");
const strictnessSelect = document.getElementById("strictness-select");
const newGameBtn = document.getElementById("new-game-btn");
const undoBtn = document.getElementById("undo-btn");

const praiseBannerEl = document.getElementById("praise-banner");
const coachCardEl = document.getElementById("coach-card");
const coachBadgeEl = document.getElementById("coach-badge");
const coachTierLabelEl = document.getElementById("coach-tier-label");
const coachTitleEl = document.getElementById("coach-title");
const coachMessageEl = document.getElementById("coach-message");
const coachRefutationEl = document.getElementById("coach-refutation");
const btnTryAgain = document.getElementById("btn-try-again");
const btnTier2 = document.getElementById("btn-tier2");
const btnTier3 = document.getElementById("btn-tier3");
const btnPlayAnyway = document.getElementById("btn-play-anyway");

const postgameCardEl = document.getElementById("postgame-card");
const postgameSummaryEl = document.getElementById("postgame-summary");
const moveStringOutputEl = document.getElementById("move-string-output");
const copyMovesBtn = document.getElementById("copy-moves-btn");

function buildBoardDom() {
  colHeadersEl.innerHTML = "";
  colMarkersEl.innerHTML = "";
  rowLabelsEl.innerHTML = "";
  boardEl.innerHTML = "";

  for (let col = 1; col <= COLS; col++) {
    const header = document.createElement("div");
    header.className = "col-header";
    header.textContent = String(col);
    header.dataset.col = String(col);
    header.addEventListener("mouseenter", () => setHoveredCol(col));
    header.addEventListener("mouseleave", () => setHoveredCol(null));
    header.addEventListener("click", () => handleColumnClick(col));
    colHeadersEl.appendChild(header);

    const marker = document.createElement("div");
    marker.className = "col-marker";
    marker.dataset.col = String(col);
    const preview = document.createElement("div");
    preview.className = "preview-disc p1";
    marker.appendChild(preview);
    marker.addEventListener("mouseenter", () => setHoveredCol(col));
    marker.addEventListener("mouseleave", () => setHoveredCol(null));
    marker.addEventListener("click", () => handleColumnClick(col));
    colMarkersEl.appendChild(marker);
  }

  // Render rows top-to-bottom: row 5 (Row 6) down to row 0 (Row 1)
  for (let row = ROWS - 1; row >= 0; row--) {
    const label = document.createElement("div");
    label.className = "row-label";
    label.textContent = String(row + 1);
    rowLabelsEl.appendChild(label);

    for (let col = 1; col <= COLS; col++) {
      const cell = document.createElement("div");
      cell.className = "cell";
      cell.dataset.row = String(row);
      cell.dataset.col = String(col);
      cell.addEventListener("mouseenter", () => setHoveredCol(col));
      cell.addEventListener("mouseleave", () => setHoveredCol(null));
      cell.addEventListener("click", () => handleColumnClick(col));
      boardEl.appendChild(cell);
    }
  }
}

function getCellElement(row, col1Indexed) {
  return boardEl.querySelector(`.cell[data-row="${row}"][data-col="${col1Indexed}"]`);
}

function getDropRowLocal(col1Indexed) {
  const c0 = col1Indexed - 1;
  if (c0 < 0 || c0 >= COLS) return null;
  for (let r = 0; r < ROWS; r++) {
    if (state.board.grid[r][c0] === 0) return r;
  }
  return null;
}

function canUserInteract() {
  return (
    !state.locked &&
    !state.intervention &&
    !state.board.is_terminal &&
    state.board.current_player === state.userPlayer
  );
}

function setHoveredCol(col) {
  state.hoveredCol = col;
  renderHoverPreview();
}

function renderHoverPreview() {
  const active = canUserInteract();
  const hoverCol = active ? state.hoveredCol : null;
  const landingRow =
    hoverCol !== null && state.board.legal_moves.includes(hoverCol)
      ? getDropRowLocal(hoverCol)
      : null;

  const markers = colMarkersEl.querySelectorAll(".col-marker");
  markers.forEach((marker) => {
    const col = Number(marker.dataset.col);
    const preview = marker.querySelector(".preview-disc");
    preview.className = `preview-disc p${state.userPlayer}`;
    const isHovered = col === hoverCol && landingRow !== null;
    marker.classList.toggle("hovered", isHovered);
  });

  boardEl.querySelectorAll(".cell.landing-preview").forEach((cell) => {
    cell.classList.remove("landing-preview");
  });
  if (landingRow !== null && hoverCol !== null) {
    const targetCell = getCellElement(landingRow, hoverCol);
    if (targetCell) {
      targetCell.classList.add("landing-preview");
    }
  }
}

function renderBoard(animateLast = false) {
  boardEl.classList.toggle("locked", state.locked || !!state.intervention);

  // Reset all cells
  boardEl.querySelectorAll(".cell").forEach((cell) => {
    cell.classList.remove(
      "last-move",
      "winning-cell",
      "hint-danger",
      "hint-block",
      "hint-win",
      "hint-fork",
      "hint-target",
      "hint-line"
    );
    cell.innerHTML = "";
  });

  // 1. Committed discs from board.grid[r][c0] -> DOM [data-row=r][data-col=c0+1]
  for (let r = 0; r < ROWS; r++) {
    for (let c0 = 0; c0 < COLS; c0++) {
      const val = state.board.grid[r][c0];
      if (val !== 1 && val !== 2) continue;
      const col = c0 + 1;
      const cell = getCellElement(r, col);
      if (!cell) continue;

      const disc = document.createElement("div");
      disc.className = `disc p${val}`;
      // 2. Disc drop animation target cell
      if (animateLast && state.lastDrop && state.lastDrop.row === r && state.lastDrop.col === col) {
        disc.classList.add("drop-anim");
      }
      cell.appendChild(disc);
      if (state.lastDrop && state.lastDrop.row === r && state.lastDrop.col === col) {
        cell.classList.add("last-move");
      }
    }
  }

  // 5. Ghost disc placement on Live Coach intervention
  if (state.intervention) {
    const ghostCell = getCellElement(
      state.intervention.attemptedDropRow,
      state.intervention.attemptedCol
    );
    if (ghostCell && ghostCell.children.length === 0) {
      const ghost = document.createElement("div");
      ghost.className = `disc p${state.userPlayer} ghost`;
      ghostCell.appendChild(ghost);
    }
  }

  // 8. Winning cells highlight (backend provides [row, col_1_indexed])
  for (const [wr, wc] of state.board.winning_cells) {
    const winCell = getCellElement(wr, wc);
    if (winCell) {
      winCell.classList.add("winning-cell");
    }
  }

  // 6 & 7. Active hints (Tier 2 or Tier 3)
  const suggestedCols = new Set();
  if (state.intervention && state.intervention.tier >= 2) {
    const hint = state.intervention.evaluation.hints[state.intervention.tier - 1];
    if (hint) {
      for (const hc of hint.highlight_cells || []) {
        const hcCell = getCellElement(hc.row, hc.col);
        if (hcCell) {
          hcCell.classList.add(`hint-${hc.kind}`);
        }
      }
      for (const line of hint.highlight_lines || []) {
        for (const [lr, lc] of line) {
          const lineCell = getCellElement(lr, lc);
          if (lineCell) {
            lineCell.classList.add("hint-line");
          }
        }
      }
      if (state.intervention.tier === 3) {
        for (const sc of hint.suggested_cols || []) {
          suggestedCols.add(sc);
        }
      }
    }
  }

  colMarkersEl.querySelectorAll(".col-marker").forEach((marker) => {
    const col = Number(marker.dataset.col);
    marker.classList.toggle("suggested", suggestedCols.has(col));
  });

  renderStatus();
  renderHoverPreview();
}

function renderStatus() {
  const b = state.board;
  moveCountEl.textContent = `Moves: ${b.move_history.length}`;
  undoBtn.disabled = state.locked || b.move_history.length === 0;

  statusDotEl.className = "status-dot";
  if (b.is_terminal) {
    if (b.winner === "draw") {
      statusDotEl.classList.add("draw");
      statusTextEl.textContent = "Game Over — Draw";
    } else if (b.winner === state.userPlayer) {
      statusDotEl.classList.add(`p${b.winner}`);
      statusTextEl.textContent = "You win!";
    } else {
      statusDotEl.classList.add(`p${b.winner}`);
      statusTextEl.textContent = "Bot wins!";
    }
    showPostGameCard();
    return;
  }

  postgameCardEl.classList.add("hidden");
  if (state.intervention) {
    statusDotEl.classList.add(`p${state.userPlayer}`);
    statusTextEl.textContent = "Coach paused your move";
    return;
  }

  statusDotEl.classList.add(`p${b.current_player}`);
  if (b.current_player === state.userPlayer) {
    const colorName = state.userPlayer === 1 ? "Red" : "Yellow";
    statusTextEl.textContent = `Your turn (${colorName})`;
  } else {
    statusTextEl.textContent = "Bot is thinking...";
  }
}

function showPraise(text) {
  if (!text) {
    praiseBannerEl.classList.add("hidden");
    praiseBannerEl.textContent = "";
    return;
  }
  praiseBannerEl.textContent = text;
  praiseBannerEl.classList.remove("hidden");
}

function renderCoachCard() {
  if (!state.intervention) {
    coachCardEl.classList.add("hidden");
    return;
  }
  const { evaluation, tier } = state.intervention;
  const hint = evaluation.hints[tier - 1];
  const quality = evaluation.quality;

  coachBadgeEl.textContent = quality.toUpperCase();
  coachBadgeEl.className = `badge ${quality}`;
  coachTierLabelEl.textContent = `Tier ${tier} of 3`;
  coachTitleEl.textContent = hint.title;
  coachMessageEl.textContent = hint.message;

  if (tier === 3 && evaluation.refutation_line && evaluation.refutation_line.length > 0) {
    const seq = evaluation.refutation_line.map((c) => `Col ${c}`).join(" → ");
    coachRefutationEl.textContent = `Forced refutation line: ${seq}`;
    coachRefutationEl.classList.remove("hidden");
  } else {
    coachRefutationEl.classList.add("hidden");
    coachRefutationEl.textContent = "";
  }

  btnTier2.disabled = tier >= 2;
  btnTier3.disabled = tier >= 3;
  coachCardEl.classList.remove("hidden");
}

function showPostGameCard() {
  const b = state.board;
  let summary = "The game ended in a draw.";
  if (b.winner === state.userPlayer) {
    summary = "Great game — you won! Save or copy the move string below for post-game review.";
  } else if (b.winner === 1 || b.winner === 2) {
    summary = "The bot won this one. Copy the move string below when you're ready to review.";
  }
  postgameSummaryEl.textContent = summary;
  moveStringOutputEl.value = b.move_history;
  postgameCardEl.classList.remove("hidden");
}

async function apiPost(path, payload) {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json();
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function clearBotTimer() {
  if (state.botTimerId !== null) {
    clearTimeout(state.botTimerId);
    state.botTimerId = null;
  }
}

function scheduleBotMove() {
  clearBotTimer();
  if (state.board.is_terminal || state.board.current_player === state.userPlayer) {
    return;
  }
  state.locked = true;
  renderStatus();

  state.botTimerId = setTimeout(async () => {
    state.botTimerId = null;
    try {
      const data = await apiPost("/api/bot-move", {
        move_history: state.board.move_history,
        difficulty: state.difficulty,
      });
      state.board = data.board;
      state.lastDrop = { row: data.drop_row, col: data.bot_col };
      state.locked = false;
      renderBoard(true);
    } catch (err) {
      state.locked = false;
      statusTextEl.textContent = `Error: ${err.message}`;
      renderBoard(false);
    }
  }, BOT_DELAY_MS);
}

async function submitUserMove(col, forcePlay = false) {
  if (state.locked) return;
  if (!forcePlay && state.intervention) return;
  if (state.board.is_terminal) return;
  if (!state.board.legal_moves.includes(col)) return;

  state.locked = true;
  showPraise(null);
  renderBoard(false);

  try {
    const data = await apiPost("/api/move", {
      move_history: state.board.move_history,
      col,
      coaching_mode: state.coachingMode,
      strictness: state.strictness,
      force_play: forcePlay,
    });

    if (data.status === "intervened") {
      state.intervention = {
        attemptedCol: data.attempted_col,
        attemptedDropRow: data.attempted_drop_row,
        evaluation: data.evaluation,
        tier: 1,
      };
      state.board = data.board;
      state.locked = false;
      renderCoachCard();
      renderBoard(false);
      return;
    }

    // Committed
    state.intervention = null;
    renderCoachCard();
    state.board = data.board;
    state.lastDrop = { row: data.drop_row, col: data.played_col };

    if (state.coachingMode === "live" && data.evaluation && data.evaluation.praise) {
      showPraise(data.evaluation.praise);
    }

    state.locked = false;
    renderBoard(true);

    if (!state.board.is_terminal && state.board.current_player !== state.userPlayer) {
      scheduleBotMove();
    }
  } catch (err) {
    state.locked = false;
    statusTextEl.textContent = `Error: ${err.message}`;
    renderBoard(false);
  }
}

function handleColumnClick(col) {
  if (!canUserInteract()) return;
  submitUserMove(col, false);
}

async function startNewGame() {
  clearBotTimer();
  state.userPlayer = Number(sideSelect.value);
  state.difficulty = difficultySelect.value;
  state.coachingMode = modeSelect.value;
  state.strictness = strictnessSelect.value;
  state.intervention = null;
  state.lastDrop = null;
  state.locked = false;
  showPraise(null);
  renderCoachCard();

  try {
    const board = await apiPost("/api/board-state", { move_history: "" });
    state.board = board;
    renderBoard(false);
    if (state.userPlayer === 2) {
      scheduleBotMove();
    }
  } catch (err) {
    statusTextEl.textContent = `Error: ${err.message}`;
  }
}

async function undoTurn() {
  if (state.locked) return;
  clearBotTimer();
  state.intervention = null;
  renderCoachCard();
  showPraise(null);

  let mh = state.board.move_history;
  if (mh.length === 0) return;

  // Pop back to the user's previous turn
  if (state.board.current_player === state.userPlayer) {
    if (mh.length >= 2) {
      mh = mh.slice(0, -2);
    } else if (state.userPlayer === 1) {
      mh = "";
    }
  } else {
    mh = mh.slice(0, -1);
  }

  state.locked = true;
  try {
    const board = await apiPost("/api/board-state", { move_history: mh });
    state.board = board;
    state.lastDrop = null;
    state.locked = false;
    renderBoard(false);
  } catch (err) {
    state.locked = false;
    statusTextEl.textContent = `Error: ${err.message}`;
  }
}

// Event bindings
newGameBtn.addEventListener("click", startNewGame);
undoBtn.addEventListener("click", undoTurn);

difficultySelect.addEventListener("change", () => {
  state.difficulty = difficultySelect.value;
});
modeSelect.addEventListener("change", () => {
  state.coachingMode = modeSelect.value;
});
strictnessSelect.addEventListener("change", () => {
  state.strictness = strictnessSelect.value;
});
sideSelect.addEventListener("change", startNewGame);

btnTryAgain.addEventListener("click", () => {
  state.intervention = null;
  renderCoachCard();
  renderBoard(false);
});

btnTier2.addEventListener("click", () => {
  if (!state.intervention) return;
  state.intervention.tier = 2;
  renderCoachCard();
  renderBoard(false);
});

btnTier3.addEventListener("click", () => {
  if (!state.intervention) return;
  state.intervention.tier = 3;
  renderCoachCard();
  renderBoard(false);
});

btnPlayAnyway.addEventListener("click", () => {
  if (!state.intervention) return;
  const col = state.intervention.attemptedCol;
  state.intervention = null;
  renderCoachCard();
  submitUserMove(col, true);
});

copyMovesBtn.addEventListener("click", async () => {
  const val = moveStringOutputEl.value;
  if (!val) return;
  try {
    await navigator.clipboard.writeText(val);
    copyMovesBtn.textContent = "Copied!";
    setTimeout(() => { copyMovesBtn.textContent = "Copy"; }, 1200);
  } catch {
    moveStringOutputEl.select();
    document.execCommand("copy");
  }
});

document.addEventListener("keydown", (event) => {
  if (event.target.tagName === "INPUT" || event.target.tagName === "SELECT") return;
  if (event.key >= "1" && event.key <= "7") {
    handleColumnClick(Number(event.key));
  }
});

buildBoardDom();
startNewGame();
