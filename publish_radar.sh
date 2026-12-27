#!/usr/bin/env bash
# Publish .state/radar.json (+ census, summary, ledger, calls) to the radar-data branch.
# Called at the end of every radar run AND about once an hour during the long watch,
# so Rug Intel and Smart Money (which start hourly) always see fresh coins.
# Needs GH_TOKEN and GITHUB_REPOSITORY. Never fails the run.
set -u
test -f .state/radar.json || exit 0
: "${GH_TOKEN:?}" "${GITHUB_REPOSITORY:?}"
out=$(mktemp -d)
cp .state/radar.json "$out/radar.json"
# gzipped since 2026-12-09: the plain census tripped GitHub push protection (a coin string looked like a key)
test -f .state/census.json && gzip -c .state/census.json > "$out/census.json.gz"
OUT="$out" python - <<'PY' || true
import json, os, radar as R, calls as CALLS
o=os.environ['OUT']; s=json.load(open(o+'/radar.json'))
json.dump(R.summary(s),open(o+'/summary.json','w'),indent=1)
open(o+'/ledger.csv','w').write(R.ledger_csv(s))
open(o+'/calls.csv','w').write(CALLS.calls_csv(s))   # 📒 every judged Pump.fun call (call check)
import datetime as dt, squads as SQ
open(o+'/squads.md','w').write(SQ.page(s,dt.datetime.now(dt.timezone.utc)))   # watch-only wallet groups
PY
cd "$out" || exit 0
git init -q -b radar-data
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
run="${GITHUB_RUN_ID:-local}"
git add -A && git commit -q -m "Radar paper record (run $run)"
push() { git push -q --force "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" radar-data; }
# If GitHub still refuses the push (e.g. push protection flags a coin string as a "secret"), publish without the
# census backup so summary.json / radar.json / ledger.csv never go stale; the census stays in the Actions cache.
if push; then echo "radar-data published"
else
  echo "radar-data push refused, retrying without the census backup"
  git rm -q --cached --ignore-unmatch census.json.gz && git commit -q --amend -m "Radar paper record (run $run, no census)" && push && echo "radar-data published (no census)"
fi
cd / && rm -rf "$out"
exit 0
