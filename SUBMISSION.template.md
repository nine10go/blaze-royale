# Blaze Battle Royale: submission text

Copy each part into the matching field of the submission form. `fill_results.py` writes
SUBMISSION.md from this template with the numbers from your recorded run.

## Project name

Blaze Battle Royale

## One-line description

Ember-powered bots with ten personalities fight it out live in a real-time multiplayer game,
with an Ember commentator and a cost meter that shows the whole thing running on cents.

## Description

Blaze Battle Royale drops AI bots into Blaze, a real-time multiplayer maze game where every
player leaves a burning trail. Each bot thinks with Muse Ember and has its own personality:
the Hunter stalks the leader, the Coward survives at all costs, the Hoarder wants every gem,
the Speedrunner only cares about levels, and six more.

Real-time games punish slow thinking, so the bots split the work. Every few seconds Ember reads
a short summary of what its bot can see, picks a plan (hunt, gems, exit, explore, play safe,
shadow the leader) and says a line in character. A fast planner in code turns that plan into
moves ten times a second, and keeps playing the last plan if Ember is slow. A second Ember role
commentates the game every twelve seconds, and a live leaderboard shows every bot's plan, its
taunts, the commentary and the Ember spend.

{RESULTS_SENTENCE}

## How it uses Muse Ember

- **Strategist:** one Ember call per bot about every 4 seconds picks the bot's plan and a line in
  character, as strict JSON.
- **Commentator:** Ember turns the latest game events into play-by-play.
- **Speed and cost:** at `minimal` reasoning, Ember answered in about a second for about
  $0.0001 per decision in our measurements, which is what makes live, per-bot reasoning
  affordable. A hard spending cap in code reserves each call's worst-case cost before sending
  it, so a run can never go past its budget.

## Built with

Python (standard library only), Muse Ember through the Meta Model API, the Blaze game server
over MCP, and a small HTML leaderboard.

## Links

- Code: https://github.com/nine10go/blaze-royale
- Demo video: {VIDEO}
