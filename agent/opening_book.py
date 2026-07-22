from .fastboard import (
    BOARD_N,
    COLOR_BLUE,
    COLOR_RED,
    EMPTY,
    MOVE_PLACE,
    dst_idx,
    move_type,
    FastBoard,
)
from .movegen import CENTER_WEIGHT


MAX_PLACEMENTS = 8

# Preferred placement cells, expressed as 8x8 linear indices. These lists are
# now used as deterministic tie-breakers and safe fallbacks; the main book uses
# an opponent-aware positional score below.
RED_PREF = (
    27,  # (3,3) central anchor
    26,  # (3,2) build compact left-side centre
    34,  # (4,2) support 2x2 structure
    19,  # (2,3) complete compact central shape

    20,  # (2,4)
    35,  # (4,3)
    28,  # (3,4)
    43,  # (5,3)

    18,  # (2,2)
    25,  # (3,1)
    33,  # (4,1)
    42,  # (5,2)

    11,  # (1,3)
    12,  # (1,4)
    17,  # (2,1)
    24,  # (3,0)
    32,  # (4,0)
    41,  # (5,1)
)

BLUE_PREF = (
    36,  # (4,4), central reply
    43,  # (5,3), avoid sitting directly on Red's row-4 cascade lane
    37,  # (4,5), side support
    44,  # (5,4), compact support

    29,  # (3,5)
    28,  # (3,4)
    35,  # (4,3)
    45,  # (5,5)

    51,  # (6,3)
    52,  # (6,4)
    42,  # (5,2)
    38,  # (4,6)

    20,  # (2,4)
    21,  # (2,5)
    30,  # (3,6)
    53,  # (6,5)
)

def choose_placement_move(board: FastBoard, color: int, legal_moves: list[int]) -> int | None:
    """Choose a placement move from a deterministic, opponent-aware book."""
    if board.phase_is_play or board.placement_count >= MAX_PLACEMENTS:
        return None

    legal_places = {
        dst_idx(move): move
        for move in legal_moves
        if move_type(move) == MOVE_PLACE
    }
    if not legal_places:
        return None

    anchor = _center_anchor(board, color, legal_places)
    if anchor is not None:
        return anchor

    positional = _candidate_place_moves(board, legal_places, color, 1)
    if positional:
        return positional[0]

    best_move = None
    best_score = -10**9
    for idx, move in legal_places.items():
        score = _placement_heuristic(board, idx, color)
        if score > best_score:
            best_score = score
            best_move = move

    return best_move

def _center_anchor(
    board: FastBoard,
    color: int,
    legal_places: dict[int, int],
) -> int | None:
    """Lock in the central diagonal before the adaptive book takes over."""
    pref = RED_PREF if color == COLOR_RED else BLUE_PREF

    if board.placement_count == 0:
        for idx in pref:
            move = legal_places.get(idx)
            if move is not None:
                return move
        return None

    if board.placement_count != 1:
        return None

    for occupied_idx, opposite_idx in ((27, 36), (36, 27), (28, 35), (35, 28)):
        value = board.cells[occupied_idx]
        if value != EMPTY and FastBoard.val_color(value) != color:
            move = legal_places.get(opposite_idx)
            if move is not None:
                return move

    for idx in pref:
        move = legal_places.get(idx)
        if move is not None:
            return move
    return None


def _candidate_place_moves(
    board: FastBoard,
    legal_places: dict[int, int],
    color: int,
    limit: int,
) -> list[int]:
    scored = []
    pref_rank = _preference_rank(color)
    for idx, move in legal_places.items():
        score = _placement_heuristic(board, idx, color)
        scored.append((score, -pref_rank.get(idx, 10_000), -idx, move))

    scored.sort(reverse=True)
    return [move for _, _, _, move in scored[:limit]]


def _placement_heuristic(board: FastBoard, idx: int, color: int) -> int:
    r, c = divmod(idx, BOARD_N)
    edge_distance = min(r, c, BOARD_N - 1 - r, BOARD_N - 1 - c)
    score = 110 * CENTER_WEIGHT[idx] + 22 * edge_distance

    own_adjacent = 0
    own_near = 0
    enemy_lane = 0
    enemy_near = 0
    friendly_lane = 0

    for other, value in enumerate(board.cells):
        if value == EMPTY:
            continue
        other_color = FastBoard.val_color(value)
        orow, ocol = divmod(other, BOARD_N)
        dist = abs(r - orow) + abs(c - ocol)

        if other_color == color:
            if dist == 1:
                own_adjacent += 1
            elif dist == 2:
                own_near += 1
            if (r == orow or c == ocol) and 2 <= dist <= 3:
                friendly_lane += 1
            continue

        if dist == 2:
            enemy_near += 1
        if (r == orow or c == ocol) and 2 <= dist <= 3:
            enemy_lane += 1

    score += 74 * own_adjacent + 31 * own_near + 18 * friendly_lane
    if color == COLOR_BLUE:
        score -= 14 * enemy_lane + 6 * enemy_near
    else:
        score -= 44 * enemy_lane + 18 * enemy_near
    score += _friendly_box_bonus(board, idx, color)

    # Keep new stacks away from the rim unless the center is already taken.
    if r in (0, BOARD_N - 1) or c in (0, BOARD_N - 1):
        score -= 90

    return score


def _friendly_box_bonus(board: FastBoard, idx: int, color: int) -> int:
    r, c = divmod(idx, BOARD_N)
    best = 0

    for top in (r - 1, r):
        if top < 0 or top >= BOARD_N - 1:
            continue
        for left in (c - 1, c):
            if left < 0 or left >= BOARD_N - 1:
                continue

            own = 0
            blocked = False
            box = (
                top * BOARD_N + left,
                top * BOARD_N + left + 1,
                (top + 1) * BOARD_N + left,
                (top + 1) * BOARD_N + left + 1,
            )
            for cell in box:
                if cell == idx:
                    own += 1
                    continue

                value = board.cells[cell]
                if value == EMPTY:
                    continue
                if FastBoard.val_color(value) != color:
                    blocked = True
                    break
                own += 1

            if not blocked:
                best = max(best, own)

    if color == COLOR_BLUE:
        if best >= 4:
            return -120
        if best == 3:
            return -45
        if best == 2:
            return 8
        return 0
    
    if best >= 4:
        return 150
    if best == 3:
        return 90
    if best == 2:
        return 36
    return 0


def _preference_rank(color: int) -> dict[int, int]:
    pref = RED_PREF if color == COLOR_RED else BLUE_PREF
    return {idx: rank for rank, idx in enumerate(pref)}
