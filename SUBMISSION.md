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

In our recorded run on the public Blaze server, 4 bots played one 10-minute heat and Hunter won at level 8. Every run and check we made for the day used 1009 Ember calls for $0.1281 in total.

## How it uses Muse Ember

- **Strategist:** one Ember call per bot about every 4 seconds picks the bot's plan and a line in
  character, as strict JSON.
- **Commentator:** Ember turns the latest game events into play-by-play.
- **Speed and cost:** at `minimal` reasoning, Ember answered in about a second for about
  $0.0001 per decision in our measurements, which is what makes live, per-bot reasoning
  affordable. A hard spending cap in code reserves each call's worst-case cost before sending
  it, so a run can never go past its budget.

## Muse Ember usage proof

From the project's spend ledger: **1009 Ember calls** to `muse-ember-1.0` for **$0.1281** in total, with 612,963 input and 158,391 output tokens, over every run and check during the hackathon. By role: bot 925 calls ($0.1154), commentator 84 calls ($0.0127). The spending cap in code was $4.00, under a hard ceiling of $9.

Every Ember call goes through `ember.py`, which reads the token counts from each response's
usage block, prices them at Ember's published rates and adds them to `spend.json`, the spend
ledger every run shares. Attach that file, or a screenshot of it, as the project's own record.
A screenshot of the Meta Model API usage or billing page for the hackathon days shows the same
spend from Meta's side.

## Product feedback

What worked well for us:
- At `minimal` reasoning, Ember answered in about a second for about $0.0001 per decision. That
  is fast and cheap enough to give every bot in a real-time game its own model call every few
  seconds, which is the whole idea of this project.
- The API is OpenAI compatible, so our client is a couple of hundred lines of plain Python standard library.
- Strict JSON output was reliable at `minimal` once we gave the model room for its reasoning tokens.

What tripped us up:
- With no effort setting, the model spent the whole token budget on reasoning and returned no
  answer in all three of our test calls. A lighter default, or a clear error when reasoning uses
  up `max_tokens`, would have saved us time.
- `none` isn't accepted as an effort level, so `minimal` is the floor. We'd use a true no-reasoning
  mode for the many small, latency-bound decisions a game makes.
- Reasoning tokens count against `max_tokens`, so we had to raise it from 200 to 400 for short
  JSON answers. A separate cap on reasoning tokens would make cost and latency easier to predict.

## Built with

Python (standard library only), Muse Ember through the Meta Model API, the Blaze game server
over MCP, and a small HTML leaderboard.

## Links

- Code: https://github.com/nine10go/blaze-royale
- Demo video: https://youtu.be/DJFqBu6XpQ8
