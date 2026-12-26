"use strict";

const ROWS = 6;
const COLS = 7;
const BOT_DELAY_MS = 350;
const REFUTATION_STEP_MS = 650;
const THEME_STORAGE_KEY = "connect4_theme";

const CONCEPT_LABELS = {
  missed_immediate_win: "Missed Wins",
  missed_mandatory_block: "Missed Blocks",
  suicide_move: "Suicide Moves",
  allows_opponent_fork: "Opponent Forks",
  missed_fork: "Missed Forks",
  missed_short_win: "Missed Forced Win",
  short_horizon_loss: "Short-Term Danger",
  center_control: "Center Control",
  center_stack_conceded: "Center Stack Control",
  missed_bottom_row_connection: "Bottom-Row Connections",
  weak_edge_play: "Edge Column Play",
  unnecessary_vertical_stack: "Unproductive Stacking",
  deep_positional_drop: "Positional Shifts",
  strategic_drop: "Positional Shifts",
};

function calmQualityLabel(quality) {
  if (quality === "blunder") return "KEY MOMENT";
  if (quality === "mistake" || quality === "inaccuracy") return "TACTICAL NOTE";
  if (quality === "best") return "STRONG MOVE";
  return "SOLID MOVE";
}

const state = {
  mode: "play", // "play" | "review"
  theme: "light",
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
  aiCoachEnabled: false,
  llmStatus: { enabled: false, reachable: false, provider: "ollama", model: "" },
  locked: false,
  hoveredCol: null,
  lastDrop: null,
  lastPraise: null,
  lastBigPictureNote: null,
  lastScoreSummary: null,
  intervention: null,
  liveRefutationTimers: [],
  liveRefutationActive: false,
  liveRefutationMovesShown: 0,
  qaThreadsByMove: {},
  viewingArchivedQaMove: null,
  qaLoading: false,
  qaAbortController: null,
  botTimerId: null,
  tier1AbortController: null,
  detailsAbortController: null,
  turnNarrationCache: new Map(),
  sessionMistakes: [],
  triedColsThisTurn: [],
  recordedInterventionKeys: new Set(),
  sessionBlunders: 0,
  sessionMistakesCount: 0,
  gameRecorded: false,
  gameSaved: false,
  winSoundPlayed: false,
  profile: null,
  savedGames: [],
  review: {
    analysis: null,
    moveHistory: "",
    userPlayer: 1,
    ply: 0,
    activeTurningPointIdx: null,
    refutationTimers: [],
    refutationActive: false,
    refutationMovesShown: 0,
  },
};

// DOM references
const workspaceEl = document.getElementById("workspace");
const boardEl = document.getElementById("board");
const colHeadersEl = document.getElementById("col-headers");
const colMarkersEl = document.getElementById("col-markers");
const rowLabelsEl = document.getElementById("row-labels");

const tabPlayBtn = document.getElementById("tab-play");
const tabReviewBtn = document.getElementById("tab-review");
const soundToggleBtn = document.getElementById("sound-toggle-btn");
const themeToggleBtn = document.getElementById("theme-toggle-btn");

const playStatusStripEl = document.getElementById("play-status-strip");
const statusDiscEl = document.getElementById("status-disc");
const statusTextEl = document.getElementById("status-text");
const moveCountEl = document.getElementById("move-count");
const gameOverActionsEl = document.getElementById("game-over-actions");
const reviewThisGameBtn = document.getElementById("review-this-game-btn");
const copyMovesBtn = document.getElementById("copy-moves-btn");
const playBoardTipEl = document.getElementById("play-board-tip");

const sideSelect = document.getElementById("side-select");
const difficultySelect = document.getElementById("difficulty-select");
const modeSelect = document.getElementById("mode-select");
const strictnessSelect = document.getElementById("strictness-select");
const aiCoachToggle = document.getElementById("ai-coach-toggle");
const aiModelStatusEl = document.getElementById("ai-model-status");
const aiModelDotEl = document.getElementById("ai-model-dot");
const aiModelIdEl = document.getElementById("ai-model-id");
const aiModelStateEl = document.getElementById("ai-model-state");
const newGameBtn = document.getElementById("new-game-btn");
const undoBtn = document.getElementById("undo-btn");

const scoreGuideBtn = document.getElementById("score-guide-btn");
const scoreGuideBoxEl = document.getElementById("score-guide-box");
const scoreStripContentEl = document.getElementById("score-strip-content");
const coachIdleStateEl = document.getElementById("coach-idle-state");
const coachIdleTextEl = document.getElementById("coach-idle-text");
const praiseBoxEl = document.getElementById("praise-box");
const coachCardEl = document.getElementById("coach-card");
const coachTierLabelEl = document.getElementById("coach-tier-label");
const coachSourceLineEl = document.getElementById("coach-source-line");
const coachTitleEl = document.getElementById("coach-title");
const coachMessageEl = document.getElementById("coach-message");
const coachRefutationWrapEl = document.getElementById("coach-refutation-wrap");
const coachRefutationEl = document.getElementById("coach-refutation");
const btnPreviewRefutation = document.getElementById("btn-preview-refutation");
const btnTryAgain = document.getElementById("btn-try-again");
const btnTier2 = document.getElementById("btn-tier2");
const btnTier3 = document.getElementById("btn-tier3");
const btnPlayAnyway = document.getElementById("btn-play-anyway");
const qaThreadBoxEl = document.getElementById("qa-thread-box");
const qaThreadTitleEl = document.getElementById("qa-thread-title");
const qaThreadListEl = document.getElementById("qa-thread-list");
const qaHistoryBarEl = document.getElementById("qa-history-bar");
const qaHistoryChipsEl = document.getElementById("qa-history-chips");
const qaDismissBtn = document.getElementById("qa-dismiss-btn");
const qaQuick1Btn = document.getElementById("qa-quick-1");
const qaQuick2Btn = document.getElementById("qa-quick-2");
const askCoachForm = document.getElementById("ask-coach-form");
const askCoachInput = document.getElementById("ask-coach-input");
const askCoachBtn = document.getElementById("ask-coach-btn");

const habitGamesPlayedEl = document.getElementById("habit-games-played");
const habitRecordLabelEl = document.getElementById("habit-record-label");
const habitRecordValueEl = document.getElementById("habit-record-value");
const habitWeaknessListEl = document.getElementById("habit-weakness-list");
const resetStatsBtn = document.getElementById("reset-stats-btn");
const recentGamesListEl = document.getElementById("recent-games-list");
const viewAllGamesBtn = document.getElementById("view-all-games-btn");

// Review DOM
const reviewScrubberEl = document.getElementById("review-scrubber");
const scrubStartBtn = document.getElementById("scrub-start-btn");
const scrubPrevBtn = document.getElementById("scrub-prev-btn");
const scrubNextBtn = document.getElementById("scrub-next-btn");
const scrubEndBtn = document.getElementById("scrub-end-btn");
const scrubberReadoutEl = document.getElementById("scrubber-readout");
const scrubberQualityStampEl = document.getElementById("scrubber-quality-stamp");
const refutationCaptionEl = document.getElementById("refutation-caption");

const reviewEmptyStateEl = document.getElementById("review-empty-state");
const reviewSummaryBlockEl = document.getElementById("review-summary-block");
const reviewAccuracyEl = document.getElementById("review-accuracy");
const reviewQualityCountsEl = document.getElementById("review-quality-counts");
const debriefHeadlineEl = document.getElementById("debrief-headline");
const reviewDebriefSourceEl = document.getElementById("review-debrief-source");
const debriefSummaryEl = document.getElementById("debrief-summary");
const debriefDrillEl = document.getElementById("debrief-drill");
const evalChartBlockEl = document.getElementById("eval-chart-block");
const evalChartEl = document.getElementById("eval-chart");
const turningPointsBlockEl = document.getElementById("turning-points-block");
const turningPointsListEl = document.getElementById("turning-points-list");

const backToPlayBtn = document.getElementById("back-to-play-btn");
const importMovesInput = document.getElementById("import-moves-input");
const importLabelInput = document.getElementById("import-label-input");
const importSideSelect = document.getElementById("import-side-select");
const analyzeGameBtn = document.getElementById("analyze-game-btn");
const saveImportBtn = document.getElementById("save-import-btn");
const importErrorEl = document.getElementById("import-error");
const importStatusEl = document.getElementById("import-status");
const archiveCountEl = document.getElementById("archive-count");
const archiveListEl = document.getElementById("archive-list");

function playerName(player) {
  return player === 1 ? "Black" : "White";
}

function applyTheme(theme) {
  state.theme = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", state.theme);
  themeToggleBtn.textContent = `THEME: ${state.theme.toUpperCase()}`;
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, state.theme);
  } catch {
    // Ignore storage failures
  }
}

function initThemeAndSound() {
  let savedTheme = "light";
  try {
    if (window.localStorage.getItem(THEME_STORAGE_KEY) === "dark") {
      savedTheme = "dark";
    }
  } catch {
    savedTheme = "light";
  }
  applyTheme(savedTheme);

  const soundOn = window.SoundEngine ? window.SoundEngine.isEnabled() : false;
  soundToggleBtn.textContent = `SOUND: ${soundOn ? "ON" : "OFF"}`;
}

function buildBoardDom() {
  colHeadersEl.innerHTML = "";
  colMarkersEl.innerHTML = "";
  rowLabelsEl.innerHTML = "";
  boardEl.innerHTML = "";

  for (let col = 1; col <= COLS; col++) {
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

    const header = document.createElement("div");
    header.className = "col-header";
    header.textContent = String(col);
    header.dataset.col = String(col);
    header.addEventListener("mouseenter", () => setHoveredCol(col));
    header.addEventListener("mouseleave", () => setHoveredCol(null));
    header.addEventListener("click", () => handleColumnClick(col));
    colHeadersEl.appendChild(header);
  }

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

function getDropRowFromGrid(grid, col1Indexed) {
  const c0 = col1Indexed - 1;
  if (c0 < 0 || c0 >= COLS) return null;
  for (let r = 0; r < ROWS; r++) {
    if (grid[r][c0] === 0) return r;
  }
  return null;
}

function simulateBoard(moveString) {
  const grid = Array.from({ length: ROWS }, () => Array(COLS).fill(0));
  let lastDrop = null;
  let currentPlayer = 1;
  for (let i = 0; i < moveString.length; i++) {
    const col = Number(moveString[i]);
    const r = getDropRowFromGrid(grid, col);
    if (r === null) break;
    grid[r][col - 1] = currentPlayer;
    lastDrop = { row: r, col };
    currentPlayer = currentPlayer === 1 ? 2 : 1;
  }
  return { grid, lastDrop, currentPlayer };
}

function canUserInteract() {
  return (
    state.mode === "play" &&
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
      ? getDropRowFromGrid(state.board.grid, hoverCol)
      : null;

  colMarkersEl.querySelectorAll(".col-marker").forEach((marker) => {
    const col = Number(marker.dataset.col);
    const preview = marker.querySelector(".preview-disc");
    preview.className = `preview-disc p${state.userPlayer}`;
    marker.classList.toggle("hovered", col === hoverCol && landingRow !== null);
  });

  boardEl.querySelectorAll(".cell.landing-preview").forEach((cell) => {
    cell.classList.remove("landing-preview");
  });
  if (landingRow !== null && hoverCol !== null) {
    const targetCell = getCellElement(landingRow, hoverCol);
    if (targetCell) targetCell.classList.add("landing-preview");
  }
}

function clearBoardCells() {
  boardEl.querySelectorAll(".cell").forEach((cell) => {
    cell.classList.remove(
      "last-move",
      "winning-cell",
      "cell--ripple",
      "hint-danger",
      "hint-block",
      "hint-win",
      "hint-fork",
      "hint-target",
      "hint-line"
    );
    cell.innerHTML = "";
  });
  colMarkersEl.querySelectorAll(".col-marker").forEach((marker) => {
    marker.classList.remove("suggested");
  });
}

function triggerRipple(row, col1Indexed) {
  const cell = getCellElement(row, col1Indexed);
  if (!cell) return;
  cell.classList.remove("cell--ripple");
  // Force reflow so rapid consecutive drops replay cleanly
  void cell.offsetWidth;
  cell.classList.add("cell--ripple");
  cell.addEventListener(
    "animationend",
    () => {
      cell.classList.remove("cell--ripple");
    },
    { once: true }
  );
}

function renderDiscsFromGrid(grid, lastDrop, animateLast) {
  for (let r = 0; r < ROWS; r++) {
    for (let c0 = 0; c0 < COLS; c0++) {
      const val = grid[r][c0];
      if (val !== 1 && val !== 2) continue;
      const col = c0 + 1;
      const cell = getCellElement(r, col);
      if (!cell) continue;

      const disc = document.createElement("div");
      disc.className = `disc p${val}`;
      if (animateLast && lastDrop && lastDrop.row === r && lastDrop.col === col) {
        disc.classList.add("drop-anim");
      }
      cell.appendChild(disc);
      if (lastDrop && lastDrop.row === r && lastDrop.col === col) {
        cell.classList.add("last-move");
      }
    }
  }
}

function renderBoard(animateLast = false) {
  if (state.mode === "review") {
    renderReviewBoard(animateLast);
    return;
  }

  boardEl.classList.toggle("locked", state.locked || !!state.intervention);
  clearBoardCells();

  if (state.intervention && state.liveRefutationActive) {
    const seq = [
      state.intervention.attemptedCol,
      ...(state.intervention.evaluation.refutation_line || []),
    ];
    const shown = seq.slice(0, state.liveRefutationMovesShown);
    const simStr = state.intervention.moveHistory + shown.join("");
    const { grid, lastDrop } = simulateBoard(simStr);
    renderDiscsFromGrid(grid, lastDrop, animateLast);
    renderStatus();
    renderHoverPreview();
    return;
  }

  renderDiscsFromGrid(state.board.grid, state.lastDrop, animateLast);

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

  for (const [wr, wc] of state.board.winning_cells) {
    const winCell = getCellElement(wr, wc);
    if (winCell) winCell.classList.add("winning-cell");
  }

  const suggestedCols = new Set();
  if (state.intervention && state.intervention.tier >= 2) {
    const hint = state.intervention.evaluation.hints[state.intervention.tier - 1];
    if (hint) {
      for (const hc of hint.highlight_cells || []) {
        const hcCell = getCellElement(hc.row, hc.col);
        if (hcCell) hcCell.classList.add(`hint-${hc.kind}`);
      }
      for (const line of hint.highlight_lines || []) {
        for (const [lr, lc] of line) {
          const lineCell = getCellElement(lr, lc);
          if (lineCell) lineCell.classList.add("hint-line");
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
    marker.classList.toggle("suggested", suggestedCols.has(Number(marker.dataset.col)));
  });

  if (animateLast && state.lastDrop) {
    triggerRipple(state.lastDrop.row, state.lastDrop.col);
  }

  renderStatus();
  renderHoverPreview();
}

function renderReviewBoard(animateLast = false) {
  boardEl.classList.remove("locked");
  clearBoardCells();
  renderHoverPreview();

  const rv = state.review;
  const activeTp =
    rv.activeTurningPointIdx !== null && rv.analysis
      ? rv.analysis.turning_points[rv.activeTurningPointIdx]
      : null;

  let moveStr = rv.moveHistory.slice(0, rv.ply);
  if (activeTp) {
    const refMoves = [activeTp.played_col, ...(activeTp.refutation_line || [])];
    const shown = rv.refutationActive ? refMoves.slice(0, rv.refutationMovesShown) : [];
    moveStr = activeTp.move_history_before + shown.join("");
  }

  const { grid, lastDrop, currentPlayer } = simulateBoard(moveStr);
  renderDiscsFromGrid(grid, lastDrop, animateLast);

  if (activeTp && !rv.refutationActive) {
    const dropR = getDropRowFromGrid(grid, activeTp.played_col);
    if (dropR !== null) {
      const ghostCell = getCellElement(dropR, activeTp.played_col);
      if (ghostCell && ghostCell.children.length === 0) {
        const ghost = document.createElement("div");
        ghost.className = `disc p${currentPlayer} ghost`;
        ghostCell.appendChild(ghost);
      }
    }
    for (const hc of activeTp.highlight_cells || []) {
      const c = getCellElement(hc.row, hc.col);
      if (c) c.classList.add(`hint-${hc.kind}`);
    }
    for (const line of activeTp.highlight_lines || []) {
      for (const [lr, lc] of line) {
        const c = getCellElement(lr, lc);
        if (c) c.classList.add("hint-line");
      }
    }
    const bestSet = new Set(activeTp.best_moves || []);
    colMarkersEl.querySelectorAll(".col-marker").forEach((marker) => {
      marker.classList.toggle("suggested", bestSet.has(Number(marker.dataset.col)));
    });
  } else if (rv.analysis && !activeTp && rv.ply === rv.moveHistory.length) {
    for (const [wr, wc] of rv.analysis.final_winning_cells || []) {
      const c = getCellElement(wr, wc);
      if (c) c.classList.add("winning-cell");
    }
  }

  renderScrubber();
}

function renderStatus() {
  const b = state.board;
  moveCountEl.textContent = `Move ${b.move_history.length}`;
  undoBtn.disabled = state.locked || b.move_history.length === 0;

  statusDiscEl.className = "mini-disc";
  if (b.is_terminal) {
    gameOverActionsEl.classList.remove("hidden");
    if (b.winner === "draw") {
      statusDiscEl.classList.add("draw");
      statusTextEl.textContent = "Draw";
    } else if (b.winner === state.userPlayer) {
      statusDiscEl.classList.add(`p${b.winner}`);
      statusTextEl.textContent = `${playerName(b.winner)} (You) win`;
    } else {
      statusDiscEl.classList.add(`p${b.winner}`);
      statusTextEl.textContent = `${playerName(b.winner)} (Bot) wins`;
    }
    if (!state.winSoundPlayed && (b.winner === 1 || b.winner === 2) && window.SoundEngine) {
      state.winSoundPlayed = true;
      window.SoundEngine.playWinCadence();
    }
    maybeFinalizeCompletedGame();
    return;
  }

  gameOverActionsEl.classList.add("hidden");
  if (state.intervention) {
    statusDiscEl.classList.add(`p${state.userPlayer}`);
    statusTextEl.textContent = "Coach paused move";
    return;
  }

  statusDiscEl.classList.add(`p${b.current_player}`);
  if (b.current_player === state.userPlayer) {
    statusTextEl.textContent = `${playerName(state.userPlayer)} (You) to move`;
  } else {
    statusTextEl.textContent = `${playerName(b.current_player)} (Bot) thinking...`;
  }
}

function renderScrubber() {
  const rv = state.review;
  const hasGame = Boolean(rv.analysis);
  reviewScrubberEl.classList.toggle("hidden", state.mode !== "review" || !hasGame);
  if (!hasGame) return;

  const total = rv.moveHistory.length;
  scrubStartBtn.disabled = rv.ply <= 0;
  scrubPrevBtn.disabled = rv.ply <= 0;
  scrubNextBtn.disabled = rv.ply >= total;
  scrubEndBtn.disabled = rv.ply >= total;

  if (rv.ply === 0) {
    scrubberReadoutEl.textContent = `Start position (0 / ${total})`;
    scrubberQualityStampEl.classList.add("hidden");
  } else {
    const entry = rv.analysis.eval_timeline[rv.ply - 1];
    scrubberReadoutEl.textContent = `Move ${entry.ply} / ${total} | ${playerName(entry.player)} played Column ${entry.col}`;
    scrubberQualityStampEl.textContent = calmQualityLabel(entry.quality);
    scrubberQualityStampEl.className = "stamp";
  }
}

function renderEvalChart() {
  const rv = state.review;
  if (!rv.analysis || !rv.analysis.eval_timeline.length) {
    evalChartBlockEl.classList.add("hidden");
    return;
  }

  const timeline = rv.analysis.eval_timeline;
  const width = 380;
  const height = 128;
  const padL = 30;
  const padR = 12;
  const padT = 12;
  const padB = 16;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const midY = padT + plotH / 2;

  const clamp = (v) => Math.max(-20, Math.min(20, v));
  const xFor = (idx) =>
    timeline.length === 1 ? padL + plotW / 2 : padL + (idx / (timeline.length - 1)) * plotW;
  const yFor = (score) => padT + ((20 - clamp(score)) / 40) * plotH;

  const pts = timeline.map((e, i) => `${xFor(i).toFixed(1)},${yFor(e.p1_score).toFixed(1)}`).join(" ");

  let svg = "";
  svg += `<rect x="${padL}" y="${padT}" width="${plotW}" height="${plotH / 2}" fill="var(--chart-pos)"/>`;
  svg += `<rect x="${padL}" y="${midY}" width="${plotW}" height="${plotH / 2}" fill="var(--chart-neg)"/>`;
  svg += `<line x1="${padL}" y1="${midY}" x2="${width - padR}" y2="${midY}" stroke="var(--ink-muted)" stroke-dasharray="4 3" stroke-width="1"/>`;
  svg += `<text x="3" y="${padT + 8}" fill="var(--ink-muted)" font-size="8" font-family="monospace">+20</text>`;
  svg += `<text x="14" y="${midY + 3}" fill="var(--ink-muted)" font-size="8" font-family="monospace">0</text>`;
  svg += `<text x="3" y="${height - padB}" fill="var(--ink-muted)" font-size="8" font-family="monospace">-20</text>`;
  svg += `<text x="${padL + 4}" y="${padT + 9}" fill="var(--ink-muted)" font-size="7.5" font-family="monospace">BLACK ADV</text>`;
  svg += `<text x="${padL + 4}" y="${height - padB - 3}" fill="var(--ink-muted)" font-size="7.5" font-family="monospace">WHITE ADV</text>`;
  svg += `<polyline fill="none" stroke="var(--ink)" stroke-width="1.6" points="${pts}"/>`;

  timeline.forEach((e, i) => {
    const cx = xFor(i);
    const cy = yFor(e.p1_score);
    const active = rv.ply === e.ply;
    const title = `<title>Ply ${e.ply}: Col ${e.col} (${e.quality}, P1 ${e.p1_score >= 0 ? "+" : ""}${e.p1_score})</title>`;

    if (active) {
      svg += `<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="8" fill="none" stroke="var(--ink)" stroke-width="1.5"/>`;
    }
    if (e.quality === "blunder") {
      svg += `<rect class="eval-node" data-ply="${e.ply}" x="${(cx - 3.6).toFixed(1)}" y="${(cy - 3.6).toFixed(1)}" width="7.2" height="7.2" fill="var(--ink)">${title}</rect>`;
    } else if (e.quality === "mistake" || e.quality === "inaccuracy") {
      svg += `<circle class="eval-node" data-ply="${e.ply}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="4" fill="var(--bg)" stroke="var(--ink)" stroke-width="1.6">${title}</circle>`;
    } else {
      svg += `<circle class="eval-node" data-ply="${e.ply}" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="2.8" fill="var(--ink)">${title}</circle>`;
    }
  });

  evalChartEl.innerHTML = svg;
  evalChartEl.querySelectorAll(".eval-node").forEach((node) => {
    node.addEventListener("click", () => {
      jumpToReviewPly(Number(node.getAttribute("data-ply")));
    });
  });

  evalChartBlockEl.classList.remove("hidden");
}

function renderReviewSummary() {
  const rv = state.review;
  const has = Boolean(rv.analysis);
  reviewEmptyStateEl.classList.toggle("hidden", has);
  reviewSummaryBlockEl.classList.toggle("hidden", !has);
  if (!has) return;

  reviewAccuracyEl.textContent = `${rv.analysis.accuracy_pct}%`;
  reviewQualityCountsEl.innerHTML = "";
  const counts = rv.analysis.quality_counts || {};
  const strongCount = (counts.best || 0) + (counts.good || 0);
  const keyCount = (counts.blunder || 0) + (counts.mistake || 0);
  const noteCount = counts.inaccuracy || 0;
  const labels = [
    ["STRONG", strongCount],
    ["KEY", keyCount],
    ["NOTES", noteCount],
    ["MOVES", rv.moveHistory.length],
  ];
  for (const [shortLabel, val] of labels) {
    const div = document.createElement("div");
    div.textContent = `${shortLabel}: ${val}`;
    reviewQualityCountsEl.appendChild(div);
  }

  const ai = rv.analysis.ai_summary;
  if (ai) {
    debriefHeadlineEl.textContent = ai.headline;
    debriefSummaryEl.textContent = ai.summary;
    if (ai.next_game_drill) {
      debriefDrillEl.textContent = `Next drill: ${ai.next_game_drill}`;
      debriefDrillEl.classList.remove("hidden");
    } else {
      debriefDrillEl.classList.add("hidden");
    }
    if (ai.source === "llm") {
      reviewDebriefSourceEl.textContent = `AI / ${(ai.latency_ms / 1000).toFixed(1)}S`;
    } else {
      reviewDebriefSourceEl.textContent = "INSTANT FALLBACK";
      reviewDebriefSourceEl.title = ai.fallback_reason || "";
    }
  } else {
    debriefHeadlineEl.textContent = "Post-Game Coaching Focus";
    debriefSummaryEl.textContent = rv.analysis.focus_recommendation;
    debriefDrillEl.classList.add("hidden");
    reviewDebriefSourceEl.textContent = "INSTANT COACH";
  }
}

function renderTurningPoints() {
  const rv = state.review;
  turningPointsListEl.innerHTML = "";
  if (!rv.analysis) {
    turningPointsBlockEl.classList.add("hidden");
    return;
  }

  if (!rv.analysis.turning_points || rv.analysis.turning_points.length === 0) {
    const p = document.createElement("p");
    p.className = "list-empty";
    p.textContent = "No mistakes or blunders found in this game.";
    turningPointsListEl.appendChild(p);
    turningPointsBlockEl.classList.remove("hidden");
    return;
  }

  rv.analysis.turning_points.forEach((tp, idx) => {
    const card = document.createElement("div");
    card.className = `tp-card${rv.activeTurningPointIdx === idx ? " active" : ""}`;

    const top = document.createElement("div");
    top.className = "tp-top";
    const title = document.createElement("span");
    title.className = "tp-title";
    title.textContent = `Move ${tp.ply}: ${CONCEPT_LABELS[tp.primary_concept] || tp.primary_concept}`;
    const badge = document.createElement("span");
    badge.className = "stamp";
    badge.textContent = calmQualityLabel(tp.quality);
    top.appendChild(title);
    top.appendChild(badge);

    const meta = document.createElement("div");
    meta.className = "tp-meta mono";
    const bestCols = (tp.best_moves || []).map((c) => `Col ${c}`).join("/");
    meta.textContent = `Played Col ${tp.played_col} -> Better: ${bestCols}`;

    const expl = document.createElement("p");
    expl.className = "tp-expl";
    expl.textContent = tp.refutation_narrative || tp.explanation;

    card.appendChild(top);
    card.appendChild(meta);
    card.appendChild(expl);

    if (rv.activeTurningPointIdx === idx && tp.refutation_line && tp.refutation_line.length > 0) {
      const actions = document.createElement("div");
      actions.className = "tp-actions";

      const playRefBtn = document.createElement("button");
      playRefBtn.type = "button";
      playRefBtn.className = "btn btn-primary btn-xs";
      playRefBtn.textContent = "Show Refutation";
      playRefBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        playRefutationAnimation(idx);
      });

      const resetTpBtn = document.createElement("button");
      resetTpBtn.type = "button";
      resetTpBtn.className = "btn btn-secondary btn-xs";
      resetTpBtn.textContent = "Reset";
      resetTpBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        selectTurningPoint(idx);
      });

      actions.appendChild(playRefBtn);
      actions.appendChild(resetTpBtn);
      card.appendChild(actions);
    }

    card.addEventListener("click", () => selectTurningPoint(idx));
    turningPointsListEl.appendChild(card);
  });

  turningPointsBlockEl.classList.remove("hidden");
}

function renderMoveScoreStrip() {
  if (!scoreStripContentEl) return;
  if (state.coachingMode === "postgame") {
    scoreStripContentEl.className = "score-strip-content mono muted-xs";
    scoreStripContentEl.textContent = "Scores hidden in Post-Game Only mode.";
    return;
  }

  if (state.intervention && state.intervention.evaluation && state.intervention.evaluation.score_summary) {
    const ss = state.intervention.evaluation.score_summary;
    const att = ss.played || {};
    const best = ss.best || {};
    const attOutcome = att.outcome === "win" ? "Winning position" : att.outcome === "draw" ? "Drawn position" : "Losing position";
    const bestOutcome = best.outcome === "win" ? "Winning position" : best.outcome === "draw" ? "Drawn position" : "Losing position";
    scoreStripContentEl.className = "score-strip-content mono";
    scoreStripContentEl.innerHTML =
      `<div class="score-compare-grid">` +
      `<div class="score-compare-cell"><div class="score-compare-head">ATTEMPTED (COL ${ss.played_col}): ${att.formatted}</div><div class="score-compare-sub">${attOutcome}</div></div>` +
      `<div class="score-compare-cell"><div class="score-compare-head">BEST POSSIBLE: ${best.formatted}</div><div class="score-compare-sub">${bestOutcome}</div></div>` +
      `</div>`;
    return;
  }

  if (state.lastScoreSummary) {
    const ss = state.lastScoreSummary;
    const p = ss.played || {};
    scoreStripContentEl.className = "score-strip-content mono";
    scoreStripContentEl.innerHTML =
      `<div>LAST MOVE: COL ${ss.played_col} | SCORE ${p.formatted}</div>` +
      `<div class="muted-xs">${p.plain_label || ""}</div>`;
    return;
  }

  scoreStripContentEl.className = "score-strip-content mono muted-xs";
  scoreStripContentEl.textContent = "Make a move to see the exact solver score.";
}

function cancelLiveRefutation() {
  for (const id of state.liveRefutationTimers) {
    clearTimeout(id);
  }
  state.liveRefutationTimers = [];
  state.liveRefutationActive = false;
  state.liveRefutationMovesShown = 0;
  if (btnPreviewRefutation) {
    btnPreviewRefutation.textContent = "Preview Refutation";
  }
}

function playLiveRefutationPreview() {
  if (!state.intervention) return;
  const line = state.intervention.evaluation.refutation_line || [];
  if (!line.length) return;
  if (state.liveRefutationActive) {
    cancelLiveRefutation();
    renderBoard(false);
    return;
  }

  cancelLiveRefutation();
  state.liveRefutationActive = true;
  state.liveRefutationMovesShown = 0;
  if (btnPreviewRefutation) {
    btnPreviewRefutation.textContent = "Reset Position";
  }

  const sequence = [state.intervention.attemptedCol, ...line];
  sequence.forEach((_, stepIdx) => {
    const timerId = setTimeout(() => {
      state.liveRefutationMovesShown = stepIdx + 1;
      if (window.SoundEngine) window.SoundEngine.playScrubTick();
      renderBoard(true);
    }, stepIdx * REFUTATION_STEP_MS);
    state.liveRefutationTimers.push(timerId);
  });
}

function getCurrentMoveNumber() {
  return state.board && typeof state.board.move_history === "string"
    ? state.board.move_history.length
    : 0;
}

function formatQaMoveLabel(moveNum) {
  return moveNum === 0 ? "START" : `MOVE ${moveNum}`;
}

function renderQaSection() {
  if (state.intervention) {
    qaQuick1Btn.textContent = `Why does Col ${state.intervention.attemptedCol} fail?`;
    qaQuick1Btn.classList.remove("hidden");
    if (state.intervention.tier >= 3) {
      qaQuick2Btn.textContent = "Compare top columns";
      qaQuick2Btn.classList.remove("hidden");
    } else {
      qaQuick2Btn.classList.add("hidden");
    }
  } else {
    qaQuick1Btn.textContent = "Compare top columns";
    qaQuick1Btn.classList.remove("hidden");
    qaQuick2Btn.classList.add("hidden");
  }

  askCoachBtn.disabled = state.qaLoading;
  if (!qaThreadBoxEl || !qaThreadListEl) return;

  const currentMove = getCurrentMoveNumber();
  const isArchived = state.viewingArchivedQaMove !== null;
  const displayMove = isArchived ? state.viewingArchivedQaMove : currentMove;
  const displayEntries = state.qaThreadsByMove[displayMove] || [];

  // Render clickable per-move Q&A log boxes
  if (qaHistoryBarEl && qaHistoryChipsEl) {
    const savedMoves = Object.keys(state.qaThreadsByMove)
      .map(Number)
      .filter((m) => Array.isArray(state.qaThreadsByMove[m]) && state.qaThreadsByMove[m].length > 0)
      .sort((a, b) => a - b);

    if (savedMoves.length === 0) {
      qaHistoryBarEl.classList.add("hidden");
      qaHistoryChipsEl.innerHTML = "";
    } else {
      qaHistoryChipsEl.innerHTML = "";
      for (const moveNum of savedMoves) {
        const btn = document.createElement("button");
        btn.type = "button";
        const isActive = moveNum === displayMove && (isArchived || displayEntries.length > 0);
        btn.className = `qa-history-btn${isActive ? " active" : ""}`;
        btn.textContent = formatQaMoveLabel(moveNum);
        btn.setAttribute("aria-pressed", String(isActive));
        btn.addEventListener("click", () => {
          if (state.viewingArchivedQaMove === moveNum) {
            state.viewingArchivedQaMove = null;
          } else if (moveNum === currentMove && state.viewingArchivedQaMove === null) {
            state.viewingArchivedQaMove = null;
          } else {
            state.viewingArchivedQaMove = moveNum;
          }
          renderQaSection();
        });
        qaHistoryChipsEl.appendChild(btn);
      }

      if (isArchived) {
        const backBtn = document.createElement("button");
        backBtn.type = "button";
        backBtn.className = "qa-history-btn qa-history-btn--current";
        backBtn.textContent = "CURRENT";
        backBtn.addEventListener("click", () => {
          state.viewingArchivedQaMove = null;
          renderQaSection();
        });
        qaHistoryChipsEl.appendChild(backBtn);
      }

      qaHistoryBarEl.classList.remove("hidden");
    }
  }

  const showLoading = !isArchived && state.qaLoading;
  const hasEntries = displayEntries.length > 0 || showLoading;
  if (!hasEntries) {
    qaThreadBoxEl.classList.add("hidden");
    qaThreadListEl.innerHTML = "";
    return;
  }

  if (qaThreadTitleEl) {
    qaThreadTitleEl.textContent = isArchived
      ? `ARCHIVED Q&A / ${formatQaMoveLabel(displayMove)}`
      : "COACH THREAD";
  }
  if (qaDismissBtn) {
    qaDismissBtn.textContent = isArchived ? "CLOSE" : "CLEAR";
    qaDismissBtn.setAttribute("aria-label", isArchived ? "Close archived thread" : "Clear thread");
  }

  qaThreadListEl.innerHTML = "";
  for (const entry of displayEntries) {
    const turn = document.createElement("div");
    turn.className = "qa-turn";
    const head = document.createElement("div");
    head.className = "qa-turn-head";
    const roleEl = document.createElement("span");
    roleEl.className = `qa-turn-role mono${entry.role === "assistant" ? " coach" : ""}`;
    roleEl.textContent = entry.role === "user" ? "YOU" : "COACH";
    head.appendChild(roleEl);
    if (entry.meta) {
      const metaEl = document.createElement("span");
      metaEl.className = "mono muted-xs";
      metaEl.textContent = entry.meta;
      head.appendChild(metaEl);
    }
    const body = document.createElement("p");
    body.className = "qa-turn-body";
    body.textContent = entry.content;
    turn.appendChild(head);
    turn.appendChild(body);
    qaThreadListEl.appendChild(turn);
  }

  if (showLoading) {
    const turn = document.createElement("div");
    turn.className = "qa-turn";
    const head = document.createElement("div");
    head.className = "qa-turn-head";
    const roleEl = document.createElement("span");
    roleEl.className = "qa-turn-role mono coach";
    roleEl.textContent = "COACH";
    const metaEl = document.createElement("span");
    metaEl.className = "mono muted-xs";
    metaEl.textContent = "THINKING...";
    head.appendChild(roleEl);
    head.appendChild(metaEl);
    const body = document.createElement("p");
    body.className = "qa-turn-body loading";
    body.textContent = "Checking the board...";
    turn.appendChild(head);
    turn.appendChild(body);
    qaThreadListEl.appendChild(turn);
  }

  qaThreadBoxEl.classList.remove("hidden");
  const scrollArea = qaThreadBoxEl.closest(".coach-scroll-area");
  if (scrollArea) {
    scrollArea.scrollTop = scrollArea.scrollHeight;
  }
}

async function askCoachQuestion(questionText) {
  const cleaned = (questionText || "").trim();
  if (!cleaned) return;
  if (state.qaAbortController) state.qaAbortController.abort();
  const controller = new AbortController();
  state.qaAbortController = controller;

  state.viewingArchivedQaMove = null;
  const targetMove = getCurrentMoveNumber();
  const existing = state.qaThreadsByMove[targetMove] || [];
  const historyToSend = existing.slice(-8).map((e) => ({
    role: e.role,
    content: e.content,
  }));

  const nextThread = existing.concat([{ role: "user", content: cleaned, meta: "" }]);
  state.qaThreadsByMove[targetMove] = nextThread.slice(-12);

  askCoachInput.value = "";
  state.qaLoading = true;
  renderQaSection();
  renderModelIndicator(true);

  const revealSolution = !(state.intervention && state.intervention.tier < 3);
  const moveHistory = state.intervention
    ? state.intervention.moveHistory
    : state.board.move_history;
  const attemptedCol = state.intervention ? state.intervention.attemptedCol : null;
  const recentCoachNote =
    state.intervention && state.intervention.evaluation
      ? state.intervention.evaluation.hints[state.intervention.tier - 1].message
      : state.lastBigPictureNote || state.lastPraise || null;

  try {
    const res = await apiPost(
      "/api/ask-coach",
      {
        move_history: moveHistory,
        question: cleaned,
        attempted_col: attemptedCol,
        reveal_solution: revealSolution,
        conversation_history: historyToSend,
        recent_coach_note: recentCoachNote,
      },
      controller.signal
    );
    if (controller.signal.aborted) return;
    state.qaAbortController = null;
    state.qaLoading = false;
    const meta =
      res.source === "llm"
        ? `AI / ${(res.latency_ms / 1000).toFixed(1)}S`
        : "INSTANT COACH";
    const cur = state.qaThreadsByMove[targetMove] || [];
    state.qaThreadsByMove[targetMove] = cur
      .concat([{ role: "assistant", content: res.answer, meta }])
      .slice(-12);
    renderModelIndicator(false);
    renderQaSection();
  } catch (err) {
    if (err.name === "AbortError") return;
    state.qaAbortController = null;
    state.qaLoading = false;
    const cur = state.qaThreadsByMove[targetMove] || [];
    state.qaThreadsByMove[targetMove] = cur
      .concat([
        {
          role: "assistant",
          content: err.message || "Unable to answer that question right now.",
          meta: "INSTANT COACH",
        },
      ])
      .slice(-12);
    renderModelIndicator(false);
    renderQaSection();
  }
}

function renderCoachPane() {
  renderMoveScoreStrip();
  renderQaSection();
  if (!state.intervention) {
    coachCardEl.classList.add("hidden");
    coachIdleStateEl.classList.remove("hidden");
    if (state.coachingMode === "postgame") {
      coachIdleTextEl.textContent =
        "Post-Game Only mode active. Live pauses are muted and finished games auto-save to the Archive for review.";
    } else {
      coachIdleTextEl.textContent =
        "Play a move. Quiet opening and midgame moves flow uninterrupted with notes below; short forced tactics pause here.";
    }
    const noteText =
      state.coachingMode === "live"
        ? state.lastBigPictureNote || state.lastPraise
        : null;
    if (noteText) {
      praiseBoxEl.textContent = noteText;
      praiseBoxEl.classList.remove("hidden");
    } else {
      praiseBoxEl.classList.add("hidden");
      praiseBoxEl.textContent = "";
    }
    return;
  }

  coachIdleStateEl.classList.add("hidden");
  coachCardEl.classList.remove("hidden");

  const {
    evaluation,
    tier,
    narratingTier1,
    narratingDetails,
    source,
    model,
    latencyMs,
    fallbackReason,
    guardrailNotes,
  } = state.intervention;
  const hint = evaluation.hints[tier - 1];

  coachTierLabelEl.textContent = `TIER ${tier} / 3`;
  coachTitleEl.textContent = hint.title;

  const isWaiting = (tier === 1 && narratingTier1) || (tier >= 2 && narratingDetails);
  if (isWaiting) {
    coachMessageEl.textContent =
      tier === 1
        ? "Personalizing coaching feedback..."
        : "Loading detailed explanation...";
    coachMessageEl.classList.add("loading");
    coachSourceLineEl.classList.add("hidden");
  } else {
    coachMessageEl.classList.remove("loading");
    coachMessageEl.textContent = hint.message;
    const parts = [];
    if (source === "llm") {
      parts.push("AI COACH");
      parts.push(model.toUpperCase());
      parts.push(`${(latencyMs / 1000).toFixed(1)}S`);
    } else if (source === "fallback") {
      parts.push("INSTANT FALLBACK");
      if (fallbackReason) {
        parts.push(fallbackReason.slice(0, 60));
      }
    } else {
      parts.push("INSTANT COACH");
    }
    if (guardrailNotes && guardrailNotes.length > 0) {
      parts.push("GUARDRAIL");
      coachSourceLineEl.title = guardrailNotes.join("\n");
    } else {
      coachSourceLineEl.title = fallbackReason || "";
    }
    coachSourceLineEl.textContent = parts.join(" / ");
    coachSourceLineEl.classList.remove("hidden");
  }

  if (tier === 3 && evaluation.refutation_line && evaluation.refutation_line.length > 0) {
    const seq = evaluation.refutation_line.map((c) => `Col ${c}`).join(" -> ");
    coachRefutationEl.textContent = `Refutation: ${seq}`;
    coachRefutationWrapEl.classList.remove("hidden");
  } else {
    coachRefutationWrapEl.classList.add("hidden");
    coachRefutationEl.textContent = "";
  }

  btnTier2.disabled = tier >= 2;
  btnTier3.disabled = tier >= 3;
}

function renderHabitTracker() {
  const profile = state.profile;
  if (!profile) return;

  habitGamesPlayedEl.textContent = String(profile.games_played || 0);
  const diff = state.difficulty;
  habitRecordLabelEl.textContent = `${diff.toUpperCase()} W-L-D`;
  const rec = (profile.record_by_difficulty && profile.record_by_difficulty[diff]) || {
    wins: 0,
    losses: 0,
    draws: 0,
  };
  habitRecordValueEl.textContent = `${rec.wins}-${rec.losses}-${rec.draws}`;

  habitWeaknessListEl.innerHTML = "";
  const weaknesses = profile.top_weaknesses || [];
  if (weaknesses.length === 0) {
    const li = document.createElement("li");
    li.className = "list-empty";
    li.textContent = "No mistakes recorded yet.";
    habitWeaknessListEl.appendChild(li);
    return;
  }
  for (const w of weaknesses) {
    const li = document.createElement("li");
    const labelSpan = document.createElement("span");
    labelSpan.textContent = CONCEPT_LABELS[w.concept] || w.concept;
    const countSpan = document.createElement("span");
    countSpan.className = "mono";
    countSpan.textContent = String(w.count);
    li.appendChild(labelSpan);
    li.appendChild(countSpan);
    habitWeaknessListEl.appendChild(li);
  }
}

function formatShortDate(iso) {
  if (!iso) return "";
  try {
    const d = new Date(iso);
    return `${d.getMonth() + 1}/${d.getDate()}`;
  } catch {
    return "";
  }
}

function renderSavedGames() {
  const games = state.savedGames || [];
  archiveCountEl.textContent = String(games.length);

  // Recent Games in Play Column 4 (latest 5)
  recentGamesListEl.innerHTML = "";
  viewAllGamesBtn.classList.toggle("hidden", games.length <= 5);
  if (games.length === 0) {
    const li = document.createElement("li");
    li.className = "list-empty";
    li.textContent = "No saved games yet.";
    recentGamesListEl.appendChild(li);
  } else {
    games.slice(0, 5).forEach((g) => {
      const li = document.createElement("li");
      li.className = "recent-game-item";

      const meta = document.createElement("div");
      meta.className = "recent-game-meta";
      const title = document.createElement("div");
      title.className = "recent-game-title";
      title.textContent = g.label;
      const sub = document.createElement("div");
      sub.className = "recent-game-sub mono";
      sub.textContent = `${g.result.toUpperCase()} | ${g.move_count}M | ${formatShortDate(g.timestamp)}`;
      meta.appendChild(title);
      meta.appendChild(sub);

      const revBtn = document.createElement("button");
      revBtn.type = "button";
      revBtn.className = "btn btn-secondary btn-xs";
      revBtn.textContent = "Review";
      revBtn.addEventListener("click", () => {
        switchWorkspaceMode("review");
        runGameAnalysis(g.move_history, g.user_player);
      });

      li.appendChild(meta);
      li.appendChild(revBtn);
      recentGamesListEl.appendChild(li);
    });
  }

  // Full Archive in Review Column 3
  archiveListEl.innerHTML = "";
  if (games.length === 0) {
    const div = document.createElement("div");
    div.className = "list-empty";
    div.textContent = "No saved games yet.";
    archiveListEl.appendChild(div);
    return;
  }

  games.forEach((g) => {
    const item = document.createElement("div");
    item.className = "archive-item";

    const top = document.createElement("div");
    top.className = "archive-item-top";
    const title = document.createElement("span");
    title.className = "archive-item-title";
    title.textContent = g.label;
    const tag = document.createElement("span");
    tag.className = "stamp";
    tag.textContent = g.source.toUpperCase();
    top.appendChild(title);
    top.appendChild(tag);

    const meta = document.createElement("div");
    meta.className = "archive-item-meta mono";
    meta.textContent = `${formatShortDate(g.timestamp)} | ${g.move_count} moves | ${playerName(g.user_player)} | ${g.result.toUpperCase()}`;

    const actions = document.createElement("div");
    actions.className = "archive-item-actions";

    const revBtn = document.createElement("button");
    revBtn.type = "button";
    revBtn.className = "btn btn-primary btn-xs";
    revBtn.textContent = "Review";
    revBtn.addEventListener("click", () => runGameAnalysis(g.move_history, g.user_player));

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-secondary btn-xs";
    copyBtn.textContent = "Copy";
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(g.move_history);
        copyBtn.textContent = "Copied";
        setTimeout(() => { copyBtn.textContent = "Copy"; }, 1000);
      } catch {
        // Ignore
      }
    });

    const renameBtn = document.createElement("button");
    renameBtn.type = "button";
    renameBtn.className = "btn btn-secondary btn-xs";
    renameBtn.textContent = "Rename";
    renameBtn.addEventListener("click", async () => {
      const next = window.prompt("Rename saved game:", g.label);
      if (next === null || !next.trim()) return;
      try {
        await apiRequest(`/api/games/${g.id}`, "PATCH", { label: next.trim() });
        loadSavedGames();
      } catch (err) {
        importErrorEl.textContent = err.message;
        importErrorEl.classList.remove("hidden");
      }
    });

    const delBtn = document.createElement("button");
    delBtn.type = "button";
    delBtn.className = "btn btn-secondary btn-xs";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      if (!window.confirm(`Delete "${g.label}"?`)) return;
      try {
        await apiRequest(`/api/games/${g.id}`, "DELETE");
        loadSavedGames();
      } catch (err) {
        importErrorEl.textContent = err.message;
        importErrorEl.classList.remove("hidden");
      }
    });

    actions.appendChild(revBtn);
    actions.appendChild(copyBtn);
    actions.appendChild(renameBtn);
    actions.appendChild(delBtn);

    item.appendChild(top);
    item.appendChild(meta);
    item.appendChild(actions);
    archiveListEl.appendChild(item);
  });
}

async function apiGet(path) {
  const res = await fetch(path);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

async function apiRequest(path, method, payload = undefined, signal = undefined) {
  const opts = { method, headers: {}, signal };
  if (payload !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(payload);
  }
  const res = await fetch(path, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
  return data;
}

function apiPost(path, payload, signal = undefined) {
  return apiRequest(path, "POST", payload, signal);
}

function cancelNarration() {
  if (state.tier1AbortController) {
    state.tier1AbortController.abort();
    state.tier1AbortController = null;
  }
  if (state.detailsAbortController) {
    state.detailsAbortController.abort();
    state.detailsAbortController = null;
  }
  if (aiModelDotEl) {
    renderModelIndicator(false);
  }
}

function clearBotTimer() {
  if (state.botTimerId !== null) {
    clearTimeout(state.botTimerId);
    state.botTimerId = null;
  }
}

function cancelRefutationAnimation() {
  for (const id of state.review.refutationTimers) {
    clearTimeout(id);
  }
  state.review.refutationTimers = [];
  state.review.refutationActive = false;
  state.review.refutationMovesShown = 0;
  refutationCaptionEl.classList.add("hidden");
  refutationCaptionEl.textContent = "";
}

function jumpToReviewPly(ply) {
  if (!state.review.analysis) return;
  cancelRefutationAnimation();
  state.review.activeTurningPointIdx = null;
  const maxPly = state.review.moveHistory.length;
  const nextPly = Math.max(0, Math.min(maxPly, ply));
  if (nextPly !== state.review.ply && window.SoundEngine) {
    window.SoundEngine.playScrubTick();
  }
  state.review.ply = nextPly;
  renderEvalChart();
  renderTurningPoints();
  renderReviewBoard(true);
}

function selectTurningPoint(idx) {
  const tp = state.review.analysis && state.review.analysis.turning_points[idx];
  if (!tp) return;
  cancelRefutationAnimation();
  state.review.activeTurningPointIdx = idx;
  state.review.ply = tp.move_history_before.length;
  renderEvalChart();
  renderTurningPoints();
  renderReviewBoard(false);
}

function playRefutationAnimation(idx) {
  const tp = state.review.analysis && state.review.analysis.turning_points[idx];
  if (!tp || !tp.refutation_line || tp.refutation_line.length === 0) return;

  cancelRefutationAnimation();
  state.review.activeTurningPointIdx = idx;
  state.review.refutationActive = true;
  state.review.refutationMovesShown = 0;

  const sequence = [tp.played_col, ...tp.refutation_line];
  refutationCaptionEl.textContent = `Refutation: ${sequence.map((c) => `Col ${c}`).join(" -> ")}`;
  refutationCaptionEl.classList.remove("hidden");

  sequence.forEach((_, stepIdx) => {
    const timerId = setTimeout(() => {
      state.review.refutationMovesShown = stepIdx + 1;
      if (window.SoundEngine) {
        window.SoundEngine.playScrubTick();
      }
      renderReviewBoard(true);
    }, stepIdx * REFUTATION_STEP_MS);
    state.review.refutationTimers.push(timerId);
  });
}

function switchWorkspaceMode(targetMode) {
  if (state.mode === targetMode) return;
  cancelRefutationAnimation();
  cancelLiveRefutation();
  cancelNarration();
  state.mode = targetMode;

  const isPlay = targetMode === "play";
  workspaceEl.classList.toggle("mode-play", isPlay);
  workspaceEl.classList.toggle("mode-review", !isPlay);

  tabPlayBtn.classList.toggle("active", isPlay);
  tabPlayBtn.setAttribute("aria-selected", String(isPlay));
  tabReviewBtn.classList.toggle("active", !isPlay);
  tabReviewBtn.setAttribute("aria-selected", String(!isPlay));

  document.querySelectorAll(".play-only").forEach((el) => el.classList.toggle("hidden", !isPlay));
  document.querySelectorAll(".review-only").forEach((el) => el.classList.toggle("hidden", isPlay));
  playStatusStripEl.classList.toggle("hidden", !isPlay);
  playBoardTipEl.classList.toggle("hidden", !isPlay);
  reviewScrubberEl.classList.toggle("hidden", isPlay || !state.review.analysis);

  renderBoard(false);
  if (!isPlay) {
    renderReviewSummary();
    renderEvalChart();
    renderTurningPoints();
    renderSavedGames();
  }
}

function renderModelIndicator(isBusy = false) {
  const s = state.llmStatus || {};
  const modelName = s.model || "instant";
  aiModelDotEl.classList.remove("hollow", "status-dot--busy");

  if (!s.enabled) {
    aiModelDotEl.classList.add("hollow");
    aiModelIdEl.textContent = "INSTANT COACH";
    aiModelStateEl.textContent = "PAUSED";
    aiModelStatusEl.title = s.detail || "AI narration disabled";
    return;
  }

  if (!s.reachable) {
    aiModelDotEl.classList.add("hollow");
    aiModelIdEl.textContent = modelName;
    aiModelStateEl.textContent = "OFFLINE";
    aiModelStatusEl.title = s.detail || "Model endpoint unreachable";
    return;
  }

  if (!state.aiCoachEnabled) {
    aiModelDotEl.classList.add("hollow");
    aiModelIdEl.textContent = modelName;
    aiModelStateEl.textContent = "PAUSED";
    aiModelStatusEl.title = `Provider: ${s.provider} | Status: paused by toggle`;
    return;
  }

  if (isBusy) {
    aiModelDotEl.classList.add("status-dot--busy");
    aiModelIdEl.textContent = modelName;
    aiModelStateEl.textContent = "ACTIVE";
  } else {
    aiModelIdEl.textContent = modelName;
    aiModelStateEl.textContent = "READY";
  }
  aiModelStatusEl.title = `Provider: ${s.provider} | Status: connected`;
}

async function loadLlmStatus() {
  try {
    const status = await apiGet("/api/llm/status");
    state.llmStatus = status;
    if (status.enabled && status.reachable) {
      state.aiCoachEnabled = true;
      aiCoachToggle.checked = true;
    } else {
      state.aiCoachEnabled = false;
      aiCoachToggle.checked = false;
    }
  } catch {
    state.llmStatus = {
      enabled: true,
      reachable: false,
      provider: "llm",
      model: "unavailable",
      detail: "Failed to check /api/llm/status",
    };
    state.aiCoachEnabled = false;
    aiCoachToggle.checked = false;
  }
  renderModelIndicator(false);
}

async function loadProfile() {
  try {
    state.profile = await apiGet("/api/profile");
    renderHabitTracker();
  } catch {
    // Non-fatal
  }
}

async function loadSavedGames() {
  try {
    const data = await apiGet("/api/games");
    state.savedGames = data.games || [];
    renderSavedGames();
  } catch {
    // Non-fatal
  }
}

async function maybeFinalizeCompletedGame() {
  if (!state.board.is_terminal) return;
  let result = "draw";
  if (state.board.winner === state.userPlayer) {
    result = "win";
  } else if (state.board.winner === 1 || state.board.winner === 2) {
    result = "loss";
  }

  if (!state.gameRecorded) {
    state.gameRecorded = true;
    try {
      state.profile = await apiPost("/api/record-game", {
        difficulty: state.difficulty,
        user_player: state.userPlayer,
        result,
        blunders: state.sessionBlunders,
        mistakes: state.sessionMistakesCount,
      });
      renderHabitTracker();
    } catch {
      // Non-fatal
    }
  }

  if (!state.gameSaved && state.board.move_history.length > 0) {
    state.gameSaved = true;
    try {
      await apiPost("/api/games", {
        move_history: state.board.move_history,
        user_player: state.userPlayer,
        difficulty: state.difficulty,
        result,
        blunders: state.sessionBlunders,
        mistakes: state.sessionMistakesCount,
        source: "played",
      });
      loadSavedGames();
    } catch {
      // Non-fatal
    }
  }
}

async function runGameAnalysis(rawMoves, userPlayer) {
  importErrorEl.classList.add("hidden");
  importErrorEl.textContent = "";
  importStatusEl.classList.add("hidden");
  analyzeGameBtn.disabled = true;
  analyzeGameBtn.textContent = "Analyzing...";
  cancelRefutationAnimation();

  try {
    const analysis = await apiPost("/api/analyze-game", {
      move_history: rawMoves,
      user_player: userPlayer,
      include_ai_summary: state.aiCoachEnabled,
    });
    state.review.analysis = analysis;
    state.review.moveHistory = analysis.sanitized_move_history || rawMoves;
    state.review.userPlayer = userPlayer;
    state.review.ply = state.review.moveHistory.length;
    state.review.activeTurningPointIdx = null;

    importMovesInput.value = state.review.moveHistory;
    importSideSelect.value = String(userPlayer);

    renderReviewSummary();
    renderEvalChart();
    renderTurningPoints();
    renderReviewBoard(false);
  } catch (err) {
    importErrorEl.textContent = err.message || "Could not analyze move string.";
    importErrorEl.classList.remove("hidden");
  } finally {
    analyzeGameBtn.disabled = false;
    analyzeGameBtn.textContent = "Analyze";
  }
}

async function saveImportedGame() {
  importErrorEl.classList.add("hidden");
  importStatusEl.classList.add("hidden");
  const rawMoves = importMovesInput.value;
  const userPlayer = Number(importSideSelect.value);
  const label = importLabelInput.value.trim() || null;

  try {
    const saved = await apiPost("/api/games", {
      move_history: rawMoves,
      user_player: userPlayer,
      difficulty: "external",
      source: "imported",
      label,
    });
    importLabelInput.value = "";
    importMovesInput.value = saved.move_history;
    importStatusEl.textContent = `Saved "${saved.label}".`;
    importStatusEl.classList.remove("hidden");
    loadSavedGames();
  } catch (err) {
    importErrorEl.textContent = err.message || "Could not save game.";
    importErrorEl.classList.remove("hidden");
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
      const botPlayer = state.board.current_player;
      const data = await apiPost("/api/bot-move", {
        move_history: state.board.move_history,
        difficulty: state.difficulty,
      });
      state.board = data.board;
      state.lastDrop = { row: data.drop_row, col: data.bot_col };
      state.viewingArchivedQaMove = null;
      state.locked = false;
      if (window.SoundEngine) {
        window.SoundEngine.playPlaceDisc(botPlayer);
      }
      renderCoachPane();
      renderBoard(true);
    } catch (err) {
      state.locked = false;
      statusTextEl.textContent = `Error: ${err.message}`;
      renderBoard(false);
    }
  }, BOT_DELAY_MS);
}

async function ensureDetailsLoaded() {
  const iv = state.intervention;
  if (!iv || iv.detailsLoaded || iv.narratingDetails || !state.aiCoachEnabled) return;
  if (iv.source !== "llm") return;

  const cacheKey = `${iv.moveHistory}:${iv.attemptedCol}`;
  const cached = state.turnNarrationCache.get(cacheKey);
  if (cached && cached.details) {
    iv.evaluation.hints[1].message = cached.details.tier2Message;
    iv.evaluation.hints[2].message = cached.details.tier3Message;
    iv.detailsLoaded = true;
    iv.narratingDetails = false;
    renderCoachPane();
    return;
  }

  iv.narratingDetails = true;
  renderCoachPane();
  renderModelIndicator(true);

  if (state.detailsAbortController) state.detailsAbortController.abort();
  const controller = new AbortController();
  state.detailsAbortController = controller;

  try {
    const res = await apiPost(
      "/api/narrate-intervention",
      {
        move_history: iv.moveHistory,
        attempted_col: iv.attemptedCol,
        strictness: state.strictness,
        difficulty: state.difficulty,
        session_mistakes: iv.priorSessionMistakes,
        prior_attempts_this_turn: iv.priorAttemptsThisTurn,
        record_habit: false,
        stage: "details",
      },
      controller.signal
    );

    if (controller.signal.aborted || !state.intervention) return;
    if (
      state.intervention.moveHistory !== iv.moveHistory ||
      state.intervention.attemptedCol !== iv.attemptedCol
    ) {
      return;
    }

    state.detailsAbortController = null;
    state.intervention.narratingDetails = false;
    state.intervention.detailsLoaded = true;
    renderModelIndicator(false);

    if (res.source === "llm") {
      const t2Msg = res.hints[1].message;
      const t3Msg = res.hints[2].message;
      state.intervention.evaluation.hints[1].message = t2Msg;
      state.intervention.evaluation.hints[2].message = t3Msg;
      if (res.guardrail_notes && res.guardrail_notes.length > 0) {
        state.intervention.guardrailNotes = [
          ...state.intervention.guardrailNotes,
          ...res.guardrail_notes,
        ];
      }
      const entry = state.turnNarrationCache.get(cacheKey) || {};
      entry.details = { tier2Message: t2Msg, tier3Message: t3Msg };
      state.turnNarrationCache.set(cacheKey, entry);
    } else if (res.fallback_reason) {
      console.warn("AI Coach details fallback:", res.fallback_reason, res);
    }
    renderCoachPane();
  } catch (err) {
    if (err.name === "AbortError") return;
    state.detailsAbortController = null;
    if (!state.intervention) return;
    state.intervention.narratingDetails = false;
    state.intervention.detailsLoaded = true;
    console.warn("AI Coach details error:", err);
    renderCoachPane();
  }
}

async function requestTier1Narration(
  moveHistory,
  attemptedCol,
  isFirstTime,
  priorSessionMistakes,
  priorAttemptsThisTurn
) {
  const cacheKey = `${moveHistory}:${attemptedCol}`;
  const cached = state.turnNarrationCache.get(cacheKey);
  if (cached && cached.tier1 && state.intervention) {
    state.intervention.evaluation.hints[0].message = cached.tier1.message;
    state.intervention.narratingTier1 = false;
    state.intervention.source = cached.tier1.source;
    state.intervention.model = cached.tier1.model;
    state.intervention.latencyMs = cached.tier1.latencyMs;
    state.intervention.fallbackReason = cached.tier1.fallbackReason;
    state.intervention.guardrailNotes = cached.tier1.guardrailNotes;
    if (cached.details) {
      state.intervention.evaluation.hints[1].message = cached.details.tier2Message;
      state.intervention.evaluation.hints[2].message = cached.details.tier3Message;
      state.intervention.detailsLoaded = true;
    }
    renderCoachPane();
    renderBoard(false);
    return;
  }

  cancelNarration();
  const controller = new AbortController();
  state.tier1AbortController = controller;
  renderModelIndicator(true);

  try {
    const res = await apiPost(
      "/api/narrate-intervention",
      {
        move_history: moveHistory,
        attempted_col: attemptedCol,
        strictness: state.strictness,
        difficulty: state.difficulty,
        session_mistakes: priorSessionMistakes,
        prior_attempts_this_turn: priorAttemptsThisTurn,
        record_habit: isFirstTime,
        stage: "tier1",
      },
      controller.signal
    );

    if (controller.signal.aborted || !state.intervention) return;
    if (
      state.intervention.moveHistory !== moveHistory ||
      state.intervention.attemptedCol !== attemptedCol
    ) {
      return;
    }

    state.tier1AbortController = null;
    renderModelIndicator(false);
    const t1Msg = res.hints[0].message;
    state.intervention.evaluation.hints[0].message = t1Msg;
    state.intervention.narratingTier1 = false;
    state.intervention.source = res.source;
    state.intervention.model = res.model;
    state.intervention.latencyMs = res.latency_ms;
    state.intervention.fallbackReason = res.fallback_reason || null;
    state.intervention.guardrailNotes = res.guardrail_notes || [];

    if (res.source === "fallback") {
      console.warn("AI Coach tier1 fallback:", res.fallback_reason, res);
    } else {
      state.turnNarrationCache.set(cacheKey, {
        tier1: {
          message: t1Msg,
          source: res.source,
          model: res.model,
          latencyMs: res.latency_ms,
          fallbackReason: res.fallback_reason || null,
          guardrailNotes: res.guardrail_notes || [],
        },
        details: null,
      });
    }

    renderCoachPane();
    renderBoard(false);
    loadProfile();
  } catch (err) {
    if (err.name === "AbortError") return;
    state.tier1AbortController = null;
    if (!state.intervention) return;
    state.intervention.narratingTier1 = false;
    state.intervention.source = "fallback";
    state.intervention.fallbackReason = err.message || "Network error";
    state.intervention.guardrailNotes = [];
    console.warn("AI Coach tier1 error:", err);
    renderCoachPane();
  }
}

async function recordInstantMistake(evaluation, attemptedCol) {
  const concept = evaluation.primary_concept;
  if (!concept) return;
  try {
    state.profile = await apiPost("/api/profile/mistake", {
      concept,
      quality: evaluation.quality,
      attempted_col: attemptedCol,
      best_moves: evaluation.best_moves,
      difficulty: state.difficulty,
    });
    renderHabitTracker();
  } catch {
    // Non-fatal
  }
}

async function submitUserMove(col, forcePlay = false) {
  if (state.mode !== "play") return;
  if (state.locked) return;
  if (!forcePlay && state.intervention) return;
  if (state.board.is_terminal) return;
  if (!state.board.legal_moves.includes(col)) return;

  state.locked = true;
  state.lastPraise = null;
  renderBoard(false);

  const historyBefore = state.board.move_history;

  try {
    const data = await apiPost("/api/move", {
      move_history: historyBefore,
      col,
      coaching_mode: state.coachingMode,
      strictness: state.strictness,
      force_play: forcePlay,
    });

    if (data.status === "intervened") {
      const currentPly = historyBefore.length + 1;
      const key = `${historyBefore}:${col}`;
      const isFirstTime = !state.recordedInterventionKeys.has(key);
      const priorSessionMistakes = state.sessionMistakes.filter((m) => m.ply < currentPly);
      const priorAttemptsThisTurn = state.triedColsThisTurn.slice();

      if (isFirstTime) {
        state.recordedInterventionKeys.add(key);
        const ev = data.evaluation;
        if (ev.quality === "blunder") state.sessionBlunders += 1;
        else if (ev.quality === "mistake") state.sessionMistakesCount += 1;
        if (ev.primary_concept && !state.sessionMistakes.some((m) => m.ply === currentPly)) {
          state.sessionMistakes.push({ ply: currentPly, concept: ev.primary_concept, col });
        }
      }

      if (!state.triedColsThisTurn.includes(col)) {
        state.triedColsThisTurn.push(col);
      }

      const useAi = state.aiCoachEnabled;
      state.intervention = {
        moveHistory: historyBefore,
        attemptedCol: data.attempted_col,
        attemptedDropRow: data.attempted_drop_row,
        evaluation: data.evaluation,
        tier: 1,
        narratingTier1: useAi,
        narratingDetails: false,
        detailsLoaded: false,
        source: useAi ? null : "instant",
        model: "",
        latencyMs: 0,
        fallbackReason: null,
        guardrailNotes: [],
        priorSessionMistakes,
        priorAttemptsThisTurn,
      };
      state.board = data.board;
      state.viewingArchivedQaMove = null;
      state.locked = false;
      if (window.SoundEngine) window.SoundEngine.playPauseTap();
      renderCoachPane();
      renderBoard(false);

      if (useAi) {
        requestTier1Narration(
          historyBefore,
          col,
          isFirstTime,
          priorSessionMistakes,
          priorAttemptsThisTurn
        );
      } else if (isFirstTime) {
        recordInstantMistake(data.evaluation, col);
      }
      return;
    }

    // Committed
    cancelNarration();
    state.intervention = null;
    state.triedColsThisTurn = [];
    state.turnNarrationCache.clear();
    state.viewingArchivedQaMove = null;
    state.board = data.board;
    state.lastDrop = { row: data.drop_row, col: data.played_col };

    if (window.SoundEngine) {
      window.SoundEngine.playPlaceDisc(state.userPlayer);
    }

    if (state.coachingMode === "postgame" && data.evaluation) {
      if (data.evaluation.quality === "blunder") state.sessionBlunders += 1;
      else if (data.evaluation.quality === "mistake") state.sessionMistakesCount += 1;
    }

    state.lastPraise =
      state.coachingMode === "live" && data.evaluation ? data.evaluation.praise : null;
    state.lastBigPictureNote =
      state.coachingMode === "live"
        ? data.big_picture_note || (data.evaluation ? data.evaluation.big_picture_note : null)
        : null;
    state.lastScoreSummary = data.score_summary || (data.evaluation ? data.evaluation.score_summary : null);

    state.locked = false;
    renderCoachPane();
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
  cancelNarration();
  cancelLiveRefutation();
  clearBotTimer();
  if (state.qaAbortController) {
    state.qaAbortController.abort();
    state.qaAbortController = null;
  }
  state.qaThreadsByMove = {};
  state.viewingArchivedQaMove = null;
  state.qaLoading = false;
  state.userPlayer = Number(sideSelect.value);
  state.difficulty = difficultySelect.value;
  state.coachingMode = modeSelect.value;
  state.strictness = strictnessSelect.value;
  state.intervention = null;
  state.lastDrop = null;
  state.lastPraise = null;
  state.lastBigPictureNote = null;
  state.lastScoreSummary = null;
  state.locked = false;
  state.sessionMistakes = [];
  state.triedColsThisTurn = [];
  state.turnNarrationCache.clear();
  state.recordedInterventionKeys = new Set();
  state.sessionBlunders = 0;
  state.sessionMistakesCount = 0;
  state.gameRecorded = false;
  state.gameSaved = false;
  state.winSoundPlayed = false;
  renderCoachPane();
  renderHabitTracker();

  try {
    state.board = await apiPost("/api/board-state", { move_history: "" });
    renderBoard(false);
    if (state.userPlayer === 2 && state.mode === "play") {
      scheduleBotMove();
    }
  } catch (err) {
    statusTextEl.textContent = `Error: ${err.message}`;
  }
}

async function undoTurn() {
  if (state.locked) return;
  cancelNarration();
  cancelLiveRefutation();
  clearBotTimer();
  state.intervention = null;
  state.triedColsThisTurn = [];
  state.turnNarrationCache.clear();
  state.lastPraise = null;
  state.lastBigPictureNote = null;
  state.lastScoreSummary = null;
  state.viewingArchivedQaMove = null;
  renderCoachPane();

  let mh = state.board.move_history;
  if (mh.length === 0) return;

  if (state.board.current_player === state.userPlayer) {
    if (mh.length >= 2) mh = mh.slice(0, -2);
    else if (state.userPlayer === 1) mh = "";
  } else {
    mh = mh.slice(0, -1);
  }

  for (const k of Object.keys(state.qaThreadsByMove)) {
    if (Number(k) > mh.length) {
      delete state.qaThreadsByMove[k];
    }
  }

  state.locked = true;
  try {
    state.board = await apiPost("/api/board-state", { move_history: mh });
    state.lastDrop = null;
    state.gameRecorded = false;
    state.gameSaved = false;
    state.winSoundPlayed = false;
    state.locked = false;
    renderCoachPane();
    renderBoard(false);
  } catch (err) {
    state.locked = false;
    statusTextEl.textContent = `Error: ${err.message}`;
  }
}

// Event bindings
tabPlayBtn.addEventListener("click", () => switchWorkspaceMode("play"));
tabReviewBtn.addEventListener("click", () => switchWorkspaceMode("review"));
backToPlayBtn.addEventListener("click", () => switchWorkspaceMode("play"));
viewAllGamesBtn.addEventListener("click", () => switchWorkspaceMode("review"));

themeToggleBtn.addEventListener("click", () => {
  applyTheme(state.theme === "light" ? "dark" : "light");
});

soundToggleBtn.addEventListener("click", () => {
  if (!window.SoundEngine) return;
  const next = !window.SoundEngine.isEnabled();
  window.SoundEngine.setEnabled(next);
  soundToggleBtn.textContent = `SOUND: ${next ? "ON" : "OFF"}`;
  if (next) window.SoundEngine.playScrubTick();
});

newGameBtn.addEventListener("click", startNewGame);
undoBtn.addEventListener("click", undoTurn);

difficultySelect.addEventListener("change", () => {
  state.difficulty = difficultySelect.value;
  renderHabitTracker();
});
modeSelect.addEventListener("change", () => {
  state.coachingMode = modeSelect.value;
  renderCoachPane();
});
strictnessSelect.addEventListener("change", () => {
  state.strictness = strictnessSelect.value;
});
aiCoachToggle.addEventListener("change", () => {
  state.aiCoachEnabled = aiCoachToggle.checked;
  renderModelIndicator(false);
});
sideSelect.addEventListener("change", startNewGame);

resetStatsBtn.addEventListener("click", async () => {
  if (!window.confirm("Reset all saved habit stats and game history?")) return;
  try {
    state.profile = await apiPost("/api/profile/reset", {});
    renderHabitTracker();
  } catch {
    // Non-fatal
  }
});

if (scoreGuideBtn && scoreGuideBoxEl) {
  scoreGuideBtn.addEventListener("click", () => {
    const isHidden = scoreGuideBoxEl.classList.toggle("hidden");
    scoreGuideBtn.setAttribute("aria-expanded", String(!isHidden));
  });
}

btnTryAgain.addEventListener("click", () => {
  cancelNarration();
  cancelLiveRefutation();
  state.intervention = null;
  renderCoachPane();
  renderBoard(false);
});

btnTier2.addEventListener("click", () => {
  if (!state.intervention) return;
  cancelLiveRefutation();
  state.intervention.tier = 2;
  renderBoard(false);
  renderCoachPane();
  ensureDetailsLoaded();
});

btnTier3.addEventListener("click", () => {
  if (!state.intervention) return;
  cancelLiveRefutation();
  state.intervention.tier = 3;
  renderBoard(false);
  renderCoachPane();
  ensureDetailsLoaded();
});

btnPlayAnyway.addEventListener("click", () => {
  if (!state.intervention) return;
  cancelNarration();
  cancelLiveRefutation();
  const col = state.intervention.attemptedCol;
  state.intervention = null;
  renderCoachPane();
  submitUserMove(col, true);
});

if (btnPreviewRefutation) {
  btnPreviewRefutation.addEventListener("click", playLiveRefutationPreview);
}

if (askCoachForm) {
  askCoachForm.addEventListener("submit", (ev) => {
    ev.preventDefault();
    askCoachQuestion(askCoachInput.value);
  });
}

if (qaQuick1Btn) {
  qaQuick1Btn.addEventListener("click", () => askCoachQuestion(qaQuick1Btn.textContent));
}

if (qaQuick2Btn) {
  qaQuick2Btn.addEventListener("click", () => askCoachQuestion(qaQuick2Btn.textContent));
}

if (qaDismissBtn) {
  qaDismissBtn.addEventListener("click", () => {
    if (state.viewingArchivedQaMove !== null) {
      state.viewingArchivedQaMove = null;
      renderQaSection();
      return;
    }
    if (state.qaAbortController) {
      state.qaAbortController.abort();
      state.qaAbortController = null;
    }
    state.qaLoading = false;
    delete state.qaThreadsByMove[getCurrentMoveNumber()];
    renderQaSection();
  });
}

copyMovesBtn.addEventListener("click", async () => {
  const val = state.board.move_history;
  if (!val) return;
  try {
    await navigator.clipboard.writeText(val);
    copyMovesBtn.textContent = "Copied";
    setTimeout(() => { copyMovesBtn.textContent = "Copy Moves"; }, 1100);
  } catch {
    // Ignore
  }
});

reviewThisGameBtn.addEventListener("click", () => {
  const mh = state.board.move_history;
  if (!mh) return;
  switchWorkspaceMode("review");
  runGameAnalysis(mh, state.userPlayer);
});

analyzeGameBtn.addEventListener("click", () => {
  runGameAnalysis(importMovesInput.value, Number(importSideSelect.value));
});
saveImportBtn.addEventListener("click", saveImportedGame);

scrubStartBtn.addEventListener("click", () => jumpToReviewPly(0));
scrubPrevBtn.addEventListener("click", () => jumpToReviewPly(state.review.ply - 1));
scrubNextBtn.addEventListener("click", () => jumpToReviewPly(state.review.ply + 1));
scrubEndBtn.addEventListener("click", () => jumpToReviewPly(state.review.moveHistory.length));

document.addEventListener("keydown", (event) => {
  if (event.target.tagName === "INPUT" || event.target.tagName === "SELECT") return;
  if (state.mode === "play") {
    if (event.key >= "1" && event.key <= "7") {
      handleColumnClick(Number(event.key));
    }
  } else if (state.mode === "review" && state.review.analysis) {
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      jumpToReviewPly(state.review.ply - 1);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      jumpToReviewPly(state.review.ply + 1);
    } else if (event.key === "Home") {
      event.preventDefault();
      jumpToReviewPly(0);
    } else if (event.key === "End") {
      event.preventDefault();
      jumpToReviewPly(state.review.moveHistory.length);
    }
  }
});

initThemeAndSound();
buildBoardDom();
loadLlmStatus();
loadProfile();
loadSavedGames();
startNewGame();
