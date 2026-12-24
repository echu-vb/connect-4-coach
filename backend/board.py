"""Zero-dependency Connect 4 board representation.

Coordinate conventions:
- External column numbers are 1-indexed (``1`` through ``7``) to match
  standard Connect 4 move-history strings (e.g., ``"4435"``).
- Internally, ``grid`` is stored as ``grid[row][col]`` where:
  - ``row`` is 0-indexed from the bottom (``0`` = bottom row, ``5`` = top row).
  - ``col`` is 0-indexed from the left (``0`` = column 1, ``6`` = column 7).
- Cell values: ``0`` = empty, ``1`` = Player 1, ``2`` = Player 2.
"""

from __future__ import annotations

from typing import Union

ROWS = 6
COLS = 7
WIN_LENGTH = 4

_DIRECTIONS: tuple[tuple[int, int], ...] = (
    (0, 1),   # horizontal
    (1, 0),   # vertical
    (1, 1),   # diagonal up-right
    (1, -1),  # diagonal up-left
)

Winner = Union[None, int, str]  # None, 1, 2, or "draw"


class Board:
    """7-column by 6-row Connect 4 board with move-history tracking."""

    ROWS = ROWS
    COLS = COLS

    def __init__(self) -> None:
        self.grid: list[list[int]] = [[0 for _ in range(COLS)] for _ in range(ROWS)]
        self.move_history: str = ""
        self.current_player: int = 1
        self.is_terminal: bool = False
        self.winner: Winner = None
        self.winning_cells: list[tuple[int, int]] = []

    @classmethod
    def from_move_string(cls, moves: str) -> Board:
        """Build a board by replaying a 1-indexed move string (e.g. ``"4435"``)."""
        board = cls()
        for ch in moves:
            if ch not in "1234567":
                raise ValueError(
                    f"Invalid move character {ch!r} in move string {moves!r}; expected digits '1'-'7'."
                )
            board.play(int(ch))
        return board

    def _validate_col(self, col_1_indexed: int) -> int:
        """Validate a 1-indexed column and return its 0-indexed internal index."""
        if not isinstance(col_1_indexed, int) or isinstance(col_1_indexed, bool):
            raise ValueError(f"Column must be an int in 1..{COLS}, got {col_1_indexed!r}.")
        if not (1 <= col_1_indexed <= COLS):
            raise ValueError(f"Column must be in 1..{COLS}, got {col_1_indexed}.")
        return col_1_indexed - 1

    def get_drop_row(self, col_1_indexed: int) -> int | None:
        """Return the 0-indexed row where a disc would land, or ``None`` if full."""
        col = self._validate_col(col_1_indexed)
        for row in range(ROWS):
            if self.grid[row][col] == 0:
                return row
        return None

    def legal_moves(self) -> list[int]:
        """Return all playable 1-indexed columns (empty if the game is terminal)."""
        if self.is_terminal:
            return []
        return [col + 1 for col in range(COLS) if self.grid[ROWS - 1][col] == 0]

    def play(self, col_1_indexed: int) -> int:
        """Drop a disc for ``current_player`` in ``col_1_indexed`` and return the landing row.

        Raises:
            ValueError: If the game is already terminal, the column is out of
                range, or the column is full.
        """
        if self.is_terminal:
            raise ValueError("Cannot play a move on a terminal board.")
        col = self._validate_col(col_1_indexed)
        row = self.get_drop_row(col_1_indexed)
        if row is None:
            raise ValueError(f"Column {col_1_indexed} is full.")

        player = self.current_player
        self.grid[row][col] = player
        self.move_history += str(col_1_indexed)

        winning_line = self._find_winning_line(row, col, player)
        if winning_line:
            self.is_terminal = True
            self.winner = player
            self.winning_cells = winning_line
        elif len(self.move_history) == ROWS * COLS:
            self.is_terminal = True
            self.winner = "draw"
            self.winning_cells = []
        else:
            self.current_player = 2 if player == 1 else 1

        return row

    def _find_winning_line(self, row: int, col: int, player: int) -> list[tuple[int, int]]:
        """Return the winning cells ``(row, col)`` containing ``(row, col)``, or ``[]``."""
        for dr, dc in _DIRECTIONS:
            cells = [(row, col)]
            # Forward direction
            r, c = row + dr, col + dc
            while 0 <= r < ROWS and 0 <= c < COLS and self.grid[r][c] == player:
                cells.append((r, c))
                r += dr
                c += dc
            # Backward direction
            r, c = row - dr, col - dc
            while 0 <= r < ROWS and 0 <= c < COLS and self.grid[r][c] == player:
                cells.insert(0, (r, c))
                r -= dr
                c -= dc
            if len(cells) >= WIN_LENGTH:
                return cells
        return []

    def clone(self) -> Board:
        """Return an independent deep copy of this board."""
        copy = Board()
        copy.grid = [row[:] for row in self.grid]
        copy.move_history = self.move_history
        copy.current_player = self.current_player
        copy.is_terminal = self.is_terminal
        copy.winner = self.winner
        copy.winning_cells = list(self.winning_cells)
        return copy
