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

if [ -z "${MODEL_API_KEY:-}" ]; then
  echo "Set MODEL_API_KEY first (export MODEL_API_KEY=...)." >&2
  exit 1
fi

spent() { python3 -c 'import json; print(json.load(open("spend.json")).get("spent", 0))' 2>/dev/null || echo 0; }

TOTAL=$(python3 -c 'import personas; print(len(personas.PERSONAS))')
START=$(spent)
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
  python3 royale.py --production --offset "$offset" --bots "$bots" --minutes "$MINUTES" --cap 3 "$@" \
    | grep -E "^(Champion|Results|leaderboard)" || true
  offset=$(( offset + bots ))
  heat=$(( heat + 1 ))
done

python3 -c "print('Ember spend for this run: \$%.4f' % ($(spent) - $START))"
