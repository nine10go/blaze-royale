#!/usr/bin/env python3
"""Blaze fast planner: one observation in, one action out, in a few milliseconds.

Usage:  python3 -I planner.py  < obs.json      (prints one line of JSON)
        python3 -I planner.py reset            (forget the per-run state, keep maps)

The observation is the JSON that the Blaze MCP observe/move tools return
(leaders and players may be stripped). Output is either
  {"move": "<direction>", "ms": <duration>, ...}   or   {"action": "start|next|restart"}
State (maps per level, speed estimate, last move) lives in ./state/ next to this file.
"""
import collections, heapq, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SD = os.environ.get("BLAZE_STATE") or os.path.join(HERE, "state")
os.makedirs(SD, exist_ok=True)
RUN = os.path.join(SD, "run.json")

DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0),
        "up_left": (-1, -1), "up_right": (1, -1), "down_left": (-1, 1), "down_right": (1, 1)}
V2D = {v: k for k, v in DIRS.items()}

P = dict(
    ms_per_cell=220,      # starting speed estimate, refined from observed moves
    max_cells=6,          # longest straight segment per call
    max_cells_danger=3,   # when an enemy is within 8 cells
    kill_r=2,             # cells around an enemy treated as walls
    fear_r=4,             # cells around an enemy with high cost
    line_r=6,             # orange enemies: same row/col within this range costs a lot
    unknown_cost=1.6,
)
pf = os.path.join(HERE, "params.json")
if os.path.exists(pf):
    P.update(json.load(open(pf)))


def load(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def save(p, d):
    t = p + ".tmp"
    json.dump(d, open(t, "w"))
    os.replace(t, p)


def out(d):
    print(json.dumps(d))
    sys.exit(0)


if len(sys.argv) > 1 and sys.argv[1] == "reset":
    save(RUN, {})
    out({"reset": True})

raw = sys.stdin.read()
obs = json.loads(raw[raw.find("{"):])
run = load(RUN, {})
state = str(obs.get("state", ""))
if "over" in state:
    run.clear(); save(RUN, run); out({"action": "restart"})
if "complete" in state:
    run["last"] = None; save(RUN, run); out({"action": "next"})
if "dead" in state or "spawn" in state:
    out({"action": "observe"})
if "wait" in state:
    out({"action": "start"})

lv = obs.get("level", 0)
MP = os.path.join(SD, f"map_{lv}.json")
m = load(MP, {"cells": {}, "exits": [], "W": None, "H": None, "visits": {}, "deaths": {}})
cells = m["cells"]
W, H = m.get("W"), m.get("H")


def norm(x, y):
    if W: x %= W
    if H: y %= H
    return x, y


def key(x, y):
    x, y = norm(x, y)
    return f"{x},{y}"


pos = obs["position"]; px, py = pos["x"], pos["y"]

# learn wrap sizes from position jumps and calibrate speed from the last move
last = run.get("last")
if last and last.get("level") == lv:
    lx, ly = last["x"], last["y"]
    jx, jy = px - lx, py - ly
    same_life = obs.get("lives") == last.get("lives") and not obs.get("invincible")
    if abs(jx) > 40 and not W and same_life:
        m["W"] = W = max(lx, px) + 1 if jx < 0 else None
    if abs(jy) > 40 and not H and same_life:
        m["H"] = H = max(ly, py) + 1
    moved = max(abs(jx), abs(jy))
    if last.get("ms") and moved < 40:
        want = last.get("cells", 0)
        vel = obs.get("velocity") or {}
        if moved == 0 and want > 0 and "velocity" in obs and abs(vel.get("x", 0)) + abs(vel.get("y", 0)) < 0.3:
            # blocked: remember the cell we tried to enter as a wall-ish cell
            dx, dy = DIRS[last["dir"]]
            k = key(px + dx, py + dy)
            if cells.get(k, ".") != "#":
                cells[k] = "x"
        elif want > 0 and moved > 0 and obs.get("lives") == last.get("lives"):
            r = (last["ms"] + 120) / max(moved, 1)
            sp = run.get("ms_per_cell", P["ms_per_cell"])
            run["ms_per_cell"] = max(80, min(260, 0.7 * sp + 0.3 * r))
    if obs.get("lives", 3) < last.get("lives", 3):
        dk = f"{lx},{ly}"
        m["deaths"][dk] = m["deaths"].get(dk, 0) + 1

# merge viewport
vp = obs.get("viewport") or {}
ox, oy, cs = vp.get("origin_x", px - 10), vp.get("origin_y", py - 9), vp.get("cells", "")
VW = 20
for i, ch in enumerate(cs):
    x, y = ox + i % VW, oy + i // VW
    if ch in "@oEf*":
        ch = "."
    cells[key(x, y)] = ch
vis = obs.get("visible") or {}
exits = set(tuple(e) for e in m["exits"])
for e in vis.get("exits", []) or []:
    exits.add(norm(px + e["dx"], py + e["dy"]))
m["exits"] = sorted(exits)
vk = key(px, py)
m["visits"][vk] = m["visits"].get(vk, 0) + 1

enemies = []
for e in vis.get("enemies", []) or []:
    enemies.append((px + e["dx"], py + e["dy"], e.get("type", "")))

inv = bool(obs.get("invincible"))


def tdist(a, b, n):
    d = abs(a - b)
    return min(d, n - d) if n else d


danger_block, danger_cost = set(), collections.Counter()
for ex, ey, et in enemies:
    for dx in range(-P["fear_r"], P["fear_r"] + 1):
        for dy in range(-P["fear_r"], P["fear_r"] + 1):
            c = norm(ex + dx, ey + dy)
            d = max(abs(dx), abs(dy))
            if d <= P["kill_r"] and not inv:
                danger_block.add(c)
            danger_cost[c] += (P["fear_r"] + 1 - d) * P.get("fear_w", 6)
    if et == "orange" or et == "":
        for s in range(-P["line_r"], P["line_r"] + 1):
            danger_cost[norm(ex + s, ey)] += P.get("line_w", 10)
            danger_cost[norm(ex, ey + s)] += P.get("line_w", 10)
for dk, n in m["deaths"].items():
    x, y = map(int, dk.split(","))
    danger_cost[(x, y)] += P.get("death_w", 4) * n
for ck, ch in cells.items():
    if ch == "b":
        x, y = map(int, ck.split(","))
        danger_cost[(x, y)] += P.get("trail_w", 8)

start = norm(px, py)
# the reported position is where the player was when the key was released; it still slides
# one cell along its velocity, so plan from there
_v = obs.get("velocity") or {}
_sx = (_v.get("x", 0) > 1) - (_v.get("x", 0) < -1)
_sy = (_v.get("y", 0) > 1) - (_v.get("y", 0) < -1)
if (_sx or _sy) and cells.get(key(px + _sx, py + _sy), ".") not in "#x":
    start = norm(px + _sx, py + _sy)
danger_block.discard(start)


def passable(c):
    ch = cells.get(f"{c[0]},{c[1]}")
    return ch is None or ch not in "#x"


can_exit = obs.get("can_exit", True)
gems = [norm(px + g["dx"], py + g["dy"]) for g in (vis.get("gems") or [])]
targets = set(exits) if can_exit else set()
goal_kind = "exit" if targets else None
if not targets and not can_exit and gems:
    targets = set(gems); goal_kind = "gem"

# Dijkstra (cap expansions); without a target, score frontier cells
dist = {start: 0.0}; prev = {}
pq = [(0.0, start)]
best, best_score = None, None
seen = 0
while pq and seen < 40000:
    _, c = heapq.heappop(pq)
    d = dist[c]
    seen += 1
    if targets and c in targets:
        best = c; break
    ck = f"{c[0]},{c[1]}"
    if not targets and c != start:
        if ck not in cells:
            # unknown cell next to known space: frontier. Prefer far from visits/enemies, cheap to reach.
            _ed = P.get("explore_dir", {}).get(str(lv))
            sc = d - (P.get("explore_w", 1.5) * (_ed[0] * (c[0] - px) + _ed[1] * (c[1] - py)) if _ed else 0.0)
            if best_score is None or sc < best_score:
                best_score, best = sc, c
            continue
    for (dx, dy) in DIRS.values():
        n = norm(c[0] + dx, c[1] + dy)
        if not passable(n) or n in danger_block:
            continue
        if dx and dy:
            if not passable(norm(c[0] + dx, c[1])) or not passable(norm(c[0], c[1] + dy)):
                continue
        nk = f"{n[0]},{n[1]}"
        step = 1.4 if dx and dy else 1.0
        if nk not in cells:
            step *= P["unknown_cost"]
        step += danger_cost.get(n, 0) + 0.3 * min(m["visits"].get(nk, 0), 10)
        nd = d + step
        if nd < dist.get(n, 1e18):
            dist[n] = nd; prev[n] = c
            h = min(max(tdist(n[0], t[0], W), tdist(n[1], t[1], H)) for t in targets) if targets else 0
            heapq.heappush(pq, (nd + h, n))

if best is None:
    # nothing reachable: step away from the nearest enemy, or wiggle
    if enemies:
        ex, ey, _ = min(enemies, key=lambda e: abs(e[0] - px) + abs(e[1] - py))
        sx = (px > ex) - (px < ex); sy = (py > ey) - (py < ey)
        dname = V2D.get((sx, sy)) or "up"
    else:
        dname = ["up", "left", "down", "right"][len(m["visits"]) % 4]
    ms = 300; ncell = 0
    path = []
else:
    path = [best]
    while path[-1] != start:
        path.append(prev[path[-1]])
    path.reverse()
    near = any(max(abs(ex - px), abs(ey - py)) <= 8 for ex, ey, _ in enemies)
    cap = P["max_cells_danger"] if near and not inv else (P.get("max_cells_inv", 10) if inv else P["max_cells"])
    pidx = {c: i for i, c in enumerate(path)}
    sp0 = run.get("ms_per_cell", P["ms_per_cell"])
    nseg = int(P.get("seq_danger", 2) if near and not inv else P.get("seq", 4))
    seq = []
    cur, ci = start, 0
    for _ in range(nseg):
        bestd = None
        for dn, (dx, dy) in DIRS.items():
            x, y = cur; top, topk, tc = ci, 0, None
            for k in range(1, cap + 1):
                if dx and dy and (not passable(norm(x + dx, y)) or not passable(norm(x, y + dy))):
                    break
                x, y = norm(x + dx, y + dy)
                if not passable((x, y)) or (x, y) in danger_block:
                    break
                near_i = max((pidx.get(norm(x + a, y + b), -1) for a in (-1, 0, 1) for b in (-1, 0, 1)), default=-1)
                on = pidx.get((x, y), -1)
                gi = on if on >= 0 else (near_i - 1 if near_i > ci + k else -1)
                if gi > top:
                    top, topk, tc = gi, k, (x, y)
            if topk and (bestd is None or top > bestd[0]):
                bestd = (top, topk, dn, tc)
        if bestd is None:
            break
        ci, ncell, dname, cur = bestd
        # movement is cell based: on release the player finishes the cell it is entering,
        # so holding (n-1) cell-times plus a little moves n cells
        sp = P["ms_per_cell"] * (1.41 if "_" in dname else 1.0)
        seq.append([dname, int(min(2000, max(60, sp * (ncell - 1) - 40))), ncell])
        if cur == path[-1]:
            break
    if not seq and len(path) < 2:
        # already on the target cell: nudge one cell in the last direction instead of crashing
        seq = [[(run.get("last") or {}).get("dir") or "up", 100, 1]]
    if not seq:
        d0 = (path[1][0] - path[0][0], path[1][1] - path[0][1])
        d0 = tuple((v > 1) * -1 + (v < -1) * 1 + (v if abs(v) <= 1 else 0) for v in d0)
        seq = [[V2D[d0], 200, 1]]
    dname, ms, ncell = seq[0]

run["last"] = {"level": lv, "x": px, "y": py, "dir": dname, "ms": ms, "cells": ncell if best is None or len(seq) == 1 else 0, "lives": obs.get("lives")}
save(RUN, run)
save(MP, m)
out({"seq": [x[:2] for x in seq] if best is not None else [[dname, ms]], "move": dname, "ms": ms, "goal": goal_kind or "explore", "to": list(best) if best else None,
     "len": len(path), "cells": ncell, "en": len(enemies), "spd": round(run.get("ms_per_cell", P["ms_per_cell"]))})
