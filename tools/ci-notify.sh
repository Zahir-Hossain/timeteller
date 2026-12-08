#!/usr/bin/env bash
#
# Open, update or close a GitHub issue describing this CI run's failures.
#
# WHY THIS EXISTS. `main` was found red at the start of three consecutive
# overnight runs -- 5, 7 and 8 December 2026 -- each time for a different
# reason and each time with nobody having read the log. Twice the workflow
# summary was green while a job inside it had failed, because the live GIBS
# job carries `continue-on-error: true`. An advisory job that fails silently
# is the "assumed green" trap wearing a different hat, and a weekly schedule
# only helps if somebody looks. This makes the repository say so out loud:
# an open issue is the signal, and it closes itself when the build recovers.
#
# WHY IT READS THE API RATHER THAN THE `needs` CONTEXT. A job with
# `continue-on-error: true` reports `success` in `needs.<job>.result` even
# when its steps failed, so the one job most likely to fail unnoticed is
# exactly the one `needs` cannot see.
#
# WHY IT LOOKS AT STEPS AS WELL AS THE JOB. The run's jobs endpoint carries a
# per-job `conclusion`, and a `continue-on-error` job that failed is BELIEVED
# to report `failure` there -- but no run in this repository's history has
# ever had the advisory job fail, so that belief could not be checked against
# real data, and the whole purpose of this file is to catch exactly that case.
# So a job is treated as failing if its own conclusion is bad OR any of its
# steps concluded `failure`. The step conclusions are not affected by
# continue-on-error at all, so the detection does not rest on the uncertainty.
# `tools/test-ci-notify.sh` exercises both shapes against fixtures.
#
# Requires: gh (pre-installed on GitHub runners), jq. Needs a token with
# `actions: read` and `issues: write`.
#
# Environment: REPO, RUN_ID, RUN_URL, SHA, EVENT, SELF_JOB, GH_TOKEN.
# Exit code is always 0 on purpose: a notifier that fails the build it is
# reporting on would turn a green run red and hide its own message.
#
# DRY_RUN=1 reads the run and prints exactly what it would post, writing
# nothing. That is how this file is tested against a known-red and a
# known-green run before it is trusted in CI.

set -uo pipefail

: "${REPO:?}" "${RUN_ID:?}" "${RUN_URL:?}" "${SHA:?}" "${EVENT:?}"
SELF_JOB="${SELF_JOB:-report failure}"
TITLE="${TITLE:-CI is failing on main}"

# Jobs whose failure means a third party is unreachable rather than this
# repository being broken. Named, not guessed: anything not on this list is
# treated as a real defect.
ADVISORY_RE='^live GIBS checks \(advisory\)$'

# JOBS_FILE exists so the detection can be driven from a fixture by
# tools/test-ci-notify.sh instead of from the live API.
if [ -n "${JOBS_FILE:-}" ]; then
  jobs_json=$(cat "$JOBS_FILE")
else
  jobs_json=$(gh api "repos/$REPO/actions/runs/$RUN_ID/jobs?per_page=100" 2>/dev/null)
fi
if [ -z "$jobs_json" ]; then
  echo "could not read the run's jobs from the API; nothing reported"
  exit 0
fi

# Every job in this run except this one, carrying a `bad` flag that is true if
# the job concluded badly OR any of its steps did. `steps` may be absent or
# null on a job that never started, hence the `// []`.
others=$(printf '%s' "$jobs_json" | jq -c --arg self "$SELF_JOB" '
  [ .jobs[]
    | select(.name != $self)
    | . as $j
    | ([ (.steps // [])[] | select(.conclusion == "failure") ] | length) as $badsteps
    | { name, conclusion, html_url, badsteps: $badsteps,
        bad: ((.conclusion | . == "failure" or . == "timed_out" or . == "cancelled") or ($badsteps > 0)) } ]')

count_bad=$(printf '%s' "$others" | jq '[.[] | select(.bad)] | length')
required_bad=$(printf '%s' "$others" | jq --arg re "$ADVISORY_RE" \
  '[.[] | select(.bad) | select(.name | test($re) | not)] | length')

echo "jobs read: $(printf '%s' "$others" | jq 'length'), failing: $count_bad (required: $required_bad)"

# The existing open report, if any. Searching by exact title keeps one issue
# per outage rather than one per run. Skipped when driven from a fixture, so
# the test suite needs no token and gives the same answer everywhere.
if [ -n "${JOBS_FILE:-}" ]; then
  existing=""
else
  existing=$(gh api "repos/$REPO/issues?state=open&per_page=100" 2>/dev/null \
    | jq -r --arg t "$TITLE" 'map(select(.title == $t and (has("pull_request") | not))) | if length > 0 then .[0].number else "" end')
fi

if [ "$count_bad" -eq 0 ]; then
  if [ -n "$existing" ]; then
    if [ "${DRY_RUN:-0}" = "1" ]; then
      echo "WOULD comment-and-close #$existing (build recovered)"; exit 0
    fi
    gh api -X POST "repos/$REPO/issues/$existing/comments" \
      -f body="Recovered: every job passed on [this run]($RUN_URL) for \`${SHA:0:7}\`. Closing." >/dev/null 2>&1 \
      && gh api -X PATCH "repos/$REPO/issues/$existing" -f state=closed >/dev/null 2>&1 \
      && echo "closed #$existing (build recovered)" \
      || echo "build green, but could not close #$existing"
  else
    echo "build green, no open report; nothing to do"
  fi
  exit 0
fi

detail=$(printf '%s' "$others" | jq -r --arg re "$ADVISORY_RE" '
  .[] | select(.bad)
  | "- **\(.name)** — \(.conclusion)"
    + (if (.conclusion == "success" and .badsteps > 0) then " _(job reported success, but \(.badsteps) step(s) failed)_" else "" end)
    + (if (.name | test($re)) then " _(advisory: a third party being unreachable is not a defect here)_" else "" end)
    + " · [log](\(.html_url))"')

if [ "$required_bad" -gt 0 ]; then
  verdict="**$required_bad required job(s) failed.** This is a defect in the repository until shown otherwise."
else
  verdict="Only the advisory job failed, which usually means NASA GIBS was unreachable rather than that anything here is broken. **Read the log before assuming that** — the advisory job is also the one that would hide a genuinely broken real-data path."
fi

body=$(cat <<EOF
$verdict

Run [\`$RUN_ID\`]($RUN_URL) · commit \`${SHA:0:7}\` · triggered by \`$EVENT\`

$detail

Do not close this by hand. The next run that passes every job closes it and
says so, so an open issue here always means the last run was red.

<sub>Opened by \`tools/ci-notify.sh\`. See the header of that file for why.</sub>
EOF
)

if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "--- WOULD POST (existing issue: ${existing:-none}) ---"
  printf '%s\n' "$body"
  echo "--- END ---"
  exit 0
fi

if [ -n "$existing" ]; then
  gh api -X POST "repos/$REPO/issues/$existing/comments" -f body="$body" >/dev/null 2>&1 \
    && echo "commented on #$existing" || echo "could not comment on #$existing"
else
  num=$(gh api -X POST "repos/$REPO/issues" -f title="$TITLE" -f body="$body" 2>/dev/null | jq -r '.number // empty')
  if [ -n "$num" ]; then echo "opened #$num"; else echo "could not open an issue"; fi
fi
exit 0
