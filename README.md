# Cascade AI Agent

**A competition-grade game-playing AI for Cascade, ranked 9th among 206 agents.**

![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Competition result](https://img.shields.io/badge/Competition-9th%20of%20206-1f6feb)
![Agent](https://img.shields.io/badge/Agent-Resource--aware%20search-44403c)

Cascade AI Agent is a complete adversarial game-playing system built for the
2026 Cascade AI Competition. It combines a fast reversible board, tactical
search, handcrafted evaluation, and strict resource management with an
interactive match arena for inspecting decisions and running repeatable games.

<p align="center">
  <img src="docs/assets/arena-overview.png" alt="Cascade Arena showing the AI agent playing against the Neural Teacher" width="100%">
</p>

<p align="center">
  <a href="#competition-challenge">Challenge</a> ·
  <a href="#what-i-built">My contribution</a> ·
  <a href="#technical-architecture">Architecture</a> ·
  <a href="#run-it-locally">Run locally</a>
</p>

## Arena demo

The local Arena supports AI-vs-AI, human-vs-AI, step-by-step inspection,
autoplay, evaluation tracking, move logs, and ten-match batches.

![Short demonstration of a Cascade Arena match](docs/assets/arena-demo.webp)

## Competition challenge

Cascade is a deterministic two-player strategy game played on an 8×8 board.
Players place stacks, then use three actions—`MOVE`, `EAT`, and `CASCADE`—to
merge, capture, split, and push pieces. A strong agent must reason about long
forcing sequences while remaining inside strict CPU-time and memory limits.

The implementation was designed around three practical requirements:

- **Return a legal move on time.** Every search iteration retains a safe
  fallback, and deadline checks can interrupt deeper work without losing it.
- **Search tactical positions deeply.** Move ordering, quiescence search, and
  transposition-table reuse focus computation on captures and cascades.
- **Stay within the memory budget.** Compact state, reversible moves, and a
  capped transposition table avoid rebuilding the board at every node.

## What I built

| System | Contribution |
| --- | --- |
| Competition agent | Iterative-deepening Negamax, Alpha-Beta pruning, aspiration windows, quiescence search, transposition tables, killer/history heuristics, and safe fallback selection |
| Fast game state | Compact board representation, encoded actions, Zobrist hashing, repetition tracking, and reversible apply/undo operations |
| Position evaluation | Material, mobility, capture pressure, stack risk, central control, edge exposure, tower structure, and cascade potential |
| Resource management | Dynamic per-turn CPU budgeting and bounded transposition-table memory |
| Opening strategy | Deterministic placement policy using central preference, support, lane safety, and opponent awareness |
| Cascade Arena | Responsive match dashboard, human and automated play, evaluation display, move history, and batch matches |
| Neural Teacher | Bundled local opponent model and browser worker integration used for comparison and visual analysis |

## Technical architecture

```mermaid
flowchart LR
    P[Current position] --> O{Placement phase?}
    O -->|Yes| B[Opening strategy]
    O -->|No| I[Iterative deepening]
    I --> N[Negamax + Alpha-Beta]
    N --> T[Transposition lookup]
    N --> M[Tactical move ordering]
    N --> Q[Quiescence search]
    T --> R[Last completed result]
    M --> R
    Q --> R
    B --> F[Legal action]
    R --> F
```

The core search lives in `agent/search.py`; `agent/fastboard.py` provides the
low-allocation state used by search; and `agent/evaluation.py` scores leaf
positions from the side-to-move perspective. Time and memory policies are kept
separate so resource constraints remain explicit and testable.

<details>
<summary><strong>Key search techniques</strong></summary>

- Iterative-deepening Negamax with Alpha-Beta pruning
- Aspiration windows around the previous completed score
- Depth-aware transposition entries with Zobrist hashing
- Quiescence search over forcing `EAT` and `CASCADE` actions
- Transposition, tactical, killer, history, capture, merge, and positional move ordering
- Dynamic time allocation based on phase, branching factor, and tactical density
- Deterministic legal fallback when the deadline is reached

</details>

## Tournament result

The final agent placed **9th out of 206 participating agents** in the 2026
Cascade AI Competition. The result came from the combined effect of tactical
stability, search efficiency, resource control, and domain-specific evaluation
rather than a heavyweight runtime or external machine-learning framework.

## Run it locally

### 1. Install

```bash
git clone https://github.com/ACUHKUMELBA/cascade-ai-agent.git
cd cascade-ai-agent
python -m venv .venv
```

Activate the environment and install the single runtime dependency:

```bash
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS or Linux
source .venv/bin/activate

python -m pip install -r requirements.txt
```

### 2. Launch the Arena

```bash
python battlefield_arena/server.py
```

Open [http://127.0.0.1:8787](http://127.0.0.1:8787). The Neural Teacher model
runs locally in the browser; match logs are written to the ignored `logs/`
directory.

### 3. Run a command-line match

```bash
python -m referee agent agent
```

<details>
<summary><strong>Useful referee options</strong></summary>

```bash
# Compact output
python -m referee agent agent --verbosity 1

# Slow the match down for inspection
python -m referee agent agent --wait 0.2

# Apply competition-style resource limits
python -m referee agent agent --time 180 --space 250

# Save a complete game trace
python -m referee agent agent --logfile game.log
```

</details>

<details>
<summary><strong>Game rules</strong></summary>

- The game begins with eight alternating placements, four per player. Each new
  stack has height three.
- `MOVE` shifts a stack one orthogonal cell or merges it with a friendly stack.
- `EAT` captures an adjacent opponent stack when the attacker is at least as tall.
- `CASCADE` splits a stack into tokens along one direction, recursively pushing
  occupied cells and removing pieces pushed beyond the board.
- A player wins when the opponent has no tokens. Threefold repetition, no legal
  action, or equal material at the 300-turn limit produces a draw.

</details>

<details>
<summary><strong>Repository map</strong></summary>

```text
agent/               Search, evaluation, board, move generation, and agent API
referee/             Match runner and game infrastructure
battlefield_arena/   Local Arena server and responsive dashboard
battlefield_page/    Bundled Neural Teacher browser assets and model weights
docs/assets/         README screenshots and demonstration media
```

</details>

## Limitations and next steps

- Add automated regression tests for move generation and apply/undo consistency.
- Publish reproducible search benchmarks and tournament match reports.
- Expose the principal variation and search diagnostics inside the Arena.
- Tune evaluation weights through controlled self-play experiments.

## Provenance

Core game rules and foundational action/type definitions were supplied by the
competition organisers. The agent strategy, search system, evaluation,
resource management, visualisation arena, Neural Teacher model, and integration
work were independently developed.
