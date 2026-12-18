#!/usr/bin/env bash
# Refresh all data: members/committees/presidents from GitHub, roll calls from Voteview.
# Usage: scripts/refresh.sh [first_congress]   (default: only the current Congress's votes)
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/build_data.py
CUR=$(python3 -c "import datetime as d;t=d.date.today();y=t.year;y=y-1 if y%2==0 else (y-2 if (t.month,t.day)<(1,3) else y);print((y-1789)//2+1)")
FIRST=${1:-$CUR}
mkdir -p scripts/.cache/voteview
for n in $(seq "$FIRST" "$CUR"); do
  pad=$(printf %03d "$n"); ok=1
  for k in members votes rollcalls; do
    curl -fsSL -o "scripts/.cache/voteview/HS${n}_$k.csv" "https://voteview.com/static/data/out/$k/HS${pad}_$k.csv" || ok=0
  done
  if [ "$ok" = 1 ]; then python3 scripts/build_votes.py scripts/.cache/voteview public/votes "$n" "$n"
  else echo "Voteview has no files for Congress $n yet; skipping."; fi
done
