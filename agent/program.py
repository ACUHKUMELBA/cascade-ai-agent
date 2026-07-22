# COMP30024 Artificial Intelligence, Semester 1 2026
# Project Part B: Game Playing Agent

from referee.game import PlayerColor, Action

from .fastboard import COLOR_BLUE, COLOR_RED, FastBoard, from_external, to_external
from .movegen import base_move_order_score, generate_legal_moves
from .opening_book import choose_placement_move
from .search import SearchTimeout, Searcher
from .time_manager import TimeManager


class Agent:
    """
    This class is the entry point for the Cascade agent.

    The referee instantiates this class once for each player. The agent keeps
    an internal FastBoard state, chooses actions using an opening book during
    the placement phase, and then uses adversarial search during the play phase.
    """

    def __init__(self, color: PlayerColor, **referee: dict):
        """
        This constructor method runs when the referee instantiates the agent.
        Any setup and/or precomputation should be done here.
        """
        self._color = color
        self._turn_count = 0

        self._color_idx = self._player_to_index(color)
        self._board = FastBoard()

        self._time_manager = TimeManager()
        self._searcher = Searcher(
            self._time_manager,
            space_limit_mb=self._read_space_limit(referee),
        )

    @staticmethod
    def _player_to_index(color: PlayerColor) -> int:
        """Convert the referee colour enum into the internal colour index."""
        return COLOR_BLUE if color == PlayerColor.BLUE else COLOR_RED

    @staticmethod
    def _read_space_limit(referee: dict) -> float | None:
        """Read the memory limit supplied by the referee, if available."""
        value = referee.get("space_limit")
        return float(value) if isinstance(value, (int, float)) else None

    @staticmethod
    def _read_time_left(referee: dict) -> float | None:
        """Read the remaining CPU time supplied by the referee, if available."""
        value = referee.get("time_remaining")
        return float(value) if isinstance(value, (int, float)) else None

    def _set_turn(self, color_idx: int):
        """Ensure the internal board has the expected side to move."""
        if self._board.turn != color_idx:
            self._board.turn = color_idx

    def _best_fallback_move(self, legal_moves: list[int]) -> int:
        """Choose a safe static move if search fails or times out."""
        return max(
            legal_moves,
            key=lambda move: (
                base_move_order_score(self._board, move),
                -move,
            ),
        )

    def _search_move(self, time_left: float | None) -> int:
        """Choose a move using adversarial search, with a safe fallback."""
        try:
            return self._searcher.choose_move(self._board, time_left)
        except (SearchTimeout, RuntimeError, ValueError):
            legal_moves = generate_legal_moves(self._board)
            return self._best_fallback_move(legal_moves)

    def _choose_move(self, referee: dict) -> int:
        """Choose one legal internal move for the current turn."""
        self._set_turn(self._color_idx)

        legal_moves = generate_legal_moves(self._board)
        if not legal_moves:
            raise RuntimeError("Agent has no legal move to play.")

        opening_placement = choose_placement_move(
            self._board,
            self._color_idx,
            legal_moves,
        )
        if opening_placement is not None:
            return opening_placement

        return self._search_move(self._read_time_left(referee))

    def action(self, **referee: dict) -> Action:
        """
        This method is called by the referee each time it is the agent's turn
        to take an action. It must always return an action object.
        """
        move = self._choose_move(referee)
        return to_external(move)

    def update(self, color: PlayerColor, action: Action, **referee: dict):
        """
        This method is called by the referee after a player has taken their
        turn. It updates the agent's internal game state.
        """
        if color == self._color:
            self._turn_count += 1

        self._set_turn(self._player_to_index(color))

        move = from_external(action)
        self._board.apply_move(move)