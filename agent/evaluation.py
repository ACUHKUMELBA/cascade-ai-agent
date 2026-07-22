from .fastboard import (
    ADJACENT,
    BOARD_N,
    BOARD_SIZE,
    COLOR_BLUE,
    COLOR_RED,
    DIR_DOWN,
    DIR_LEFT,
    DIR_RIGHT,
    DIR_UP,
    EMPTY,
    FastBoard,
)
from .movegen import count_moves_for_color
from .move_features import cascade_potential, stack_capture_discount, stack_value


WIN_SCORE = 1_000_000
DRAW_CONTEMPT = -10

# Linear evaluation weights.
# These values are unchanged from the current evaluator.
W_MAT = 104
W_MOB = 6
W_CAP = 20
W_RISK = 18
W_CENTER = 5
W_EDGE = 8
W_TOWER = 18
W_CASCADE = 18


def _build_position_weights() -> tuple[list[int], list[int]]:
    """Precompute centre and edge weights for every board cell."""
    edge_weight = [0] * BOARD_SIZE
    center_weight = [0] * BOARD_SIZE

    for r in range(BOARD_N):
        for c in range(BOARD_N):
            idx = r * BOARD_N + c

            center_weight[idx] = min(r, BOARD_N - 1 - r) + min(c, BOARD_N - 1 - c)

            if r == 0 or r == BOARD_N - 1 or c == 0 or c == BOARD_N - 1:
                edge_weight[idx] = 1

            if (r in (0, BOARD_N - 1)) and (c in (0, BOARD_N - 1)):
                edge_weight[idx] = 2

    return edge_weight, center_weight


EDGE_WEIGHT, CENTER_WEIGHT = _build_position_weights()


def evaluate(board: FastBoard, ply: int = 0, use_advanced: bool = True) -> int:
    """Evaluate from the current player perspective for Negamax."""
    if board.is_terminal():
        return terminal_score(board, ply)

    red_score = _red_perspective_score(board, use_advanced)
    if board.turn == COLOR_RED:
        return red_score
    return -red_score


def terminal_score(board: FastBoard, ply: int) -> int:
    """Score terminal positions from the current player perspective."""
    winner = board.winner_color()

    if winner is None:
        return DRAW_CONTEMPT

    if winner == board.turn:
        return WIN_SCORE - ply

    return -WIN_SCORE + ply


def _red_perspective_score(board: FastBoard, use_advanced: bool) -> int:
    """Evaluate absolute advantage from Red's perspective."""
    material_score = (board.red_tokens - board.blue_tokens) * W_MAT

    red_mobility = count_moves_for_color(board, COLOR_RED)
    blue_mobility = count_moves_for_color(board, COLOR_BLUE)
    mobility_score = (red_mobility - blue_mobility) * W_MOB

    capture, risk, center, edge, stack = _collect_board_features(board, use_advanced)

    capture_score = int((capture[COLOR_RED] - capture[COLOR_BLUE]) * W_CAP)
    risk_score = int((risk[COLOR_BLUE] - risk[COLOR_RED]) * W_RISK)
    center_score = int((center[COLOR_RED] - center[COLOR_BLUE]) * W_CENTER)
    edge_score = int((edge[COLOR_BLUE] - edge[COLOR_RED]) * W_EDGE)

    total = (
        material_score
        + mobility_score
        + capture_score
        + risk_score
        + center_score
        + edge_score
    )

    if use_advanced:
        stack_score = int((stack[COLOR_RED] - stack[COLOR_BLUE]) * W_TOWER)

        red_cascade = cascade_potential(board, COLOR_RED)
        blue_cascade = cascade_potential(board, COLOR_BLUE)
        cascade_score = int((red_cascade - blue_cascade) * W_CASCADE)

        total += stack_score + cascade_score

    return total


def _collect_board_features(
    board: FastBoard,
    use_advanced: bool,
) -> tuple[list[float], list[float], list[float], list[float], list[float]]:
    """Collect non-material board features for both players in one board scan."""
    capture = [0.0, 0.0]
    risk = [0.0, 0.0]
    center = [0.0, 0.0]
    edge = [0.0, 0.0]
    stack = [0.0, 0.0]

    for idx, value in enumerate(board.cells):
        if value == EMPTY:
            continue

        color = FastBoard.val_color(value)
        height = FastBoard.val_height(value)
        opponent = color ^ 1

        center[color] += CENTER_WEIGHT[idx] * height
        edge[color] += EDGE_WEIGHT[idx] * height

        if use_advanced:
            base_value = stack_value(height)
            stack[color] += base_value * stack_capture_discount(board, idx, color, height)

        _add_local_capture_features(board, idx, color, opponent, height, capture, risk)

    return capture, risk, center, edge, stack


def _add_local_capture_features(
    board: FastBoard,
    idx: int,
    color: int,
    opponent: int,
    height: int,
    capture: list[float],
    risk: list[float],
):
    """Update capture and risk features around one stack."""
    for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
        dest = ADJACENT[idx][direction]
        if dest == -1:
            continue

        target = board.cells[dest]
        if target == EMPTY:
            continue

        target_color = FastBoard.val_color(target)
        if target_color != opponent:
            continue

        target_height = FastBoard.val_height(target)
        if height >= target_height:
            capture[color] += target_height
            risk[opponent] += target_height
