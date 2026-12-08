#!/usr/bin/env bash
#
# Checks tools/ci-notify.sh against fixtures, in DRY_RUN so nothing is posted.
#
# The case that matters is F3: a job that reports `conclusion: success` while a
# step inside it failed, which is what a `continue-on-error` job does and is
# the only reason this notifier exists. No run in this repository's history has
# ever produced that shape, so it cannot be tested against the live API and is
# tested here instead. F1 and F2 are the shapes that COULD be checked against
# real runs, and were: run 47914730884 (all green) and run 47912428345 (the
# chars job failed) both behave as F1 and F2 say they should.
#
# Each case states the number of failing jobs and required-failing jobs it
# expects. The controls at the end are mutations of a fixture that MUST change
# the verdict; a control that changes nothing is reported as a dead check.

set -uo pipefail
cd "$(dirname "$0")/.."
F=tools/fixtures/ci-notify
pass=0; fail=0

run() {  # run <fixture> -> prints the "jobs read" line
  REPO=o/r RUN_ID=1 RUN_URL=http://x SHA=abcdef1234 EVENT=push DRY_RUN=1 \
  JOBS_FILE="$1" bash tools/ci-notify.sh 2>/dev/null
}

check() {  # check <name> <fixture> <want_bad> <want_required>
  local name="$1" fx="$2" wb="$3" wr="$4"
  local out line got_b got_r
  out=$(run "$fx")
  line=$(printf '%s' "$out" | grep -m1 'jobs read:')
  got_b=$(printf '%s' "$line" | sed -E 's/.*failing: ([0-9]+).*/\1/')
  got_r=$(printf '%s' "$line" | sed -E 's/.*required: ([0-9]+).*/\1/')
  if [ "$got_b" = "$wb" ] && [ "$got_r" = "$wr" ]; then
    echo "  PASS  $name (failing=$got_b required=$got_r)"; pass=$((pass+1))
  else
    echo "  FAIL  $name: wanted failing=$wb required=$wr, got failing=$got_b required=$got_r"; fail=$((fail+1))
  fi
}

says() {  # says <name> <fixture> <regex> <want: yes|no>
  local name="$1" fx="$2" re="$3" want="$4" out
  out=$(run "$fx")
  if printf '%s' "$out" | grep -qE "$re"; then got=yes; else got=no; fi
  if [ "$got" = "$want" ]; then echo "  PASS  $name"; pass=$((pass+1));
  else echo "  FAIL  $name: wanted $want for /$re/, got $got"; fail=$((fail+1)); fi
}

echo "ci-notify checks"
check "F1 all green -> nothing"                 $F/all-green.json      0 0
check "F2 required job failed"                  $F/required-failed.json 1 1
check "F3 advisory job: success + failed step"  $F/advisory-hidden.json 1 0
check "F4 advisory failure is not required"     $F/advisory-failed.json 1 0
check "F5 timed_out counts"                     $F/timed-out.json      1 1
check "F6 two jobs down, one advisory"          $F/mixed.json          2 1
check "F7 the notifier ignores itself"          $F/self-running.json   0 0

says "F1 says nothing to do"            $F/all-green.json      'nothing to do'                    yes
says "F2 calls it a defect"             $F/required-failed.json 'required job\(s\) failed'         yes
says "F3 names the hidden step failure" $F/advisory-hidden.json 'job reported success, but 1 step' yes
says "F3 does not call it a defect"     $F/advisory-hidden.json 'required job\(s\) failed'         no
says "F4 explains the third party"      $F/advisory-failed.json 'NASA GIBS was unreachable'        yes
says "F6 lists both failing jobs"       $F/mixed.json          'Chars chapter'                     yes

echo
echo "negative controls -- each MUST change the verdict"
ctl() {  # ctl <name> <fixture> <jq mutation> <must differ from>
  local name="$1" fx="$2" mut="$3" base="$4" tmp got
  tmp=$(mktemp); jq "$mut" "$fx" > "$tmp"
  got=$(run "$tmp" | grep -m1 'jobs read:' | sed -E 's/.*failing: ([0-9]+).*required: ([0-9]+).*/\1\/\2/')
  rm -f "$tmp"
  if [ "$got" != "$base" ]; then echo "  CAUGHT   $name ($base -> $got)"; pass=$((pass+1));
  else echo "  DEAD     $name: verdict stayed $base -- this check cannot fail"; fail=$((fail+1)); fi
}
ctl "C1 drop the failed step from the advisory job" $F/advisory-hidden.json \
    '(.jobs[] | select(.name|test("advisory")) | .steps) |= map(.conclusion="success")' "1/0"
ctl "C2 make the advisory job required by renaming it" $F/advisory-failed.json \
    '(.jobs[] | select(.name|test("advisory")) | .name) = "deterministic checks"' "1/0"
# C3 must green the job AND its steps. Greening only the conclusion leaves the
# failed step, which the step-aware path still catches -- so that mutation
# changes nothing and is a dead control. That is asserted as a check instead,
# immediately below, because it is the step path proving it is load-bearing.
ctl "C3 green a required failure, job and steps" $F/required-failed.json \
    '(.jobs[] | select(.conclusion=="failure")) |= (.conclusion="success" | .steps |= map(.conclusion="success"))' "1/1"
ctl "C4 fail a step inside an all-green run" $F/all-green.json \
    '(.jobs[0].steps[0].conclusion) = "failure"' "0/0"

echo
echo "the step path is load-bearing -- greening only the conclusion must NOT help"
tmp=$(mktemp)
jq '(.jobs[] | select(.conclusion=="failure") | .conclusion) = "success"' $F/required-failed.json > "$tmp"
got=$(run "$tmp" | grep -m1 'jobs read:' | sed -E 's/.*failing: ([0-9]+).*required: ([0-9]+).*/\1\/\2/')
rm -f "$tmp"
if [ "$got" = "1/1" ]; then
  echo "  PASS  S1 a failed step is still caught when the job claims success ($got)"; pass=$((pass+1))
else
  echo "  FAIL  S1 wanted 1/1 from the step path alone, got $got"; fail=$((fail+1))
fi

echo
echo "$((pass+fail)) checks, $pass passed, $fail failed"
[ "$fail" -eq 0 ] || exit 1
