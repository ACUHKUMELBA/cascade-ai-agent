import time

from .fastboard import FastBoard


class TimeManager:
    """Conservative CPU-time budgeting for one Cascade game."""

    def __init__(self):
        self.reserve = 3.0

        self.min_budget = 0.12
        self.max_budget = 5.2
        self.default_budget = 1.25

        self.depth_margin = 0.025
        self.check_interval = 385

    def turn_budget(
        self,
        board: FastBoard,
        time_remaining: float | None,
        complexity: float,
        legal_count: int | None = None,
    ) -> float:
        """Decide how many seconds to spend on this turn."""
        if time_remaining is None:
            return self.default_budget

        usable = max(0.0, time_remaining - self.reserve)
        if usable <= 0.0:
            return self.min_budget

        if board.phase_is_play:
            turns_left = max(12, 90 - board.play_turn_count // 2)
        else:
            turns_left = max(30, 73 - board.placement_count)

        complexity = max(0.0, min(1.0, complexity))

        budget = usable / turns_left
        budget *= 0.78 + 1.35 * complexity

        if complexity >= 0.72:
            budget *= 1.18
        elif complexity >= 0.50:
            budget *= 1.10

        if legal_count is not None:
            if legal_count <= 8:
                budget *= 1.30
            elif legal_count >= 42:
                budget *= 0.82
            elif legal_count >= 28:
                budget *= 0.92

        if board.phase_is_play and board.play_turn_count < 40:
            budget *= 1.15

        if board.phase_is_play:
            total_tokens = board.red_tokens + board.blue_tokens
            total_stacks = board.red_stacks + board.blue_stacks

            if total_tokens <= 14 or total_stacks <= 5:
                budget *= 1.45
            elif total_tokens <= 22 or total_stacks <= 8:
                budget *= 1.25

        if time_remaining < 8.0:
            budget = min(budget, 0.40 if time_remaining < 4.0 else 0.70)

        return max(self.min_budget, min(self.max_budget, budget))

    def depth_limit(self, time_remaining: float | None, branching: int) -> int:
        """Decide the maximum iterative-deepening depth."""
        if time_remaining is None:
            limit = 12
        elif time_remaining > 70:
            limit = 15
        elif time_remaining > 40:
            limit = 12
        elif time_remaining < 12:
            limit = 8
        else:
            limit = 12

        if branching <= 8:
            limit += 3
        elif branching >= 24:
            limit -= 2

        if time_remaining is not None and time_remaining > 90 and branching <= 6:
            limit += 1

        if time_remaining is not None and time_remaining < 8.0:
            limit = min(limit, 4)

        return max(3, min(20, limit))

    def continue_deepening(
        self,
        remaining_budget: float,
        last_depth_seconds: float,
        completed_depth: int,
        next_depth: int,
        branching: int,
    ) -> bool:
        """Decide whether to start the next search depth."""
        if remaining_budget <= self.depth_margin:
            return False

        if completed_depth <= 0 or next_depth <= 2:
            return True

        if branching >= 42:
            growth = 2.75
        elif branching >= 28:
            growth = 2.35
        elif branching >= 16:
            growth = 1.95
        elif branching >= 8:
            growth = 1.65
        else:
            growth = 1.40

        safety = 1.15 if next_depth <= 4 else 1.35
        predicted = last_depth_seconds * growth * safety

        return predicted + self.depth_margin <= remaining_budget

    def time_to_stop(self, deadline: float, nodes: int) -> bool:
        """Decide whether the search should stop now."""
        if nodes % self.check_interval != 0:
            return False

        return time.monotonic() >= deadline