from .fastboard import (
    ADJACENT,
    BOARD_SIZE,
    DIR_DOWN,
    DIR_LEFT,
    DIR_RIGHT,
    DIR_UP,
    DIST_TO_EDGE,
    EMPTY,
    MOVE_CASCADE,
    dir_idx,
    move_type,
    src_idx,
    FastBoard,
)

BAD_CASCADE_SCORE = -1e9


def stack_value(height: int) -> float:
    """Give taller stacks a nonlinear strategic value."""
    if height <= 0:
        return 0.0

    extra_height = max(0, height - 3)
    bonus = 0.35 * extra_height * extra_height
    return float(height) + bonus


def stack_capture_discount(board: FastBoard, idx: int, color: int, height: int) -> float:
    """Discount a stack if an adjacent enemy can immediately capture it."""
    opponent = color ^ 1

    for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
        src = ADJACENT[idx][direction]
        if src == -1:
            continue

        src_value = board.cells[src]
        if src_value == EMPTY:
            continue

        if FastBoard.val_color(src_value) != opponent:
            continue

        if FastBoard.val_height(src_value) >= height:
            return 0.45

    return 1.0


def _cascade_contact_threat(board: FastBoard, idx: int, color: int) -> float:
    """Estimate enemy contact created around one cascade landing cell."""
    threat = 0.0

    for side_dir in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
        neighbour = ADJACENT[idx][side_dir]
        if neighbour == -1:
            continue

        value = board.cells[neighbour]
        if value == EMPTY:
            continue

        if FastBoard.val_color(value) != color:
            threat += 0.5 + 0.2 * FastBoard.val_height(value)

    return threat


def score_cascade_direction(board: FastBoard, src: int, direction: int, color: int) -> float:
    """Estimate the local tactical value of cascading one stack in one direction."""
    src_value = board.cells[src]
    src_height = FastBoard.val_height(src_value)

    kept_tokens = min(src_height, DIST_TO_EDGE[src][direction])
    lost_tokens = max(0, src_height - kept_tokens)

    knock_score = 0.0
    threat_score = 0.0

    cur = src
    for _ in range(src_height):
        cur = ADJACENT[cur][direction]
        if cur == -1:
            break

        target = board.cells[cur]
        if target != EMPTY and FastBoard.val_color(target) != color:
            target_height = FastBoard.val_height(target)
            push_margin = DIST_TO_EDGE[cur][direction]

            if push_margin <= 1:
                knock_score += target_height
            else:
                knock_score += 0.4 * target_height

        threat_score += _cascade_contact_threat(board, cur, color)

    tower_before = stack_value(src_height)
    tower_after = kept_tokens * stack_value(1)
    tower_loss = max(0.0, tower_before - tower_after)

    return (
        1.0 * kept_tokens
        + 2.4 * knock_score
        + 1.4 * threat_score
        - 1.8 * lost_tokens
        - 1.6 * tower_loss
    )


def score_cascade_move(board: FastBoard, move: int) -> float:
    """Return the local tactical score for one encoded CASCADE move."""
    if move_type(move) != MOVE_CASCADE:
        return BAD_CASCADE_SCORE

    src = src_idx(move)
    if src < 0 or src >= BOARD_SIZE:
        return BAD_CASCADE_SCORE

    value = board.cells[src]
    if value == EMPTY:
        return BAD_CASCADE_SCORE

    color = FastBoard.val_color(value)
    return score_cascade_direction(board, src, dir_idx(move), color)


def cascade_potential(board: FastBoard, color: int) -> float:
    """Estimate a colour's best local cascade potential."""
    best = 0.0
    second_best = 0.0

    for idx, value in enumerate(board.cells):
        if value == EMPTY:
            continue

        if FastBoard.val_color(value) != color:
            continue

        if FastBoard.val_height(value) < 2:
            continue

        for direction in (DIR_UP, DIR_DOWN, DIR_LEFT, DIR_RIGHT):
            local_score = score_cascade_direction(board, idx, direction, color)

            if local_score >= best:
                second_best = best
                best = local_score
            elif local_score > second_best:
                second_best = local_score

    return best + 0.5 * second_best
