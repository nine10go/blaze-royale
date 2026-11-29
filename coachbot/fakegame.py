"""A tiny stand-in for the Blaze server, used only by `coachbot.py --selftest`.
It is not the real game: a random maze, one chasing enemy, an exit per level."""
import random

DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0),
        "up_left": (-1, -1), "up_right": (1, -1), "down_left": (-1, 1), "down_right": (1, 1)}


class FakeClient:
    W, H = 70, 50

    def __init__(self, seed=1):
        self.rng = random.Random(seed)
        self.level, self.score, self.lives = 1, 0, 3
        self.state = "waiting_to_start"
        self.new_level()

    def new_level(self):
        r = self.rng
        self.walls = set()
        for x in range(self.W):
            for y in range(self.H):
                if x in (0, self.W - 1) or y in (0, self.H - 1) or (r.random() < 0.18):
                    self.walls.add((x, y))
        self.spawn = (5, 5)
        self.exit = (self.W - 6, self.H - 6)
        for c in (self.spawn, self.exit):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    self.walls.discard((c[0] + dx, c[1] + dy))
        self.pos = self.spawn
        self.enemy = (self.W // 2, self.H // 2)
        self.walls.discard(self.enemy)
        self.inv = 6

    def obs(self):
        px, py = self.pos
        ox, oy = px - 10, py - 9
        cells = "".join("@" if (x, y) == self.pos else ("#" if (x, y) in self.walls else ".")
                        for y in range(oy, oy + 18) for x in range(ox, ox + 20))
        ex, ey = self.enemy
        vis = {"enemies": [], "exits": [], "gems": []}
        if abs(ex - px) <= 10 and abs(ey - py) <= 9:
            vis["enemies"].append({"dx": ex - px, "dy": ey - py, "type": "orange"})
        if abs(self.exit[0] - px) <= 10 and abs(self.exit[1] - py) <= 9:
            vis["exits"].append({"dx": self.exit[0] - px, "dy": self.exit[1] - py})
        return {"level": self.level, "score": self.score, "lives": self.lives, "can_exit": True,
                "state": self.state, "position": {"x": px, "y": py}, "velocity": {"x": 0.0, "y": 0.0},
                "invincible": self.inv > 0, "viewport": {"origin_x": ox, "origin_y": oy, "cells": cells},
                "visible": vis}

    def call(self, tool, args):
        a = args.get("action")
        if tool == "game_action":
            if a == "start" and self.state == "waiting_to_start":
                self.state = "playing"
            elif a == "next" and self.state == "level_complete":
                self.level += 1
                self.new_level()
                self.state = "playing"
            elif a == "restart":
                self.level, self.score, self.lives, self.state = 1, 0, 3, "playing"
                self.new_level()
            return self.obs()
        if tool == "observe":
            if self.state == "dead":
                self.state, self.pos, self.inv = "playing", self.spawn, 6
            return self.obs()
        if tool == "move" and self.state == "playing":
            dx, dy = DIRS[args["direction"]]
            for _ in range(1 + args.get("duration_ms", 200) // 200):
                n = (self.pos[0] + dx, self.pos[1] + dy)
                if n in self.walls:
                    break
                self.pos = n
                if self.pos == self.exit:
                    self.state = "level_complete"
                    self.score += 50
                    return self.obs()
            ex, ey = self.enemy
            for _ in range(1):
                sx = (self.pos[0] > ex) - (self.pos[0] < ex)
                sy = (self.pos[1] > ey) - (self.pos[1] < ey)
                if (ex + sx, ey + sy) not in self.walls:
                    ex, ey = ex + sx, ey + sy
            self.enemy = (ex, ey)
            self.inv = max(0, self.inv - 1)
            if max(abs(ex - self.pos[0]), abs(ey - self.pos[1])) <= 1 and self.inv == 0:
                self.lives -= 1
                self.state = "game_over" if self.lives <= 0 else "dead"
                if self.lives > 0:
                    self.enemy = (self.W // 2, self.H // 2)
            if self.level > 3 and self.state == "playing":
                self.state = "game_over"
        return self.obs()
