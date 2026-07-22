from dataclasses import dataclass

from referee.game import (
    Action,
    CascadeAction,
    Coord,
    Direction,
    EatAction,
    MoveAction,
    PlaceAction,
    PlayerColor,
)

from referee.game.constants import BOARD_N, INITIAL_STACK_HEIGHT, MAX_TURNS, PLACEMENT_TURNS


BOARD_SIZE = BOARD_N * BOARD_N

COLOR_RED = 0
COLOR_BLUE = 1
EMPTY = 0

CELL_COLOR_SHIFT = 7
CELL_BLUE_FLAG = 0x80
CELL_HEIGHT_MASK = 0x0F

MAX_STACK_HEIGHT = 15

TURN_HASH_KEY = 0x1A2B3C4D5E6F7890
MASK64 = 0xFFFFFFFFFFFFFFFF

HASH_SEED = 0xC2B2AE3D27D4EB4F
HASH_MIX_1 = 0x165667B19E3779F9
HASH_MIX_2 = 0x85EBCA77C2B2AE63

ZOBRIST_COLOR_STEP = 17
ZOBRIST_CELL_STEP = 257

MOVE_PLACE = 0
MOVE_MOVE = 1
MOVE_EAT = 2
MOVE_CASCADE = 3

DIR_UP = 0
DIR_DOWN = 1
DIR_LEFT = 2
DIR_RIGHT = 3

MOVE_TYPE_MASK = 0b11
CELL_INDEX_MASK = 0b111111
DIRECTION_MASK = 0b11

SRC_SHIFT = 2
DIR_SHIFT = 8
DST_SHIFT = 10

DIR_TO_INDEX = {
    Direction.Up: DIR_UP,
    Direction.Down: DIR_DOWN,
    Direction.Left: DIR_LEFT,
    Direction.Right: DIR_RIGHT,
}

INDEX_TO_DIR = {
    DIR_UP: Direction.Up,
    DIR_DOWN: Direction.Down,
    DIR_LEFT: Direction.Left,
    DIR_RIGHT: Direction.Right,
}


def _pack(move_type: int, src: int = 0, direction: int = 0, dst: int = 0) -> int:
    return (
        (move_type & MOVE_TYPE_MASK)
        | ((src & CELL_INDEX_MASK) << SRC_SHIFT)
        | ((direction & DIRECTION_MASK) << DIR_SHIFT)
        | ((dst & CELL_INDEX_MASK) << DST_SHIFT)
    )


def move_type(move: int) -> int:
    return move & MOVE_TYPE_MASK


def src_idx(move: int) -> int:
    return (move >> SRC_SHIFT) & CELL_INDEX_MASK


def dir_idx(move: int) -> int:
    return (move >> DIR_SHIFT) & DIRECTION_MASK


def dst_idx(move: int) -> int:
    return (move >> DST_SHIFT) & CELL_INDEX_MASK


def encode_place(dst: int) -> int:
    return _pack(MOVE_PLACE, src=dst, dst=dst)


def encode_move(src: int, direction: int) -> int:
    return _pack(MOVE_MOVE, src=src, direction=direction)


def encode_eat(src: int, direction: int) -> int:
    return _pack(MOVE_EAT, src=src, direction=direction)


def encode_cascade(src: int, direction: int) -> int:
    return _pack(MOVE_CASCADE, src=src, direction=direction)


def idx_to_coord(idx: int) -> Coord:
    return Coord(idx // BOARD_N, idx % BOARD_N)


def coord_to_idx(coord: Coord) -> int:
    return coord.r * BOARD_N + coord.c


def to_external(move: int) -> Action:
    m_type = move_type(move)

    if m_type == MOVE_PLACE:
        return PlaceAction(idx_to_coord(dst_idx(move)))

    coord = idx_to_coord(src_idx(move))
    direction = INDEX_TO_DIR.get(dir_idx(move))
    if direction is None:
        raise ValueError(f"Bad encoded direction in move {move}")

    if m_type == MOVE_MOVE:
        return MoveAction(coord, direction)
    if m_type == MOVE_EAT:
        return EatAction(coord, direction)
    if m_type == MOVE_CASCADE:
        return CascadeAction(coord, direction)

    raise ValueError(f"Bad encoded move type {m_type} in move {move}")


def from_external(action: Action) -> int:
    match action:
        case PlaceAction(coord):
            return encode_place(coord_to_idx(coord))
        case MoveAction(coord, direction):
            return encode_move(coord_to_idx(coord), DIR_TO_INDEX[direction])
        case EatAction(coord, direction):
            return encode_eat(coord_to_idx(coord), DIR_TO_INDEX[direction])
        case CascadeAction(coord, direction):
            return encode_cascade(coord_to_idx(coord), DIR_TO_INDEX[direction])
        case _:
            raise ValueError(f"Unsupported referee action: {type(action).__name__}")
        

def _mix64(value: int) -> int:
    value = (value + HASH_SEED) & MASK64
    value ^= value >> 33
    value = (value * HASH_MIX_1) & MASK64
    value ^= value >> 29
    value = (value * HASH_MIX_2) & MASK64
    value ^= value >> 32
    return value & MASK64

def _build_zobrist() -> list[list[list[int]]]:
    """Build deterministic Zobrist hash values."""
    table = []

    for idx in range(BOARD_SIZE):
        idx_entries = []

        for color in (COLOR_RED, COLOR_BLUE):
            color_entries = []

            for height in range(MAX_STACK_HEIGHT + 1):
                seed = (idx * ZOBRIST_COLOR_STEP + color) * ZOBRIST_CELL_STEP + height
                color_entries.append(_mix64(seed & MASK64))

            idx_entries.append(color_entries)

        table.append(idx_entries)

    return table

ZOBRIST = _build_zobrist()

def _build_adjacent() -> list[list[int]]:
    """Precompute one-step neighbours in the four cardinal directions."""
    table = [[-1, -1, -1, -1] for _ in range(BOARD_SIZE)]
    for r in range(BOARD_N):
        for c in range(BOARD_N):
            idx = r * BOARD_N + c
            if r > 0:
                table[idx][DIR_UP] = idx - BOARD_N
            if r < BOARD_N - 1:
                table[idx][DIR_DOWN] = idx + BOARD_N
            if c > 0:
                table[idx][DIR_LEFT] = idx - 1
            if c < BOARD_N - 1:
                table[idx][DIR_RIGHT] = idx + 1
    return table


def _build_distance_to_edge(adjacent: list[list[int]]) -> list[list[int]]:
    """Precompute how many legal steps remain before the board edge."""
    dist = [[0, 0, 0, 0] for _ in range(BOARD_SIZE)]
    for idx in range(BOARD_SIZE):
        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            cur = idx
            count = 0
            while True:
                nxt = adjacent[cur][direction]
                if nxt == -1:
                    break
                count += 1
                cur = nxt
            dist[idx][direction] = count
    return dist


ADJACENT = _build_adjacent()
DIST_TO_EDGE = _build_distance_to_edge(ADJACENT)


@dataclass(slots=True)
class UndoRecord:
    changed: tuple[tuple[int, int], ...]
    prev_turn: int
    prev_placement_count: int
    prev_play_turn_count: int
    prev_red_tokens: int
    prev_blue_tokens: int
    prev_red_stacks: int
    prev_blue_stacks: int
    prev_hash: int
    recorded_hash: int | None


class FastBoard:
    """Compact board state for search and fast action simulation."""

    __slots__ = (
        "cells",
        "turn",
        "placement_count",
        "play_turn_count",
        "red_tokens",
        "blue_tokens",
        "red_stacks",
        "blue_stacks",
        "hash_value",
        "_position_counts",
    )

    def __init__(self):
        self.cells = bytearray(BOARD_SIZE)
        self.turn = COLOR_RED
        self.placement_count = 0
        self.play_turn_count = 0
        self.red_tokens = 0
        self.blue_tokens = 0
        self.red_stacks = 0
        self.blue_stacks = 0
        self.hash_value = TURN_HASH_KEY
        self._position_counts: dict[int, int] = {}

    def clone(self):
        """Copy the current board object."""
        cloned = FastBoard.__new__(FastBoard)
        cloned.cells = bytearray(self.cells)
        cloned.turn = self.turn
        cloned.placement_count = self.placement_count
        cloned.play_turn_count = self.play_turn_count
        cloned.red_tokens = self.red_tokens
        cloned.blue_tokens = self.blue_tokens
        cloned.red_stacks = self.red_stacks
        cloned.blue_stacks = self.blue_stacks
        cloned.hash_value = self.hash_value
        cloned._position_counts = dict(self._position_counts)
        return cloned

    @property
    def phase_is_play(self) -> bool:
        """Return True after all placement turns have been played."""
        return self.placement_count >= PLACEMENT_TURNS

    def current_player(self) -> int:
        """Return the internal colour code for the player to move."""
        return self.turn

    def current_hash(self) -> int:
        """Return the current Zobrist hash."""
        return self.hash_value

    def current_repetition_count(self) -> int:
        """Return how many times the current play-phase hash has been recorded."""
        if not self.phase_is_play:
            return 0
        return self._position_counts.get(self.hash_value, 0)

    @staticmethod
    def to_player_color(color: int) -> PlayerColor:
        """Convert an internal colour code to the referee enum."""
        return PlayerColor.RED if color == COLOR_RED else PlayerColor.BLUE

    @staticmethod
    def from_player_color(color: PlayerColor) -> int:
        """Convert the referee enum to an internal colour code."""
        return COLOR_RED if color == PlayerColor.RED else COLOR_BLUE

    @staticmethod
    def val_color(value: int) -> int:
        """Extract a cell value's colour, or -1 for empty."""
        if value == EMPTY:
            return -1
        return (value >> CELL_COLOR_SHIFT) & 1

    @staticmethod
    def val_height(value: int) -> int:
        """Extract a cell value's stack height."""
        return value & CELL_HEIGHT_MASK

    def is_empty(self, idx: int) -> bool:
        """Return True if a board cell is empty."""
        return self.cells[idx] == EMPTY

    def cell(self, idx: int) -> tuple[int, int]:
        """Return (colour, height), using (-1, 0) for an empty cell."""
        value = self.cells[idx]
        if value == EMPTY:
            return -1, 0
        return self.val_color(value), self.val_height(value)

    def _make_value(self, color: int, height: int) -> int:
        """Pack colour and height into one byte."""
        if height <= 0:
            return EMPTY
        if height > MAX_STACK_HEIGHT:
            raise ValueError(f"Stack height {height} exceeds encoding limit")
        return height if color == COLOR_RED else CELL_BLUE_FLAG | height

    def _hash_remove(self, idx: int, value: int):
        if value == EMPTY:
            return
        color = self.val_color(value)
        height = self.val_height(value)
        self.hash_value ^= ZOBRIST[idx][color][height]

    def _hash_add(self, idx: int, value: int):
        if value == EMPTY:
            return
        color = self.val_color(value)
        height = self.val_height(value)
        self.hash_value ^= ZOBRIST[idx][color][height]

    def _count_remove(self, value: int):
        if value == EMPTY:
            return
        color = self.val_color(value)
        height = self.val_height(value)
        if color == COLOR_RED:
            self.red_tokens -= height
            self.red_stacks -= 1
        else:
            self.blue_tokens -= height
            self.blue_stacks -= 1

    def _count_add(self, value: int):
        if value == EMPTY:
            return
        color = self.val_color(value)
        height = self.val_height(value)
        if color == COLOR_RED:
            self.red_tokens += height
            self.red_stacks += 1
        else:
            self.blue_tokens += height
            self.blue_stacks += 1

    def _set_cell(self, idx: int, new_value: int, changes: dict[int, int]):
        old_value = self.cells[idx]
        if old_value == new_value:
            return

        if idx not in changes:
            changes[idx] = old_value

        self._hash_remove(idx, old_value)
        self._count_remove(old_value)

        self.cells[idx] = new_value

        self._count_add(new_value)
        self._hash_add(idx, new_value)

    def _record_position(self) -> int | None:
        """Count the current play-phase position for threefold repetition."""
        if not self.phase_is_play:
            return None
        h = self.hash_value
        self._position_counts[h] = self._position_counts.get(h, 0) + 1
        return h

    def _unrecord_position(self, h: int | None):
        if h is None:
            return
        count = self._position_counts.get(h)
        if count is None:
            return
        if count <= 1:
            self._position_counts.pop(h, None)
        else:
            self._position_counts[h] = count - 1

    def _is_adjacent_to_color(self, idx: int, color: int) -> bool:
        """Check whether a cell is adjacent to any stack of a colour."""
        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            n = ADJACENT[idx][direction]
            if n == -1:
                continue
            value = self.cells[n]
            if value != EMPTY and self.val_color(value) == color:
                return True
        return False

    def _require_own_stack(self, idx: int) -> int:
        value = self.cells[idx]
        if value == EMPTY or self.val_color(value) != self.turn:
            raise ValueError("source cell does not contain current player's stack")
        return value

    def apply(self, move: int) -> UndoRecord:
        """Apply an encoded action and return a record that can undo it."""
        changes: dict[int, int] = {}
        prev_turn = self.turn
        prev_placement_count = self.placement_count
        prev_play_turn_count = self.play_turn_count
        prev_red_tokens = self.red_tokens
        prev_blue_tokens = self.blue_tokens
        prev_red_stacks = self.red_stacks
        prev_blue_stacks = self.blue_stacks
        prev_hash = self.hash_value

        m_type = move_type(move)
        if m_type == MOVE_PLACE:
            self._apply_place(move, changes)
        elif m_type == MOVE_MOVE:
            self._apply_move(move, changes)
        elif m_type == MOVE_EAT:
            self._apply_eat(move, changes)
        elif m_type == MOVE_CASCADE:
            self._apply_cascade(move, changes)
        else:
            raise ValueError(f"Unknown move type: {m_type}")

        if m_type != MOVE_PLACE:
            self.play_turn_count += 1

        self.turn ^= 1
        self.hash_value ^= TURN_HASH_KEY
        recorded_hash = self._record_position()

        return UndoRecord(
            tuple(changes.items()),
            prev_turn,
            prev_placement_count,
            prev_play_turn_count,
            prev_red_tokens,
            prev_blue_tokens,
            prev_red_stacks,
            prev_blue_stacks,
            prev_hash,
            recorded_hash,
        )

    def undo(self, record: UndoRecord):
        """Undo an action previously applied with apply()."""
        self._unrecord_position(record.recorded_hash)
        self.turn = record.prev_turn
        self.placement_count = record.prev_placement_count
        self.play_turn_count = record.prev_play_turn_count
        self.red_tokens = record.prev_red_tokens
        self.blue_tokens = record.prev_blue_tokens
        self.red_stacks = record.prev_red_stacks
        self.blue_stacks = record.prev_blue_stacks
        self.hash_value = record.prev_hash
        for idx, old_value in record.changed:
            self.cells[idx] = old_value

    def apply_move(self, move: int) -> UndoRecord:
        """Compatibility alias for search code."""
        return self.apply(move)

    def undo_move(self, record: UndoRecord):
        """Compatibility alias for search code."""
        self.undo(record)

    def _apply_place(self, move: int, changes: dict[int, int]):
        if self.phase_is_play:
            raise ValueError("PLACE not allowed in play phase")

        d = dst_idx(move)
        if self.cells[d] != EMPTY:
            raise ValueError("PLACE on occupied cell")

        if self.placement_count > 0 and self._is_adjacent_to_color(d, self.turn ^ 1):
            raise ValueError("PLACE adjacent to opponent")

        self._set_cell(d, self._make_value(self.turn, INITIAL_STACK_HEIGHT), changes)
        self.placement_count += 1

    def _apply_move(self, move: int, changes: dict[int, int]):
        if not self.phase_is_play:
            raise ValueError("MOVE not allowed in placement phase")

        s = src_idx(move)
        d = ADJACENT[s][dir_idx(move)]
        if d == -1:
            raise ValueError("MOVE goes out of bounds")

        src_value = self._require_own_stack(s)
        dst_value = self.cells[d]
        if dst_value != EMPTY and self.val_color(dst_value) != self.turn:
            raise ValueError("MOVE cannot target enemy stack")

        if dst_value == EMPTY:
            new_value = src_value
        else:
            new_height = self.val_height(src_value) + self.val_height(dst_value)
            new_value = self._make_value(self.turn, new_height)

        self._set_cell(s, EMPTY, changes)
        self._set_cell(d, new_value, changes)

    def _apply_eat(self, move: int, changes: dict[int, int]):
        if not self.phase_is_play:
            raise ValueError("EAT not allowed in placement phase")

        s = src_idx(move)
        d = ADJACENT[s][dir_idx(move)]
        if d == -1:
            raise ValueError("EAT goes out of bounds")

        src_value = self._require_own_stack(s)
        dst_value = self.cells[d]
        if dst_value == EMPTY:
            raise ValueError("EAT cannot target empty cell")
        if self.val_color(dst_value) == self.turn:
            raise ValueError("EAT cannot target friendly stack")
        if self.val_height(src_value) < self.val_height(dst_value):
            raise ValueError("EAT attacker is shorter than target")

        self._set_cell(s, EMPTY, changes)
        self._set_cell(d, src_value, changes)

    def _apply_cascade(self, move: int, changes: dict[int, int]):
        if not self.phase_is_play:
            raise ValueError("CASCADE not allowed in placement phase")

        s = src_idx(move)
        direction = dir_idx(move)
        src_value = self._require_own_stack(s)
        height = self.val_height(src_value)
        if height < 2:
            raise ValueError("CASCADE requires height >= 2")

        self._set_cell(s, EMPTY, changes)
        cur = s
        for _ in range(height):
            cur = ADJACENT[cur][direction] if cur != -1 else -1
            if cur == -1:
                continue
            if self.cells[cur] != EMPTY:
                self._push_stack(cur, direction, changes)
            self._set_cell(cur, self._make_value(self.turn, 1), changes)

    def _push_stack(self, idx: int, direction: int, changes: dict[int, int]):
        """Recursively push one stack along a cascade line."""
        value = self.cells[idx]
        if value == EMPTY:
            return

        dest = ADJACENT[idx][direction]
        if dest == -1:
            self._set_cell(idx, EMPTY, changes)
            return

        if self.cells[dest] != EMPTY:
            self._push_stack(dest, direction, changes)

        self._set_cell(dest, value, changes)
        self._set_cell(idx, EMPTY, changes)

    def has_legal_action(self) -> bool:
        """Return whether the current player has any legal play-phase action."""
        for idx, value in enumerate(self.cells):
            if value == EMPTY or self.val_color(value) != self.turn:
                continue

            own_height = self.val_height(value)
            if own_height >= 2:
                return True

            for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
                dest = ADJACENT[idx][direction]
                if dest == -1:
                    continue

                dest_value = self.cells[dest]
                if dest_value == EMPTY or self.val_color(dest_value) == self.turn:
                    return True
                if own_height >= self.val_height(dest_value):
                    return True

        return False

    def is_threefold_repetition(self) -> bool:
        """Return True if the current play-phase position occurred three times."""
        return self.phase_is_play and self._position_counts.get(self.hash_value, 0) >= 3

    def game_over(self) -> bool:
        """Return whether the current state satisfies an end condition."""
        if not self.phase_is_play:
            return False
        if self.red_tokens == 0 or self.blue_tokens == 0:
            return True
        if self.is_threefold_repetition():
            return True
        if not self.has_legal_action():
            return True
        return self.play_turn_count >= MAX_TURNS

    def winner(self) -> int | None:
        """Return the winning internal colour code, or None for draw/not over."""
        if not self.game_over():
            return None
        if self.red_tokens == 0:
            return COLOR_BLUE
        if self.blue_tokens == 0:
            return COLOR_RED
        if self.is_threefold_repetition() or not self.has_legal_action():
            return None
        if self.red_tokens > self.blue_tokens:
            return COLOR_RED
        if self.blue_tokens > self.red_tokens:
            return COLOR_BLUE
        return None

    def is_terminal(self) -> bool:
        """Alias used by the search/evaluation modules."""
        return self.game_over()

    def winner_color(self) -> int | None:
        """Alias returning the winning internal colour code, or None for draw."""
        return self.winner()
