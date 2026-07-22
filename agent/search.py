import time
from typing import Any

from .evaluation import WIN_SCORE, evaluate
from .move_features import score_cascade_move
from .fastboard import BOARD_SIZE, MOVE_CASCADE, MOVE_EAT, MOVE_MOVE, MOVE_PLACE, move_type, FastBoard
from .memory_manager import estimate_tt_limit
from .movegen import (
    estimate_position_complexity,
    generate_legal_moves,
    generate_tactical_moves,
    move_is_capture,
    move_src_dst,
    base_move_order_score,
)

BOUND_EXACT = 0
BOUND_LOWER = 1
BOUND_UPPER = 2

NEG_INF = -WIN_SCORE - 1
POS_INF = WIN_SCORE + 1


class SearchTimeout(Exception):
    """Raised when search should stop and return the last complete result."""


class _FallbackTimeManager:
    """Small local fallback so search.py remains runnable before time_manager.py exists."""

    def compute_turn_budget(
        self,
        board: FastBoard,
        time_remaining: float | None,
        complexity: float,
        legal_count: int | None = None,
    ) -> float:
        _ = legal_count

        if time_remaining is None:
            base = 0.7
        else:
            safe_remaining = max(0.05, time_remaining)
            base = min(1.2, max(0.08, safe_remaining * 0.025))

        phase_bonus = 0.6 if board.phase_is_play else 0.25
        return max(0.05, base * (1.0 + phase_bonus * complexity))

    def depth_cap(self, time_remaining: float | None, legal_count: int) -> int:
        if time_remaining is not None and time_remaining < 8:
            return 3
        if legal_count >= 60:
            return 3
        if legal_count >= 36:
            return 4
        return 5

    def emergency_mode(self, time_remaining: float | None) -> bool:
        return time_remaining is not None and time_remaining < 5

    def should_start_next_depth(
        self,
        remaining_budget: float,
        last_depth_seconds: float,
        completed_depth: int,
        next_depth: int,
        branching_factor: int,
    ) -> bool:
        if remaining_budget <= 0.02:
            return False
        if completed_depth <= 0 or next_depth <= 2:
            return True
        growth = 2.4 if branching_factor >= 28 else 1.8 if branching_factor >= 12 else 1.4
        return last_depth_seconds * growth * 1.25 + 0.02 <= remaining_budget

    def timeout_guard(self, deadline: float, nodes: int) -> bool:
        if nodes & 0x3F:
            return False
        return time.monotonic() >= deadline


class Searcher:
    """Negamax searcher with iterative deepening, alpha-beta, TT, and quiescence."""

    def __init__(self, time_manager: Any | None = None, space_limit_mb: float | None = None):
        self._tm = time_manager or _FallbackTimeManager()
        self._nodes = 0

        # key -> (depth, score, bound_type, best_move, age)
        self._tt = {}
        self._tt_limit = estimate_tt_limit(space_limit_mb)

        self._killer = {}
        self._history = [[0 for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)]

    @property
    def nodes(self) -> int:
        """Return nodes searched in the most recent choose_move call."""
        return self._nodes

    def choose_move(self, board: FastBoard, time_remaining: float | None = None) -> int:
        """Choose a move using iterative deepening within a turn budget."""
        legal = generate_legal_moves(board)
        if not legal:
            raise RuntimeError("No legal action available")
        if len(legal) == 1:
            return legal[0]

        self._nodes = 0
        complexity = estimate_position_complexity(board, legal)
        legal_count = len(legal)
        budget = self._compute_budget(board, time_remaining, complexity, legal_count)
        deadline = time.monotonic() + budget

        depth_cap = self._depth_cap(time_remaining, legal_count)
        if self._emergency_mode(time_remaining):
            depth_cap = min(depth_cap, 3)

        ordered = self._order_moves_for_search(
            board,
            legal,
            ply=0,
            tt_move=self._root_tt_move(board, legal),
        )

        best_move = ordered[0]
        best_score = NEG_INF
        completed_depth = 0
        last_depth_seconds = 0.0

        for depth in range(1, depth_cap + 1):
            if depth > 1 and not self._should_start_next_depth(
                deadline - time.monotonic(),
                last_depth_seconds,
                completed_depth,
                depth,
                legal_count,
            ):
                break

            depth_start = time.monotonic()
            try:
                depth_best, depth_score, depth_ordered = self._search_root_depth(
                    board,
                    ordered,
                    depth,
                    best_score,
                    deadline,
                )
            except SearchTimeout:
                break

            best_move = depth_best
            best_score = depth_score
            ordered = depth_ordered
            completed_depth = depth
            last_depth_seconds = time.monotonic() - depth_start

            if abs(best_score) >= WIN_SCORE - 256:
                break

        return best_move

    def _search_root_depth(
        self,
        board: FastBoard,
        ordered_moves: list[int],
        depth: int,
        prev_score: int,
        deadline: float,
    ) -> tuple[int, int, list[int]]:
        """Search one complete root depth, using aspiration windows for deeper depths."""
        if depth < 4 or prev_score <= NEG_INF // 2:
            return self._search_root_window(board, ordered_moves, depth, NEG_INF, POS_INF, deadline)

        delta = 400
        alpha = max(NEG_INF, prev_score - delta)
        beta = min(POS_INF, prev_score + delta)

        best_move, best_score, ranked = self._search_root_window(
            board,
            ordered_moves,
            depth,
            alpha,
            beta,
            deadline,
        )

        if best_score <= alpha or best_score >= beta:
            alpha = max(NEG_INF, prev_score - 2 * delta)
            beta = min(POS_INF, prev_score + 2 * delta)
            best_move, best_score, ranked = self._search_root_window(
                board,
                ordered_moves,
                depth,
                alpha,
                beta,
                deadline,
            )

        if best_score <= alpha or best_score >= beta:
            best_move, best_score, ranked = self._search_root_window(
                board,
                ordered_moves,
                depth,
                NEG_INF,
                POS_INF,
                deadline,
            )

        return best_move, best_score, ranked

    def _search_root_window(
        self,
        board: FastBoard,
        ordered_moves: list[int],
        depth: int,
        alpha: int,
        beta: int,
        deadline: float,
    ) -> tuple[int, int, list[int]]:
        """Search the root node under one alpha-beta window."""
        self._ensure_not_timeout(deadline)

        best_move = ordered_moves[0]
        best_score = NEG_INF
        alpha_orig = alpha
        beta_orig = beta
        alpha_work = alpha
        scored = []
        seen = set()

        for move in ordered_moves:
            self._ensure_not_timeout(deadline)
            score = self._search_child(board, move, depth, alpha_work, beta, deadline)
            scored.append((score, move))
            seen.add(move)

            if score > best_score:
                best_score = score
                best_move = move

            if score > alpha_work:
                alpha_work = score

            if alpha_work >= beta:
                self._record_killer(0, move)
                self._record_history(move, depth)
                break

        scored.sort(key=lambda item: (-item[0], item[1]))
        ranked = [move for _, move in scored]
        ranked.extend(move for move in ordered_moves if move not in seen)

        if board.current_repetition_count() < 2:
            self._tt_store(
                board.current_hash(),
                depth,
                best_score,
                self._bound_from_score(best_score, alpha_orig, beta_orig),
                best_move,
                board.play_turn_count + board.placement_count,
            )

        return best_move, best_score, ranked

    def _search_child(
        self,
        board: FastBoard,
        move: int,
        depth: int,
        alpha: int,
        beta: int,
        deadline: float,
    ) -> int:
        """Search one root child after applying a move."""
        if move_type(move) == MOVE_CASCADE:
            child = board.clone()
            child.apply(move)
            return -self._negamax(child, depth - 1, -beta, -alpha, 1, deadline)

        undo = board.apply(move)
        try:
            return -self._negamax(board, depth - 1, -beta, -alpha, 1, deadline)
        finally:
            board.undo(undo)

    def _negamax(
        self,
        board: FastBoard,
        depth: int,
        alpha: int,
        beta: int,
        ply: int,
        deadline: float,
    ) -> int:
        """Recursive negamax search with alpha-beta pruning."""
        self._nodes += 1
        if self._timeout_guard(deadline):
            raise SearchTimeout()

        if board.is_terminal():
            return evaluate(board, ply=ply, use_advanced=True)

        if depth <= 0:
            return self._quiescence(board, alpha, beta, 2, ply, deadline)

        alpha_orig = alpha
        beta_orig = beta
        key = board.current_hash()
        repetition_count = board.current_repetition_count()
        tt_allowed = repetition_count < 2

        tt_entry = self._tt_probe(key, depth) if tt_allowed else None
        tt_move = None
        if tt_entry is not None:
            _, tt_score, tt_bound, tt_best_move, _ = tt_entry
            tt_move = tt_best_move
            if tt_bound == BOUND_EXACT:
                return tt_score
            if tt_bound == BOUND_LOWER:
                alpha = max(alpha, tt_score)
            elif tt_bound == BOUND_UPPER:
                beta = min(beta, tt_score)
            if alpha >= beta:
                return tt_score

        legal = generate_legal_moves(board)
        if not legal:
            return evaluate(board, ply=ply, use_advanced=True)

        moves = self._order_moves_for_search(board, legal, ply=ply, tt_move=tt_move)
        best_move = moves[0]
        best_score = NEG_INF

        for move in moves:
            if move_type(move) == MOVE_CASCADE:
                child = board.clone()
                child.apply(move)
                score = -self._negamax(child, depth - 1, -beta, -alpha, ply + 1, deadline)
            else:
                undo = board.apply(move)
                try:
                    score = -self._negamax(board, depth - 1, -beta, -alpha, ply + 1, deadline)
                finally:
                    board.undo(undo)

            if score > best_score:
                best_score = score
                best_move = move

            if score > alpha:
                alpha = score

            if alpha >= beta:
                self._record_killer(ply, move)
                self._record_history(move, depth)
                break

        if tt_allowed:
            self._tt_store(
                key,
                depth,
                best_score,
                self._bound_from_score(best_score, alpha_orig, beta_orig),
                best_move,
                board.play_turn_count + board.placement_count,
            )

        return best_score

    def _quiescence(
        self,
        board: FastBoard,
        alpha: int,
        beta: int,
        qdepth: int,
        ply: int,
        deadline: float,
    ) -> int:
        """Search only forcing tactical moves at nominal leaf nodes."""
        self._nodes += 1
        if self._timeout_guard(deadline):
            raise SearchTimeout()

        if board.is_terminal():
            return evaluate(board, ply=ply, use_advanced=True)

        stand_pat = evaluate(board, ply=ply, use_advanced=False)
        if stand_pat >= beta:
            return stand_pat
        if stand_pat > alpha:
            alpha = stand_pat

        if qdepth <= 0:
            return stand_pat

        tactical = generate_tactical_moves(board)
        if not tactical:
            return stand_pat

        ordered = self._order_moves_for_search(board, tactical, ply=ply, tt_move=None)
        for move in ordered:
            if move_type(move) == MOVE_CASCADE and score_cascade_move(board, move) <= 0:
                continue

            if move_type(move) == MOVE_CASCADE:
                child = board.clone()
                child.apply(move)
                score = -self._quiescence(child, -beta, -alpha, qdepth - 1, ply + 1, deadline)
            else:
                undo = board.apply(move)
                try:
                    score = -self._quiescence(board, -beta, -alpha, qdepth - 1, ply + 1, deadline)
                finally:
                    board.undo(undo)

            if score >= beta:
                return score
            if score > alpha:
                alpha = score

        return alpha

    def _order_moves_for_search(
        self,
        board: FastBoard,
        moves: list[int],
        ply: int,
        tt_move: int | None,
    ) -> list[int]:
        """Order moves by TT/PV, tactical force, killer, history, and base score."""
        scored = [
            (self._score_move_for_search(board, move, ply, tt_move), move)
            for move in moves
        ]

        scored.sort(key=lambda item: (-item[0], item[1]))
        return [move for _, move in scored]

    def _score_move_for_search(
        self,
        board: FastBoard,
        move: int,
        ply: int,
        tt_move: int | None,
    ) -> int:
        score = base_move_order_score(board, move)
        m_type = move_type(move)

        if tt_move is not None and move == tt_move:
            score += 50_000_000

        if m_type == MOVE_EAT:
            score += self._capture_order_bonus(board, move)
        elif m_type == MOVE_CASCADE:
            local = score_cascade_move(board, move)
            if local > 0:
                score += 24_000_000 + int(local * 1_000)
            else:
                score += int(local * 100)
        elif m_type == MOVE_MOVE:
            merge_bonus = self._merge_order_bonus(board, move)
            if merge_bonus:
                score += merge_bonus

        killers = self._killer.get(ply, [])
        if m_type != MOVE_EAT and killers:
            if move == killers[0]:
                score += 14_000_000
            elif len(killers) > 1 and move == killers[1]:
                score += 13_000_000

        src, dst = move_src_dst(move)
        if 0 <= src < BOARD_SIZE and 0 <= dst < BOARD_SIZE and m_type != MOVE_EAT:
            score += self._history[src][dst]

        return score

    def _capture_order_bonus(self, board: FastBoard, move: int) -> int:
        src, dst = move_src_dst(move)
        if not (0 <= src < BOARD_SIZE and 0 <= dst < BOARD_SIZE):
            return 0

        src_value = board.cells[src]
        dst_value = board.cells[dst]
        if src_value == 0 or dst_value == 0:
            return 0

        attacker_height = FastBoard.val_height(src_value)
        target_height = FastBoard.val_height(dst_value)
        margin = attacker_height - target_height
        return 18_000_000 + 10_000 * target_height - 450 * max(0, margin)

    def _merge_order_bonus(self, board: FastBoard, move: int) -> int:
        src, dst = move_src_dst(move)
        if not (0 <= src < BOARD_SIZE and 0 <= dst < BOARD_SIZE):
            return 0

        src_value = board.cells[src]
        dst_value = board.cells[dst]
        if src_value == 0 or dst_value == 0:
            return 0
        if FastBoard.val_color(dst_value) != board.turn:
            return 0

        merged_height = FastBoard.val_height(src_value) + FastBoard.val_height(dst_value)
        return 18_000_000 + 5_000 * merged_height

    def _record_killer(self, ply: int, move: int):
        """Record a move that caused a beta cutoff at this depth."""
        if move_type(move) == MOVE_PLACE or move_is_capture(move):
            return

        slots = self._killer.setdefault(ply, [])
        if move in slots:
            slots.remove(move)
        slots.insert(0, move)
        del slots[2:]

    def _record_history(self, move: int, depth: int):
        """Reward a non-capture move that caused a deep cutoff."""
        if move_is_capture(move):
            return

        src, dst = move_src_dst(move)
        if not (0 <= src < BOARD_SIZE and 0 <= dst < BOARD_SIZE):
            return

        self._history[src][dst] += depth * depth
        if self._history[src][dst] > 200_000:
            self._history[src][dst] = 120_000

    def _tt_probe(self, key: int, depth: int) -> tuple[int, int, int, int, int] | None:
        """Look up a transposition table entry deep enough for this node."""
        entry = self._tt.get(key)
        if entry is None:
            return None
        if entry[0] < depth:
            return None
        return entry

    def _tt_store(self, key: int, depth: int, score: int, bound: int, best_move: int, age: int):
        """Store a transposition table entry."""
        old = self._tt.get(key)
        if old is None or depth >= old[0]:
            self._tt[key] = (depth, score, bound, best_move, age)
        self._prune_tt_if_needed()

    def _bound_from_score(self, score: int, alpha_orig: int, beta_orig: int) -> int:
        """Classify a search result as exact, lower bound, or upper bound."""
        if score <= alpha_orig:
            return BOUND_UPPER
        if score >= beta_orig:
            return BOUND_LOWER
        return BOUND_EXACT

    def _root_tt_move(self, board: FastBoard, legal: list[int]) -> int | None:
        entry = self._tt.get(board.current_hash())
        if entry is None:
            return None
        move = entry[3]
        if move in legal:
            return move
        return None

    def _prune_tt_if_needed(self):
        """Prune a batch of TT entries if the table exceeds its size limit."""
        if len(self._tt) <= self._tt_limit:
            return

        remove_count = max(1, int(self._tt_limit * 0.25))
        candidate_count = min(len(self._tt), max(256, remove_count * 4))
        candidates = []

        for i, (key, entry) in enumerate(self._tt.items()):
            if i >= candidate_count:
                break
            depth, _, _, _, age = entry
            candidates.append((depth, age, key))

        candidates.sort()
        for _, _, key in candidates[:remove_count]:
            self._tt.pop(key, None)

    def _ensure_not_timeout(self, deadline: float):
        """Immediate wall-clock timeout check."""
        if time.monotonic() >= deadline:
            raise SearchTimeout()

    def _compute_budget(
        self,
        board: FastBoard,
        time_remaining: float | None,
        complexity: float,
        legal_count: int,
    ) -> float:
        if hasattr(self._tm, "turn_budget"):
            return float(self._tm.turn_budget(board, time_remaining, complexity, legal_count))
        if hasattr(self._tm, "compute_turn_budget"):
            return float(self._tm.compute_turn_budget(board, time_remaining, complexity, legal_count))
        return _FallbackTimeManager().compute_turn_budget(board, time_remaining, complexity, legal_count)

    def _depth_cap(self, time_remaining: float | None, legal_count: int) -> int:
        if hasattr(self._tm, "depth_limit"):
            return int(self._tm.depth_limit(time_remaining, legal_count))
        if hasattr(self._tm, "depth_cap"):
            return int(self._tm.depth_cap(time_remaining, legal_count))
        return _FallbackTimeManager().depth_cap(time_remaining, legal_count)

    def _emergency_mode(self, time_remaining: float | None) -> bool:
        if hasattr(self._tm, "emergency_mode"):
            return bool(self._tm.emergency_mode(time_remaining))
        return time_remaining is not None and time_remaining < 8.0

    def _timeout_guard(self, deadline: float) -> bool:
        if hasattr(self._tm, "time_to_stop"):
            return bool(self._tm.time_to_stop(deadline, self._nodes))
        if hasattr(self._tm, "timeout_guard"):
            return bool(self._tm.timeout_guard(deadline, self._nodes))
        return _FallbackTimeManager().timeout_guard(deadline, self._nodes)

    def _should_start_next_depth(
        self,
        remaining_budget: float,
        last_depth_seconds: float,
        completed_depth: int,
        next_depth: int,
        branching_factor: int,
    ) -> bool:
        if hasattr(self._tm, "continue_deepening"):
            return bool(
                self._tm.continue_deepening(
                    remaining_budget,
                    last_depth_seconds,
                    completed_depth,
                    next_depth,
                    branching_factor,
                )
            )
        if hasattr(self._tm, "should_start_next_depth"):
            return bool(
                self._tm.should_start_next_depth(
                    remaining_budget,
                    last_depth_seconds,
                    completed_depth,
                    next_depth,
                    branching_factor,
                )
            )
        return _FallbackTimeManager().should_start_next_depth(
            remaining_budget,
            last_depth_seconds,
            completed_depth,
            next_depth,
            branching_factor,
        )
    