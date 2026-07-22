from .fastboard import (
    ADJACENT,
    BOARD_N,
    BOARD_SIZE,
    DIR_DOWN,
    DIR_LEFT,
    DIR_RIGHT,
    DIR_UP,
    EMPTY,
    DIST_TO_EDGE,
    MOVE_CASCADE,
    MOVE_EAT,
    MOVE_MOVE,
    MOVE_PLACE,
    dir_idx,
    dst_idx,
    encode_cascade,
    encode_eat,
    encode_move,
    encode_place,
    move_type,
    src_idx,
    FastBoard,
)


CENTER_WEIGHT = [0] * BOARD_SIZE
for r in range(BOARD_N):
    for c in range(BOARD_N):
        idx = r * BOARD_N + c
        CENTER_WEIGHT[idx] = min(r, BOARD_N - 1 - r) + min(c, BOARD_N - 1 - c)


def _placement_for_color(board: FastBoard, color: int, out: list[int]):
    """Generate legal placement moves for one colour."""
    if board.placement_count == 0:
        for idx, value in enumerate(board.cells):
            if value == EMPTY:
                out.append(encode_place(idx))
        return

    opp = color ^ 1
    for idx, value in enumerate(board.cells):
        if value != EMPTY:
            continue

        is_adjacent_opp = False
        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            n = ADJACENT[idx][direction]
            if n == -1:
                continue
            n_value = board.cells[n]
            if n_value != EMPTY and FastBoard.val_color(n_value) == opp:
                is_adjacent_opp = True
                break

        if not is_adjacent_opp:
            out.append(encode_place(idx))


def generate_placement_moves(board: FastBoard, out: list[int] | None = None) -> list[int]:
    """Generate legal placement moves for the current player."""
    moves = [] if out is None else out
    if out is not None:
        out.clear()
    _placement_for_color(board, board.turn, moves)
    return moves

def _append_cascade_moves(src: int, out: list[int]):
    """Append all four cascade directions for one source cell."""
    out.append(encode_cascade(src, DIR_UP))
    out.append(encode_cascade(src, DIR_DOWN))
    out.append(encode_cascade(src, DIR_LEFT))
    out.append(encode_cascade(src, DIR_RIGHT))

def _play_moves_for_color(board: FastBoard, color: int, out: list[int], tactical_only: bool = False):
    """Generate legal play-phase moves for one colour."""
    for idx, value in enumerate(board.cells):
        if value == EMPTY or FastBoard.val_color(value) != color:
            continue

        own_height = FastBoard.val_height(value)
        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            dest = ADJACENT[idx][direction]
            if dest == -1:
                continue

            target = board.cells[dest]
            if target == EMPTY:
                if not tactical_only:
                    out.append(encode_move(idx, direction))
                continue

            target_color = FastBoard.val_color(target)
            if target_color == color:
                if not tactical_only:
                    out.append(encode_move(idx, direction))
            elif own_height >= FastBoard.val_height(target):
                out.append(encode_eat(idx, direction))

        if own_height >= 2:
            _append_cascade_moves(idx, out)


def generate_play_moves(board: FastBoard, out: list[int] | None = None) -> list[int]:
    """Generate legal play-phase moves for the current player."""
    moves = [] if out is None else out
    if out is not None:
        out.clear()
    _play_moves_for_color(board, board.turn, moves)
    return moves


def generate_legal_moves(board: FastBoard, out: list[int] | None = None) -> list[int]:
    """Generate legal moves according to the current game phase."""
    if board.phase_is_play:
        return generate_play_moves(board, out)
    return generate_placement_moves(board, out)


def generate_tactical_moves(board: FastBoard, out: list[int] | None = None) -> list[int]:
    """Generate forcing moves used by quiescence search: EAT and CASCADE only."""
    moves = [] if out is None else out
    if out is not None:
        out.clear()

    if not board.phase_is_play:
        return moves

    _play_moves_for_color(board, board.turn, moves, tactical_only=True)
    return moves


def base_move_order_score(board: FastBoard, move: int) -> int:
    """Give a move a cheap base priority score before search-specific ordering."""
    m_type = move_type(move)

    if m_type == MOVE_PLACE:
        return 1000 + CENTER_WEIGHT[dst_idx(move)]

    src = src_idx(move)
    direction = dir_idx(move)
    dest = ADJACENT[src][direction]

    if m_type == MOVE_EAT:
        if dest == -1:
            return -100000
        target = board.cells[dest]
        return 10000 + 100 * FastBoard.val_height(target)

    if m_type == MOVE_MOVE:
        if dest == -1:
            return -100000

        src_value = board.cells[src]
        dest_value = board.cells[dest]

        if dest_value != EMPTY and FastBoard.val_color(dest_value) == board.turn:
            merged_height = FastBoard.val_height(src_value) + FastBoard.val_height(dest_value)
            return 5000 + 50 * merged_height

        return 1000 + CENTER_WEIGHT[dest]

    if m_type == MOVE_CASCADE:
        src_value = board.cells[src]
        src_height = FastBoard.val_height(src_value)
        lost_tokens = max(0, src_height - DIST_TO_EDGE[src][direction])
        return 3500 - 100 * lost_tokens + 10 * CENTER_WEIGHT[src]

    return -100000


def order_moves_by_base_score(board: FastBoard, moves: list[int]) -> list[int]:
    """Sort moves in-place by cheap base priority."""
    moves.sort(key=lambda move: base_move_order_score(board, move), reverse=True)
    return moves


def move_src_dst(move: int) -> tuple[int, int]:
    """Extract the source and one-step destination for history heuristics."""
    if move_type(move) == MOVE_PLACE:
        dest = dst_idx(move)
        return dest, dest

    src = src_idx(move)
    dest = ADJACENT[src][dir_idx(move)]
    return src, dest


def move_is_capture(move: int) -> bool:
    """Return True if the move is an EAT action."""
    return move_type(move) == MOVE_EAT


def move_is_cascade(move: int) -> bool:
    """Return True if the move is a CASCADE action."""
    return move_type(move) == MOVE_CASCADE


def move_is_non_capture_play(move: int) -> bool:
    """Return True for non-capturing play-phase actions."""
    t = move_type(move)
    return t == MOVE_MOVE or t == MOVE_CASCADE


def move_type_name(move: int) -> str:
    """Return a readable name for an encoded action type."""
    t = move_type(move)
    if t == MOVE_PLACE:
        return "PLACE"
    if t == MOVE_MOVE:
        return "MOVE"
    if t == MOVE_EAT:
        return "EAT"
    return "CASCADE"


def count_moves_for_color(board: FastBoard, color: int) -> int:
    """Count legal moves for a colour in the current board phase."""
    tmp = []
    if board.phase_is_play:
        _play_moves_for_color(board, color, tmp)
    else:
        _placement_for_color(board, color, tmp)
    return len(tmp)


def estimate_position_complexity(board: FastBoard, moves: list[int] | None = None) -> float:
    """Estimate how much extra search time this position deserves."""
    legal_moves = generate_legal_moves(board) if moves is None else moves
    if not legal_moves:
        return 0.0

    tactical_count = 0
    for move in legal_moves:
        t = move_type(move)
        if t == MOVE_EAT or t == MOVE_CASCADE:
            tactical_count += 1

    tactical_density = tactical_count / len(legal_moves)

    stack_count = board.red_stacks + board.blue_stacks
    tower_pressure = 0
    contact_edges = 0

    for idx, value in enumerate(board.cells):
        if value == EMPTY:
            continue

        height = FastBoard.val_height(value)
        if height >= 4:
            tower_pressure += height - 3

        color = FastBoard.val_color(value)
        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            dest = ADJACENT[idx][direction]
            if dest == -1:
                continue

            target = board.cells[dest]
            if target != EMPTY and FastBoard.val_color(target) != color:
                contact_edges += 1

    mobility = min(1.0, len(legal_moves) / 48.0)
    contact = min(1.0, contact_edges / 16.0)
    towers = min(1.0, tower_pressure / 12.0)
    crowding = min(1.0, stack_count / 24.0)

    return (
        0.35 * tactical_density
        + 0.25 * mobility
        + 0.20 * contact
        + 0.10 * towers
        + 0.10 * crowding
    )