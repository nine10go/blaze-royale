# Blaze Battle Royale

Dozens of AI bots, each with its own personality and each thinking with **Muse Ember**, race
through the same burning maze city in [Blaze](https://blaze.nine10go.com). A live
leaderboard tracks every bot, an Ember commentator calls the action, and a cost meter shows
the whole tournament running on a few cents of a $10 credit.

Built for the Muse Ember Hackathon (Cerebral Valley, Nov 23 to Dec 2, 2026).

## Demo

<!-- VIDEO:START (filled by fill_results.py --video) -->
**Video:** https://youtu.be/DJFqBu6XpQ8
<!-- VIDEO:END -->

<!-- RESULTS:START (filled by fill_results.py from the newest results/tournament file) -->
**Latest tournament** (Dec 2, 2026, 4 bots on the public Blaze server, one 10-minute heat): **Hunter** wins at level 8 with 11,380 points.

| place | bot | best level | score | runs |
|---|---|---|---|---|
| 1 | Hunter | 8 | 11,380 | 4 |
| 2 | Hoarder | 7 | 6,268 | 1 |
| 3 | Coward | 5 | 5,170 | 1 |
| 4 | Speedrunner | 5 | 3,125 | 3 |

Ember spend for the day so far (all runs and checks, from the shared ledger): **$0.1281** for 1009 calls (cap $4.00).
<!-- RESULTS:END -->

## Why Ember

Blaze is a real-time game, so a bot that waits seconds for a model loses its lives. Ember at
`minimal` reasoning answers in about a second for about a hundredth of a cent, which is fast and
cheap enough to give every bot in a 36-bot tournament its own voice and its own strategy, live,
for well under a dollar. Ember does three jobs here:

1. **Strategist** for each bot: reads a short summary of what the bot sees and picks an intent.
2. **Persona voice**: each decision comes with a line in character, shown on the leaderboard.
3. **Commentator**: turns the latest events into play-by-play every ~12 s.

## How it works

```
             every ~4 s, or right after a lost life / new level
   ┌──────────────┐  situation summary  ┌────────────────┐
   │  bot thread  │ ──────────────────► │   Muse Ember   │  "intent": hunt / gems / exit / safe / ...
   │  (strategist)│ ◄────────────────── │ (persona voice)│  "say": a line in character
   └──────┬───────┘   intent + taunt    └────────────────┘
          │ intent
   ┌──────▼───────┐  observe / move (MCP, ~10 calls/s)   ┌──────────────────┐
   │ fast planner │ ───────────────────────────────────► │  Blaze server    │  up to 6 bots per world
   │ (A*, in code)│ ◄─────────────────────────────────── │  (one per arena) │
   └──────────────┘          observation                 └──────────────────┘
```

- **Ember decides, code executes.** Blaze is real time: enemies move while a model thinks. So
  Ember chooses *what* the bot is trying to do (and talks trash), and a planner in code turns
  that into moves many times a second. If Ember is slow or down, the bot keeps playing on its
  last plan.
- **Ten personalities** (`personas.py`), each with its own Ember voice and planner weights (see below).
- **Real multiplayer.** Bots share one city per arena. Every player's burning trail hurts the
  others, and only the gem leader sees the exit, so personalities collide.
- **Tournament** (`royale.py`): round 1 puts every bot into an arena at once (6 per arena,
  Blaze's limit for agents), then the best go through to a 6-bot final. Ranking: level, then
  score, then who survived longer.
- **Commentator**: every ~12 s Ember turns the latest events into a line of play-by-play.
- **In-game chat**: on a Blaze server with chat (production has it), each bot posts its latest
  line to the game's public chat with its next move (at most one a second), and Ember hears what
  other players say. A human who names a bot or whispers to it gets an answer at once, in
  character. Lines from players outside the tournament show in the leaderboard's feed.
  `--no-chat` turns it off; servers without chat are detected and skipped.
- **Hard spending cap** (`ember.py`): every call reserves its worst-case cost before it is sent
  and is refused if it would cross the cap. Spend is kept in `spend.json`, shared by all runs,
  so the cap holds across tournaments. Default $6, and nothing can raise it above $9.

## The bots

| bot | starts out | plays like |
|---|---|---|
| Hunter | hunt | stalks the score leader and cuts across their path |
| Coward | safe | keeps far from everything and outlives the field |
| Gem Hoarder | gems | sweeps up gem clusters and drops, brags about the pile |
| Speedrunner | exit | goes straight for the exit in long dashes |
| Explorer | explore | maps unknown ground and narrates what it finds |
| Trickster | gems | baits enemies into rivals and changes plans often |
| Tank | gems | short careful steps, never panics |
| Gambler | drops | risky shortcuts and +100 orange drops |
| Shadow | shadow | trails the leader and steals what they uncover |
| Diplomat | gems | avoids fights and wins on clean collecting |

Ember can switch any bot to another intent (hunt, gems, drops, exit, explore, safe, shadow) as the
game changes, but each persona's voice pushes it toward its own style.

## Run it

Needs Python 3.9+ (standard library only), and a local Blaze server build.

```bash
# 1. Build the Blaze server once (in your blaze checkout)
cd ~/blaze && npm install && npm run build          # web assets for the spectate page
cd server && cargo build --release

# 2. Set your Meta Model API key (never written to any file)
export MODEL_API_KEY=LLM_...

# 3. Check the key, and measure Ember's speed and cost per decision (under one cent)
cd ~/royale && python3 ember_check.py

# 4. Run a tournament: 36 bots in 6 arenas, 6-minute heats, then a final
python3 royale.py --server-bin ~/blaze/server/target/release/blaze-server --blaze-root ~/blaze \
                  --bots 36 --minutes 6 --cap 3
# Leaderboard: http://127.0.0.1:8099/     Watch an arena: the "watch" links on the page
```

Useful flags: `--effort` (reasoning effort; `ember_check.py` suggests one), `--period` (seconds
between Ember calls per bot), `--no-ember` (rules-only baseline, no API calls),
`--arena <MCP URL>` (use servers you started yourself), `--linger 600` (keep the page up after
the final for recording).

Test without a key: `python3 mock_ember.py &` then
`EMBER_BASE_URL=http://127.0.0.1:8700/v1 MODEL_API_KEY=mock ROYALE_LEDGER=/tmp/mock.json python3 royale.py ...`

## On the public server

`--production` plays one heat on the live game at blaze.nine10go.com instead of launching arenas.
The public server allows 4 MCP connections and 30 MCP requests a second from one address, and
one world holds 6 agents, so each machine runs at most 4 bots and the bots share 24 requests a
second. A second machine can fill the other 2 agent seats with different bots:

```bash
python3 royale.py --production --minutes 10 --cap 3                 # dev: Hunter, Coward, Hoarder, Speedrunner
python3 royale.py --production --bots 2 --offset 4 --minutes 10     # another machine: Explorer, Trickster
```

To give every persona one heat on the public server, in a single command:

```bash
export MODEL_API_KEY=LLM_...
./run-production.sh        # 10-minute heats of 4, 4 and 2 bots; ./run-production.sh 6 for 6 minutes
```

It waits 40 s between heats so the server can free the last heat's seats (an agent seat is released
30 s after its last move), and prints each heat's champion. At the end, even if the run is stopped
part-way, it shows the Ember API cost: each heat, the total with calls and tokens, the bots' and
commentator's shares, and what is left under the cap.

A bot that loses all its lives starts a new run in the same seat, so every seat stays busy for the
whole heat and its best run is what counts (`--no-respawn` turns this off).
Bots back off and retry when the server answers 429 (short waits) or 5xx (doubling waits from 2 s to
about 20 s), and when every agent seat is taken they try again about every 10 s for a minute, with
jitter so they don't retry in step, and the leaderboard's watch link opens the
live spectate page.

## Output

- `results/tournament-<time>.json`: every heat, placings, points, Ember spend
- `results/events-<time>.jsonl`: every event, intent switch, taunt and commentary line
- `web/live.json`: the live state the leaderboard page reads

## Cost

Muse Ember costs $0.10 per million input tokens and $0.50 per million output tokens.
Measured on Nov 27 with `ember_check.py` (520 input tokens per decision):

| reasoning effort | latency | $ per decision | valid replies |
|---|---|---|---|
| minimal | ~1.0 to 1.5 s | ~$0.0001 | 3/3 |
| low | ~2.3 s | ~$0.0003 | 3/3 |
| model default | ~1.6 s | ~$0.0003 | 0/3 (spent every token reasoning) |

`none` isn't accepted by Ember and falls back to `minimal`, which is the default here. At one
decision every 4 s per bot, a 36-bot round plus a 6-bot final (6 minutes each) costs about
$0.39 plus a few cents of commentary, well under the $6 cap.

## Recording a demo

```bash
python3 royale.py --server-bin ~/blaze/server/target/release/blaze-server --blaze-root ~/blaze \
                  --bots 36 --minutes 6 --cap 3 --linger 600
```

Record the leaderboard page and one arena's watch page side by side. `--linger 600` keeps the page
up for 10 minutes after the final so the champion screen can be captured.

When it ends, fill the Demo section above and the submission text from that run:

```bash
python3 fill_results.py --video <link to the uploaded video>
```

It reads the newest `results/tournament-*.json`, rewrites only the marked parts of this README,
and writes `SUBMISSION.md` from `SUBMISSION.template.md`.
## Files

`royale.py` tournament, arenas, commentator, live page · `bot.py` one bot (mover + Ember
strategist) · `planner.py` fast pathing · `personas.py` personalities · `ember.py` Ember client
and spending cap · `ember_check.py` key, speed and cost check · `mock_ember.py` offline stand-in
· `mcp_client.py` Blaze MCP client · `web/index.html` leaderboard · `fill_results.py` fills the
README results and `SUBMISSION.md` from a run.
