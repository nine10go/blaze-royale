#!/usr/bin/env bash
# Play every persona once on the public Blaze server, in back-to-back heats.
#
#   export MODEL_API_KEY=...          # never written to a file
#   ./run-production.sh               # 10-minute heats
#   ./run-production.sh 6             # 6-minute heats
#   ./run-production.sh 10 --no-chat  # anything after the minutes goes to royale.py
#
# The public server takes 4 bots from one address, so 10 personas play as heats of 4, 4 and 2.
# Between heats it waits for the server to free the last heat's seats (30 s after their last move).
set -euo pipefail
cd "$(dirname "$0")"

MINUTES="${1:-10}"
shift || true
SEATS=4   # bots per heat from one address on the public server
GAP=40    # seconds between heats; the server frees an idle agent seat after 30 s
CAP=3     # hard Ember spending cap in dollars, for everything in this folder

if [ -z "${MODEL_API_KEY:-}" ]; then
  echo "Set MODEL_API_KEY first (export MODEL_API_KEY=...)." >&2
  exit 1
fi

# Ember API cost, read from the spend ledger (spend.json) that every run in this folder shares.
# A snapshot before the first heat and after each one gives the cost of each heat and of the run.
SNAP_DIR=$(mktemp -d)
snap() { cp spend.json "$SNAP_DIR/$1.json" 2>/dev/null || echo '{}' > "$SNAP_DIR/$1.json"; }
HEATS=()

cost_report() {
  snap end
  python3 - "$SNAP_DIR" "${HEATS[@]+"${HEATS[@]}"}" <<'PY'
import json, os, sys
snap_dir, heats = sys.argv[1], sys.argv[2:]
def load(name):
    try:
        return json.load(open(os.path.join(snap_dir, name + ".json")))
    except (OSError, ValueError):
        return {}
def diff(a, b, key):
    return b.get(key, 0) - a.get(key, 0)
start, end = load("start"), load("end")
print()
print("Ember API cost")
prev = start
for i, names in enumerate(heats, 1):
    cur = load("heat%d" % i) or end
    print("  heat %d  $%.4f  %5d calls   %s" % (i, diff(prev, cur, "spent"), diff(prev, cur, "calls"), names))
    prev = cur
cost, calls = diff(start, end, "spent"), diff(start, end, "calls")
tin, tout = diff(start, end, "in"), diff(start, end, "out")
role = lambda d, r: d.get("by_role", {}).get(r, {}).get("spent", 0)
comm = role(end, "commentator") - role(start, "commentator")
print("  -----")
print("  total   $%.4f  %5d calls   %d input + %d output tokens" % (cost, calls, tin, tout))
print("          bots $%.4f, commentator $%.4f" % (cost - comm, comm))
cap = float(os.environ.get("CAP", 3))
print("  ledger  $%.4f spent in this folder so far; $%.4f left under the $%.2f cap" % (
    end.get("spent", 0), max(0.0, cap - end.get("spent", 0)), cap))
PY
  rm -rf "$SNAP_DIR"
}
export CAP
trap cost_report EXIT  # also on an error or Ctrl-C part-way through

TOTAL=$(python3 -c 'import personas; print(len(personas.PERSONAS))')
snap start
offset=0
heat=1
while [ "$offset" -lt "$TOTAL" ]; do
  bots=$(( TOTAL - offset < SEATS ? TOTAL - offset : SEATS ))
  if [ "$heat" -gt 1 ]; then
    echo "waiting ${GAP}s for the server to free the last heat's seats..."
    sleep "$GAP"
  fi
  names=$(python3 -c "import royale; print(', '.join(royale.roster($offset + $bots)[$offset:]))")
  echo "=== heat $heat: $names (${MINUTES} min)"
  HEATS+=("$names")  # listed in the cost report even if the run is stopped during this heat
  python3 royale.py --production --offset "$offset" --bots "$bots" --minutes "$MINUTES" --cap "$CAP" "$@" \
    | grep -E "^(Champion|Results|leaderboard)" || true
  snap "heat$heat"
  offset=$(( offset + bots ))
  heat=$(( heat + 1 ))
done
