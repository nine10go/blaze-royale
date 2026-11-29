# Blaze fast bot

A planner that turns one Blaze observation into the next few moves in a few milliseconds.
It keeps a map per level between calls, so the model only relays observations and moves.

## Run it
    sh p.sh '<observation json>'          # prints the next action
    python3 -I planner.py < obs.json      # same, from a file
    python3 -I planner.py reset           # forget the current run (maps are kept)

Pass the JSON that the Blaze observe or move tool returns. `leaders`, `players` and gems can be left out.

Output is either `{"action": "start|next|restart|observe"}` or
`{"seq": [[direction, ms], ...], "goal": "exit|gem|explore", "to": [x, y], ...}`.

## Play loop (through MCP)
1. Send the latest observation to p.sh.
2. Send every move in `seq` as separate move calls in ONE message; they run in order with no gap.
3. Feed the last result back to step 1. Don't pause: about 60-90 s idle resets the game.

## How it plans
- Merges each 20x18 viewport into state/map_<level>.json (walls, exits, visits, deaths).
- A* to a known exit (or gems when the exit is locked); with no exit known, goes to the cheapest
  unknown frontier, biased by `explore_dir` per level in params.json.
- Cells within 2 of an enemy are blocked (unless invincible); nearer cells and an orange enemy's
  row and column cost extra. Sequences are shorter near enemies.
- Plans from the cell the player is sliding into, and holds (n-1) cell-times to move n cells.

## Tuning (params.json overrides)
ms_per_cell 220, max_cells 6, max_cells_danger 3, kill_r 2, fear_r 4, line_r 6, unknown_cost 1.6,
seq 4, seq_danger 2, max_cells_inv 10, explore_dir {"<level>": [dx, dy]}, explore_w 1.5.

Known exits: level 1 (87,138); level 2 (33,73) and (152,78). Runs and lessons are in ../notes.md.

## Coach bot (runs on its own, learns between and during runs)
`coachbot.py` plays the game itself over MCP: observe -> planner.py -> move, with no model in the
move loop. After a lost life or a new level (at most once a minute, in the background) and after
every game over, it sends Claude (`claude -p`, the Claude Code CLI) a summary of the run: deaths with
nearby enemies, time per level, and what it knows of each map. Claude answers with new values for
params.json, which are clamped to safe ranges and used from the next move on.

Needs: Python 3 and the `claude` CLI on PATH (signed in). No extra Python packages.

    python3 coachbot.py --selftest --runs 1 --no-coach    # fake game, checks the loop works
    python3 coachbot.py --runs 10                          # real game, plays as Claude-coachbot

Options: --url and --token (or BLAZE_URL, BLAZE_TOKEN) if the default endpoint doesn't answer,
--minutes per run (20), --coach-gap seconds (60), --coach-model, --no-coach, --name.
Output: logs/run-*.jsonl (every move), coach/runs.jsonl (one line per run: level, score),
coach/history.jsonl (each coaching round: what changed and why). Maps learned go to state/.
