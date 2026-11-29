#!/bin/sh
# usage: sh p.sh '<observation json>'  -> prints the next action
cd "$(dirname "$0")" && printf '%s' "$1" | python3 -I planner.py
