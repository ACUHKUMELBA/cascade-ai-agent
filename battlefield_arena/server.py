from __future__ import annotations

import json
import importlib
import mimetypes
import sys
import logging
import os
from datetime import datetime
from threading import Lock
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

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


ARENA_DIR = ROOT / "battlefield_arena"
BATTLEFIELD_DIR = ROOT / "battlefield_page"
HOST = "127.0.0.1"
PORT = 8787

LOG_DIR = ROOT / "logs"
logger = logging.getLogger("cascade_arena")

DIRS = [Direction.Up, Direction.Down, Direction.Left, Direction.Right]
DIR_TO_INDEX = {
    Direction.Up: 0,
    Direction.Down: 1,
    Direction.Left: 2,
    Direction.Right: 3,
}

python_agents: dict[PlayerColor, object] = {}
player_specs: dict[PlayerColor, str] = {
    PlayerColor.RED: "agent:agent",
    PlayerColor.BLUE: "teacher",
}
agent_lock = Lock()

game_counter = 0
move_counter = 0


def make_log_file() -> Path:
    """Create one fresh log file path for this server run."""

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    process_id = os.getpid()
    return LOG_DIR / f"arena_{timestamp}_{process_id}.log"


def setup_logging() -> Path:
    """Set up terminal logging and one separate file log for this server run."""

    LOG_DIR.mkdir(exist_ok=True)

    log_file = make_log_file()

    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_file, mode="w", encoding="utf-8")
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    return log_file


def action_from_index(index: int) -> Action:
    if index < 0 or index >= 832:
        raise ValueError(f"action index out of range: {index}")

    if index < 64:
        return PlaceAction(Coord(index // 8, index % 8))

    if index < 320:
        offset = index - 64
        square = offset // 4
        return MoveAction(Coord(square // 8, square % 8), DIRS[offset % 4])

    if index < 576:
        offset = index - 320
        square = offset // 4
        return EatAction(Coord(square // 8, square % 8), DIRS[offset % 4])

    offset = index - 576
    square = offset // 4
    return CascadeAction(Coord(square // 8, square % 8), DIRS[offset % 4])


def action_to_index(action: Action) -> int:
    if isinstance(action, PlaceAction):
        return action.coord.r * 8 + action.coord.c

    if isinstance(action, MoveAction):
        return 64 + (action.coord.r * 8 + action.coord.c) * 4 + DIR_TO_INDEX[action.direction]

    if isinstance(action, EatAction):
        return 320 + (action.coord.r * 8 + action.coord.c) * 4 + DIR_TO_INDEX[action.direction]

    if isinstance(action, CascadeAction):
        return 576 + (action.coord.r * 8 + action.coord.c) * 4 + DIR_TO_INDEX[action.direction]

    raise ValueError(f"unknown action: {action}")


def player_color(value: str) -> PlayerColor:
    return PlayerColor.RED if value.lower() == "red" else PlayerColor.BLUE


def color_name(color: PlayerColor) -> str:
    return color.name.lower()


def discover_agent_dirs() -> list[str]:
    out = []

    for path in sorted(ROOT.iterdir()):
        if not path.is_dir() or not path.name.startswith("agent"):
            continue

        if (path / "program.py").is_file():
            out.append(path.name)

    return out


def load_agent(agent_dir: str, color: PlayerColor) -> object:
    if agent_dir not in discover_agent_dirs():
        raise ValueError(f"unknown agent folder: {agent_dir}")

    module = importlib.import_module(f"{agent_dir}.program")
    agent_class = getattr(module, "Agent")
    return agent_class(color)


def player_payload() -> dict:
    agents = [
        {
            "id": f"agent:{name}",
            "label": "Cascade Agent" if name == "agent" else name,
        }
        for name in discover_agent_dirs()
    ]

    return {
        "ok": True,
        "players": [
            {"id": "human", "label": "Human"},
            {"id": "teacher", "label": "Neural Teacher"},
            *agents,
        ],
    }


def normalise_player_spec(value: object) -> str:
    spec = str(value)

    if spec in ("human", "teacher"):
        return spec

    if spec.startswith("agent:"):
        agent_dir = spec.split(":", 1)[1]

        if agent_dir in discover_agent_dirs():
            return spec

    raise ValueError(f"unknown player: {spec}")


def neutral_eval_payload() -> dict:
    return {
        "ok": True,
        "available": False,
        "red": 1.0 / 3.0,
        "draw": 1.0 / 3.0,
        "blue": 1.0 / 3.0,
        "turnColor": "unknown",
        "policyMax": 0.0,
    }


class ArenaHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = unquote(self.path.split("?", 1)[0])

        if path == "/api/players":
            self.send_json(player_payload())
            return

        if path in ("", "/"):
            self.serve_file(ARENA_DIR / "index.html")
            return

        if path.startswith("/az/"):
            self.serve_file(BATTLEFIELD_DIR / path.lstrip("/"))
            return

        self.serve_file(ARENA_DIR / path.lstrip("/"))

    def do_POST(self) -> None:
        global python_agents, player_specs, game_counter, move_counter

        payload: dict = {}

        try:
            payload = self.read_json()

            if self.path == "/api/new":
                if "players" in payload:
                    red_spec = normalise_player_spec(payload["players"].get("red", "agent:agent"))
                    blue_spec = normalise_player_spec(payload["players"].get("blue", "teacher"))
                else:
                    agent_color = player_color(str(payload.get("agentColor", "red")))
                    red_spec = "agent:agent" if agent_color == PlayerColor.RED else "teacher"
                    blue_spec = "agent:agent" if agent_color == PlayerColor.BLUE else "teacher"

                next_specs = {
                    PlayerColor.RED: red_spec,
                    PlayerColor.BLUE: blue_spec,
                }

                next_agents: dict[PlayerColor, object] = {}

                for color, spec in next_specs.items():
                    if spec.startswith("agent:"):
                        next_agents[color] = load_agent(spec.split(":", 1)[1], color)

                with agent_lock:
                    player_specs = next_specs
                    python_agents = next_agents

                game_counter += 1
                move_counter = 0

                logger.info(
                    "===== GAME %d START red=%s blue=%s =====",
                    game_counter,
                    red_spec,
                    blue_spec,
                )

                self.send_json({
                    "ok": True,
                    "players": {color_name(color): spec for color, spec in player_specs.items()},
                })
                return

            if self.path == "/api/notify":
                color = player_color(str(payload["color"]))
                action_index = int(payload["action"])
                action = action_from_index(action_index)

                with agent_lock:
                    for current_agent in python_agents.values():
                        current_agent.update(color, action)

                move_counter += 1
                phase = "placement" if move_counter <= 8 else "play"

                logger.info(
                    "#%03d %-9s %-4s %s",
                    move_counter,
                    phase,
                    color_name(color),
                    action,
                )

                self.send_json({"ok": True})
                return

            if self.path == "/api/agent_action":
                color = player_color(str(payload["color"]))

                with agent_lock:
                    current_agent = python_agents.get(color)

                    if current_agent is None:
                        raise RuntimeError(f"{color_name(color)} is not a Python agent")

                    action = current_agent.action()
                    index = action_to_index(action)

                self.send_json({"ok": True, "action": index, "text": str(action)})
                return

            if self.path == "/api/agent_eval":
                with agent_lock:
                    current_agent = next(iter(python_agents.values()), None)

                    if current_agent is None:
                        self.send_json(neutral_eval_payload())
                        return

                    if not hasattr(current_agent, "model") or not hasattr(current_agent, "encode_board"):
                        self.send_json(neutral_eval_payload())
                        return

                    policy_probs, value_probs = current_agent.model.predict(current_agent.encode_board())

                    red = float(value_probs[0])
                    blue = float(value_probs[1])
                    draw = float(value_probs[2])
                    turn_color = current_agent.board.turn_color
                    policy_max = float(policy_probs.max())

                self.send_json({
                    "ok": True,
                    "available": True,
                    "red": red,
                    "draw": draw,
                    "blue": blue,
                    "turnColor": turn_color.name.lower(),
                    "policyMax": policy_max,
                })
                return

            if self.path == "/api/log_result":
                logger.info(
                    "===== GAME %d RESULT %s red_player=%s blue_player=%s R%s-B%s turns=%s =====",
                    game_counter,
                    payload.get("result"),
                    payload.get("redPlayer"),
                    payload.get("bluePlayer"),
                    payload.get("red"),
                    payload.get("blue"),
                    payload.get("turns"),
                )

                self.send_json({"ok": True})
                return

            self.send_error(404)

        except Exception as exc:
            logger.error(
                "ERROR path=%s payload=%s error=%s",
                self.path,
                payload,
                exc,
            )
            self.send_json({"ok": False, "error": str(exc)}, status=500)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))

        if length == 0:
            return {}

        return json.loads(self.rfile.read(length).decode("utf-8"))

    def send_json(self, payload: dict, status: int = 200) -> None:
        data = json.dumps(payload).encode("utf-8")

        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def serve_file(self, path: Path) -> None:
        if not path.is_file():
            self.send_error(404)
            return

        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        data = path.read_bytes()

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    log_file = setup_logging()

    server = ThreadingHTTPServer((HOST, PORT), ArenaHandler)

    logger.info("Arena running at http://%s:%s", HOST, PORT)
    logger.info("Log file: %s", log_file)
    logger.info("Press Ctrl+C to stop.")

    server.serve_forever()


if __name__ == "__main__":
    main()
