#!/usr/bin/env bash
# Publish .state/radar.json (+ census, summary, ledger) to the radar-data branch.
# Called at the end of every radar run AND about once an hour during the long watch,
# so Rug Intel and Smart Money (which start hourly) always see fresh coins.
# Needs GH_TOKEN and GITHUB_REPOSITORY. Never fails the run.
set -u
test -f .state/radar.json || exit 0
: "${GH_TOKEN:?}" "${GITHUB_REPOSITORY:?}"
out=$(mktemp -d)
cp .state/radar.json "$out/radar.json"
test -f .state/census.json && cp .state/census.json "$out/census.json"
OUT="$out" python - <<'PY' || true
import json, os, radar as R
o=os.environ['OUT']; s=json.load(open(o+'/radar.json'))
json.dump(R.summary(s),open(o+'/summary.json','w'),indent=1)
open(o+'/ledger.csv','w').write(R.ledger_csv(s))
PY
cd "$out" || exit 0
git init -q -b radar-data
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add -A && git commit -q -m "Radar paper record (run ${GITHUB_RUN_ID:-local})"
git push -q --force "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" radar-data && echo "radar-data published"
cd / && rm -rf "$out"
exit 0
