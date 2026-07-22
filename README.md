# Cascade AI Agent

A competitive game-playing agent for **Cascade**, implemented in Python with
adversarial search, domain-specific evaluation, and resource-aware decision
making.

> **Tournament result:** 9th place among 206 participating agents.

## Overview

Cascade is a deterministic, two-player strategy game played on an 8×8 board.
The agent combines a lightweight opening strategy with iterative-deepening
Negamax search for the main play phase. It is designed to return a legal move
under strict CPU-time and memory limits while still searching tactical
positions deeply enough to identify captures, cascades, and forced outcomes.

The repository also includes a command-line game engine and an optional browser
arena for inspecting games interactively.

## Key Features

- Iterative-deepening Negamax search with Alpha-Beta pruning
- Aspiration windows around the previous iteration's score
- Zobrist hashing and a depth-aware transposition table
- Quiescence search over forcing `EAT` and `CASCADE` actions
- Move ordering using transposition-table moves, tactical scores, killer moves,
  history heuristics, captures, merges, and positional priorities
- Dynamic turn budgeting based on remaining time, branching factor, game phase,
  and tactical complexity
- Memory-aware transposition-table sizing and pruning
- Compact board representation with efficient apply/undo operations
- Handcrafted evaluation using material, mobility, capture pressure, stack risk,
  central control, edge exposure, tower structure, and cascade potential
- Deterministic, opponent-aware placement strategy
- Safe fallback move selection when search reaches its deadline
- Command-line matches and an interactive browser arena

## Search Pipeline

```text
Current position
      |
      v
Opening strategy (placement phase)
      |
      v
Iterative deepening
      |
      +--> Negamax + Alpha-Beta pruning
      |        |
      |        +--> Transposition-table lookup
      |        +--> Tactical and heuristic move ordering
      |        +--> Quiescence search at leaf nodes
      |
      v
Last fully completed result
      |
      v
Legal action returned before the deadline
```

## Game Rules

### Board and players

- Cascade is played by two players, Red and Blue, on an 8×8 board.
- A board cell may be empty or contain a stack belonging to one player.
- The height of a stack equals the number of tokens in that stack.

### Placement phase

- The placement phase lasts eight turns: four placements per player.
- Every newly placed stack has a height of three.
- The first stack may be placed on any empty cell.
- After the first placement, a new stack cannot be orthogonally adjacent to an
  opponent stack.

### Play phase

On each turn, a player chooses one legal action:

1. **MOVE** — move a stack by one orthogonal cell. Moving onto an empty cell
   relocates the stack; moving onto a friendly stack merges the two stacks.
2. **EAT** — capture an orthogonally adjacent opponent stack. The attacking
   stack must be at least as tall as the target stack and replaces it.
3. **CASCADE** — split a stack of height two or greater into single tokens along
   one cardinal direction. Occupied cells in the path are pushed recursively;
   stacks and tokens pushed beyond the board are removed.

### End conditions

- A player wins immediately when the opponent has no tokens remaining.
- The play phase is capped at 300 turns; the player with more tokens then wins.
- Threefold repetition results in a draw.
- A player having no legal action results in a draw.
- Equal token counts at the turn limit result in a draw.

## Agent Architecture

### Fast board representation

`agent/fastboard.py` stores the 8×8 position in a compact byte array. It tracks
token and stack counts incrementally and supports encoded actions, Zobrist
hashing, repetition detection, cloning, and reversible move application. Most
search branches use apply/undo rather than rebuilding the complete board.

### Adversarial search

`agent/search.py` performs iterative-deepening Negamax search with Alpha-Beta
pruning. Completed iterations provide stable fallback decisions if the next
depth is interrupted. The search also uses aspiration windows, a transposition
table, killer moves, history scores, and tactical move priorities to improve
pruning efficiency.

At nominal leaf nodes, quiescence search continues through forcing captures and
cascades to reduce horizon effects in unstable positions.

### Position evaluation

`agent/evaluation.py` scores a position from the side-to-move perspective. Its
features include:

- Material advantage
- Legal-move mobility
- Immediate capture opportunities and exposure
- Central control and edge risk
- Stack height and structural value
- Cascade potential
- Terminal wins, losses, and draws

### Opening strategy

`agent/opening_book.py` provides deterministic placement choices using central
preference, friendly support, lane safety, and opponent-aware positional
features. This avoids spending search time on routine opening placements.

### Resource management

`agent/time_manager.py` allocates search time using remaining CPU time,
branching factor, tactical density, game phase, and endgame complexity.
`agent/memory_manager.py` limits the transposition table according to the
available memory budget.

## Repository Structure

```text
cascade-ai-agent/
├── agent/                 # Search, evaluation, move generation and agent API
├── referee/               # Game rules, process management and CLI match runner
├── battlefield_arena/     # Local interactive browser arena
├── battlefield_page/      # Browser assets and bundled opponent resources
├── requirements.txt       # Python dependency list
├── .gitignore
└── README.md
```

## Requirements

- Python 3.10 or newer
- `websockets` (installed through `requirements.txt`)
- A modern web browser for the optional arena

No external machine-learning framework is required for the search-based Python
agent.

## Installation

### Windows PowerShell

```powershell
git clone https://github.com/ACUHKUMELBA/cascade-ai-agent.git
cd cascade-ai-agent

python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### macOS or Linux

```bash
git clone https://github.com/ACUHKUMELBA/cascade-ai-agent.git
cd cascade-ai-agent

python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Usage

### Verify the installation

```bash
python -m referee --help
```

### Run a command-line match

Run the agent against another instance of itself:

```bash
python -m referee agent agent
```

Useful options include:

```bash
# Compact output
python -m referee agent agent --verbosity 1

# Add a delay between turns for easier inspection
python -m referee agent agent --wait 0.2

# Set per-agent CPU-time and memory limits
python -m referee agent agent --time 180 --space 250

# Write the game trace to a log file
python -m referee agent agent --logfile game.log
```

Press `Ctrl+C` to stop a running match.

### Launch the browser arena

```bash
python battlefield_arena/server.py
```

Then open:

```text
http://127.0.0.1:8787
```

The arena supports human play, Python-agent matches, board visualization, move
history, and locally generated game logs. Runtime logs are written to `logs/`
and are excluded from version control.

## Design Constraints

The implementation is designed around bounded resources rather than unlimited
search:

- Search always retains the best result from the last completed depth.
- Deadline checks interrupt deeper iterations safely.
- A deterministic legal fallback is available if search cannot complete.
- The transposition table is capped and pruned to remain within its memory
  budget.
- Repetition-aware hashing prevents unsafe reuse of repeated positions.

These constraints make the agent suitable for tournament environments where an
illegal action, timeout, or memory violation results in an immediate loss.

## Tournament Performance

The final version ranked **9th out of 206 agents**. The result reflects the
combined effect of search efficiency, tactical stability, time management, and
domain-specific evaluation rather than reliance on heavyweight external
libraries.

## Future Improvements

- Automated regression tests for move generation and apply/undo consistency
- Benchmark suites for search depth, node throughput, and transposition-table
  hit rate
- Self-play tuning of evaluation weights
- Principal variation reporting and interactive search diagnostics
- Reproducible tournament scripts and performance reports
