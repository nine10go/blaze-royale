#!/usr/bin/env python3
"""Blaze coach bot: the fast planner plays in a tight local loop, and Claude coaches it.

Loop:  observe -> planner.py (a few ms) -> move -> ...   no model in the loop, so it reacts fast.
While it plays, after a lost life or a new level (at most once a minute), and again after every
game over, it sends Claude (`claude -p`, the Claude Code CLI on this machine) a run summary and
asks for strategy pointers. Mid-run coaching runs in the background, so play never pauses. Claude answers with a
small JSON patch for params.json; the bot checks every value against safe limits, saves it and
uses it on the next run. Every coaching round is kept in coach/ so you can read what changed and why.

Usage:
  python3 coachbot.py                       # play 5 runs with coaching
  python3 coachbot.py --runs 20 --minutes 90
  python3 coachbot.py --no-coach            # planner only
  python3 coachbot.py --selftest            # offline check against a fake game, no network
Standard library only. Needs Python 3.8+, and the `claude` CLI on PATH for coaching.
"""
import argparse, json, os, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from mcp_client import MCPClient, MCPError, find_url  # noqa: E402

PARAMS = os.path.join(HERE, "params.json")
STATE = os.environ.get("BLAZE_STATE") or os.path.join(HERE, "state")
LOGS = os.path.join(HERE, "logs")
COACH = os.path.join(HERE, "coach")
for d in (STATE, LOGS, COACH):
    os.makedirs(d, exist_ok=True)

# what the coach may change, with hard limits
LIMITS = {
    "ms_per_cell": (120, 260), "max_cells": (1, 10), "max_cells_danger": (1, 8), "max_cells_inv": (2, 12),
    "kill_r": (1, 4), "fear_r": (2, 8), "line_r": (0, 10), "unknown_cost": (1.0, 4.0),
    "fear_w": (0, 20), "line_w": (0, 30), "death_w": (0, 20), "trail_w": (0, 30), "explore_w": (0, 5),
    "first_move_only": (0, 1), "replan_every": (1, 4),
}
DEFAULTS = {"first_move_only": 1, "replan_every": 1}


def load_params():
    try:
        return json.load(open(PARAMS))
    except Exception:
        return {}


def save_params(p):
    t = PARAMS + ".tmp"
    json.dump(p, open(t, "w"), indent=1)
    os.replace(t, PARAMS)


def plan(obs):
    """Run planner.py on one observation (it keeps its own maps in state/)."""
    slim = {k: obs.get(k) for k in ("level", "lives", "can_exit", "state", "position", "velocity",
                                    "invincible", "viewport", "score")}
    vis = obs.get("visible") or {}
    slim["visible"] = {"enemies": vis.get("enemies") or [], "exits": vis.get("exits") or [],
                       "gems": vis.get("gems") or []}
    r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "planner.py")],
                       input=json.dumps(slim), capture_output=True, text=True, timeout=10)
    if r.returncode != 0:
        raise RuntimeError("planner failed: " + r.stderr[-500:])
    return json.loads(r.stdout)


def parse_obs(res):
    """Tool results come back as MCP content; the game puts its JSON in the first text block."""
    if isinstance(res, dict) and "content" not in res and "_text" not in res:
        return res
    if isinstance(res, dict) and "_text" in res:
        t = res["_text"]
        return json.loads(t[t.find("{"):])
    for c in (res or {}).get("content", []):
        if c.get("type") == "text":
            t = c["text"]
            try:
                return json.loads(t[t.find("{"):])
            except ValueError:
                pass
    sc = (res or {}).get("structuredContent")
    if sc:
        return sc
    raise RuntimeError("couldn't read the game state from: " + json.dumps(res)[:300])


class Game:
    def __init__(self, client, ident):
        self.c, self.ident = client, ident

    def call(self, tool, **kw):
        try:
            return parse_obs(self.c.call(tool, dict(self.ident, **kw)))
        except MCPError as e:
            if "session expired" in str(e):
                self.c.initialize()
                return parse_obs(self.c.call(tool, dict(self.ident, **kw)))
            raise


def summarize(events, params):
    """Short, factual run summary for the coach."""
    deaths = [e for e in events if e["ev"] == "death"]
    levels = [e for e in events if e["ev"] == "level"]
    s = {"best_level": max([e.get("level", 0) for e in events] + [0]),
         "final_score": events[-1].get("score") if events else 0,
         "moves": sum(1 for e in events if e["ev"] == "move"),
         "seconds": round(events[-1]["t"] - events[0]["t"], 1) if events else 0,
         "level_times_s": [{"level": e["level"], "s": e.get("s")} for e in levels],
         "deaths": [{k: d.get(k) for k in ("level", "pos", "enemies_near", "invincible", "last_moves", "goal")}
                    for d in deaths[-12:]],
         "wall_bumps": sum(1 for e in events if e["ev"] == "move" and e.get("stuck")),
         "params_used": params}
    maps = {}
    for fn in sorted(os.listdir(STATE)):
        if fn.startswith("map_"):
            try:
                m = json.load(open(os.path.join(STATE, fn)))
            except Exception:
                continue
            xs = [int(k.split(",")[0]) for k in m["cells"]]
            ys = [int(k.split(",")[1]) for k in m["cells"]]
            maps[fn[4:-5]] = {"known_exits": m.get("exits"), "cells_seen": len(m["cells"]),
                              "seen_x": [min(xs), max(xs)] if xs else None,
                              "seen_y": [min(ys), max(ys)] if ys else None,
                              "death_spots": sorted(m.get("deaths", {}).items(), key=lambda kv: -kv[1])[:8]}
    s["maps"] = maps
    return s


COACH_PROMPT = """You coach a bot that plays Blaze, a top-down maze game: reach the exit on each level
(it may need gems first, can_exit), avoid enemies (orange ones chase and kill within ~2 cells; typeless
ones can appear close), 3 lives, invincible for a few seconds after (re)spawn. The bot is a code planner:
A* on a remembered map toward a known exit, otherwise toward the cheapest unexplored frontier, with
enemy cells blocked within kill_r and extra cost inside fear_r and on an orange enemy's row/column
within line_r. It replans after every move, so it reacts in ~0.1-0.3 s.

Tunable params and limits (JSON): {limits}
explore_dir: {{"<level>": [dx, dy]}} biases exploration on a level when its exit is unknown
(dx, dy each -1..1), weighted by explore_w.

Current params: {params}
Coaching history (oldest first, last few): {history}
Last run summary: {summary}

Give pointers that should help it reach a higher level next run: where to explore on levels whose
exit is unknown (use seen_x/seen_y, known exits and death spots), and whether to be bolder or more
careful near enemies. Change only what the evidence supports, a few values at a time.
Reply with ONLY one JSON object, no prose around it:
{{"params": {{...only the keys you change...}}, "why": "one or two sentences"}}"""


def coach(summary, params, model=None):
    exe = shutil.which("claude")
    if not exe:
        print("coach: `claude` CLI not found on PATH, skipping")
        return None
    hist_path = os.path.join(COACH, "history.jsonl")
    hist = []
    if os.path.exists(hist_path):
        hist = [json.loads(l) for l in open(hist_path) if l.strip()][-4:]
        hist = [{"why": h.get("why"), "changed": h.get("applied"), "best_level": h.get("best_level")} for h in hist]
    prompt = COACH_PROMPT.format(limits=json.dumps(LIMITS), params=json.dumps(params),
                                 history=json.dumps(hist), summary=json.dumps(summary))
    cmd = [exe, "-p", prompt, "--output-format", "text"]
    if model:
        cmd += ["--model", model]
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    except subprocess.TimeoutExpired:
        print("coach: no answer within 240 s, skipping")
        return None
    out = r.stdout.strip()
    try:
        ans = json.loads(out[out.find("{"):out.rfind("}") + 1])
    except ValueError:
        print("coach: couldn't read the answer, skipping:", out[:200])
        return None
    applied = apply_patch(params, ans.get("params") or {})
    rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "secs": round(time.time() - t0, 1),
           "best_level": summary["best_level"], "score": summary["final_score"],
           "why": str(ans.get("why", ""))[:400], "applied": applied}
    with open(hist_path, "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(f"coach ({rec['secs']} s): {rec['why']}\n  changed: {applied}")
    return applied


def apply_patch(params, patch):
    applied = {}
    for k, v in patch.items():
        if k in LIMITS and isinstance(v, (int, float)) and not isinstance(v, bool):
            lo, hi = LIMITS[k]
            v = max(lo, min(hi, v))
            if isinstance(lo, int) and isinstance(hi, int):
                v = int(round(v))
            params[k] = applied[k] = v
        elif k == "explore_dir" and isinstance(v, dict):
            ed = dict(params.get("explore_dir") or {})
            for lv, vec in v.items():
                if str(lv).isdigit() and isinstance(vec, list) and len(vec) == 2 and \
                        all(isinstance(a, (int, float)) for a in vec):
                    ed[str(lv)] = [max(-1, min(1, float(a))) for a in vec]
                elif vec is None:
                    ed.pop(str(lv), None)
            params["explore_dir"] = applied["explore_dir"] = ed
    if applied:
        save_params(params)
    return applied


def near_enemies(obs, r=4):
    out = []
    for e in (obs.get("visible") or {}).get("enemies") or []:
        if max(abs(e["dx"]), abs(e["dy"])) <= r:
            out.append([e["dx"], e["dy"], e.get("type", "")])
    return out


def play_run(game, args, run_no):
    params = load_params()
    for k, v in DEFAULTS.items():
        params.setdefault(k, v)
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "planner.py"), "reset"], capture_output=True)
    events, t0 = [], time.time()
    logf = open(os.path.join(LOGS, f"run-{time.strftime('%Y%m%d-%H%M%S')}-{run_no}.jsonl"), "w")

    def ev(kind, **kw):
        kw.update(ev=kind, t=round(time.time(), 2))
        events.append(kw)
        logf.write(json.dumps(kw) + "\n")

    obs = game.call("observe")
    if "over" in str(obs.get("state")):
        obs = game.call("game_action", action="restart")
    lv, lives, lv_t = obs.get("level"), obs.get("lives"), time.time()
    recent = []
    ev("start", level=lv, score=obs.get("score"), params=params)
    coach_state = {"thread": None, "last": 0.0}

    def maybe_coach(reason):
        """Ask the coach in the background, so play never pauses (idle gaps reset the game)."""
        if args.no_coach or time.time() - coach_state["last"] < args.coach_gap:
            return
        th = coach_state["thread"]
        if th and th.is_alive():
            return
        snap = summarize(list(events), load_params())
        snap["reason"] = reason
        coach_state["last"] = time.time()
        th = threading.Thread(target=coach, args=(snap, load_params(), args.coach_model), daemon=True)
        coach_state["thread"] = th
        th.start()

    while True:
        st = str(obs.get("state", ""))
        if time.time() - t0 > args.minutes * 60:
            ev("timeout", level=obs.get("level"), score=obs.get("score"))
            break
        if obs.get("level") != lv:
            ev("level", level=obs.get("level"), score=obs.get("score"), s=round(time.time() - lv_t, 1))
            print(f"  level {obs.get('level')}  score {obs.get('score')}  ({round(time.time() - lv_t)} s)")
            lv, lv_t = obs.get("level"), time.time()
            maybe_coach(f"reached level {lv}")
        if obs.get("lives") is not None and lives is not None and obs["lives"] < lives:
            ev("death", level=obs.get("level"), score=obs.get("score"), pos=recent[-1]["pos"] if recent else None,
               enemies_near=recent[-1]["en"] if recent else [], invincible=bool(recent and recent[-1]["inv"]),
               last_moves=[m["mv"] for m in recent[-4:]], goal=recent[-1]["goal"] if recent else None)
            maybe_coach("lost a life")
        lives = obs.get("lives", lives)
        if "over" in st:
            ev("game_over", level=obs.get("level"), score=obs.get("score"))
            break
        p = plan(obs)
        if "action" in p:
            a = p["action"]
            if a == "observe":
                time.sleep(0.15)
                obs = game.call("observe")
            elif a == "restart":
                ev("game_over", level=obs.get("level"), score=obs.get("score"))
                break
            else:
                obs = game.call("game_action", action=a)
            continue
        seq = p["seq"][:1] if params.get("first_move_only", 1) else p["seq"][:int(params.get("replan_every", 1))]
        for d, ms in seq:
            before = (obs["position"]["x"], obs["position"]["y"])
            obs = game.call("move", direction=d, duration_ms=int(max(50, min(2000, ms))))
            after = (obs.get("position") or {}).get("x"), (obs.get("position") or {}).get("y")
            recent = (recent + [{"pos": list(before), "mv": [d, ms], "en": near_enemies(obs),
                                 "inv": obs.get("invincible"), "goal": p.get("goal")}])[-8:]
            ev("move", level=obs.get("level"), d=d, ms=ms, goal=p.get("goal"), stuck=before == after)
            if str(obs.get("state")) != "playing":
                break
    logf.close()
    th = coach_state["thread"]
    if th and th.is_alive():
        th.join(timeout=240)
    s = summarize(events, params)
    print(f"run {run_no}: level {s['best_level']}, score {s['final_score']}, {s['moves']} moves, {s['seconds']} s")
    return s, obs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("BLAZE_URL"))
    ap.add_argument("--token", default=os.environ.get("BLAZE_TOKEN"))
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--minutes", type=float, default=20, help="longest a single run may take")
    ap.add_argument("--name", default="Claude-coachbot")
    ap.add_argument("--model", default="planner+claude-coach")
    ap.add_argument("--harness", default="claude-code")
    ap.add_argument("--slot", type=int)
    ap.add_argument("--no-coach", action="store_true")
    ap.add_argument("--coach-model", default=os.environ.get("COACH_MODEL"))
    ap.add_argument("--coach-gap", type=float, default=60, help="seconds between coaching calls during a run")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        import tempfile
        from fakegame import FakeClient
        global STATE
        STATE = os.environ["BLAZE_STATE"] = tempfile.mkdtemp(prefix="blaze-selftest-")
        client = FakeClient()
        args.no_coach = args.no_coach or not shutil.which("claude")
    else:
        url = args.url or find_url(args.token)
        if not url:
            sys.exit("Couldn't find the Blaze server. Run again with --url <the Blaze connector URL>.")
        client = MCPClient(url, args.token)
        client.initialize()
    ident = {"name": args.name, "model": args.model, "harness": args.harness}
    if args.slot is not None:
        ident["slot"] = args.slot
    game = Game(client, ident)
    best = (0, 0)
    for i in range(1, args.runs + 1):
        try:
            s, obs = play_run(game, args, i)
        except (MCPError, OSError) as e:
            print(f"run {i}: server error, skipping to the next run: {e}", flush=True)
            time.sleep(5)
            try:
                client.initialize()
            except Exception as e2:
                print("reconnect failed:", e2, flush=True)
            continue
        best = max(best, (s["best_level"], s["final_score"] or 0))
        with open(os.path.join(COACH, "runs.jsonl"), "a") as f:
            f.write(json.dumps({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "run": i, "level": s["best_level"],
                                "score": s["final_score"], "seconds": s["seconds"]}) + "\n")
        if not args.no_coach:
            coach(s, load_params(), args.coach_model)   # game sits at game over meanwhile
        if i < args.runs:
            try:
                game.call("game_action", action="restart")
            except (MCPError, RuntimeError) as e:
                print("restart:", e)
    print(f"best: level {best[0]}, score {best[1]}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nstopped")
