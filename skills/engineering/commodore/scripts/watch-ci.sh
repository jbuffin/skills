#!/bin/zsh
# usage: watch-ci.sh <run-dir> <branch> [workflow]     (run in the background)
# Waits for every check run, commit status and Actions run on <branch>'s local head (with <workflow>, only its runs),
# then prints "<success|failure> | <name>: <conclusion> ; ...". Exits 0 when all pass; 1 on a red one, or when none
# appears within $WATCH_CI_DEADLINE seconds (600). Polls every $WATCH_CI_INTERVAL seconds (20). A failed run's log
# goes to <run-dir>/ci-<branch>-<sha7>.log; it prints that path and up to 20 failing lines.
[[ -z $1 || -z $2 || ! -f $1/team.env ]] && { sed -n 2,6p $0; exit 5; }
RUN=${1:A}; source $RUN/team.env
B=$2; WF=$3; REPO=${REPO:-$WORKTREE}
INTERVAL=${WATCH_CI_INTERVAL:-20}; DEADLINE=${WATCH_CI_DEADLINE:-600}
SHA=$(git -C $REPO rev-parse --verify -q $B) || { echo "branch $B not found in $REPO"; exit 1; }
# gh picks its repo from the working directory, so run it from the target repo, not wherever the coordinator started
cd $REPO || { echo "can't cd to $REPO"; exit 1; }
ERRF=$(mktemp); trap 'rm -f $ERRF' EXIT
NOW='if .status == "completed" then .conclusion else "pending" end'

# Sets RUNS and CHECKS to "<conclusion or pending>\t<name>" lines (RUNS adds the id); a failed read fails it whole.
snapshot() {
  local id got
  RUNS=$(gh run list --commit $SHA ${WF:+--workflow=$WF} --limit 200 --json databaseId,status,conclusion,workflowName \
    -q ".[] | [($NOW), .workflowName, .databaseId] | @tsv") || return
  if [[ -z $WF ]]; then
    CHECKS=$(gh api --paginate "repos/{owner}/{repo}/commits/$SHA/check-runs?per_page=100" \
      -q ".check_runs[] | ($NOW) + \"\t\" + .name") || return
    got=$(gh api --paginate "repos/{owner}/{repo}/commits/$SHA/status?per_page=100" \
      -q '.statuses[] | .state + "\t" + .context') || return
    CHECKS=$(print -rl -- $CHECKS $got)
  else
    CHECKS=
    for id in ${(f)RUNS}; do
      got=$(gh run view ${id##*$'\t'} --json jobs \
        -q '.jobs[] | (if (.conclusion // "") == "" then "pending" else .conclusion end) + "\t" + .name') || return
      CHECKS+=${got:+$got$'\n'}
    done
  fi
}

READ_AT=0
while true; do
  if snapshot 2>$ERRF; then
    READ_AT=$SECONDS
    # the deadline bounds only the wait for something to appear; a running check is waited on however long it takes
    if [[ -z $CHECKS && ( -z $WF || -z $RUNS ) ]]; then
      (( SECONDS >= DEADLINE )) && { echo "no ${WF:+$WF }check found for $B at $SHA"; exit 1; }
    elif ! print -r -- "$RUNS"$'\n'"$CHECKS" | grep -q $'^pending\t'; then
      break
    fi
  elif (( SECONDS - READ_AT >= DEADLINE )); then
    echo "can't read the checks for $B at $SHA; gh failed: $(tail -1 $ERRF)"; exit 1
  fi
  sleep $INTERVAL
done

# a run can fail with no job to show it, such as a startup failure
RED_RUNS=$(print -r -- $RUNS | grep -vE $'^(success|neutral|skipped)\t')
RC=0; PARTS=()
for line in ${(f)CHECKS} ${(f)RED_RUNS}; do
  CONCLUSION=${line%%$'\t'*}; NAME=${${line#*$'\t'}%%$'\t'*}
  [[ $CONCLUSION == (success|neutral|skipped) ]] || RC=1
  PARTS+=("$NAME: $CONCLUSION")
done
(( RC )) && RESULT=failure || RESULT=success
print -r -- "$RESULT | ${(j: ; :)PARTS}"
(( RC == 0 )) && exit 0
[[ -z $RED_RUNS ]] && exit 1
# The failed log goes to a file, so the coordinator gets the failing lines without fetching the log itself.
# Each --log-failed line is "<job>\t<step>\t<timestamp> <text>"; keep the text.
LOG=$RUN/ci-${B//[^A-Za-z0-9._-]/-}-${SHA[1,7]}.log
: > $LOG
for line in ${(f)RED_RUNS}; do
  gh run view ${line##*$'\t'} --log-failed >> $LOG 2>&1 \
    || echo "(gh run view --log-failed failed; the lines above are its error)" >> $LOG
done
echo "failed log: $LOG"
TEXT=$(cut -f3- $LOG | sed -E 's/^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?//')
FAILING=$(print -r -- $TEXT | grep -iE 'fail|error|panic|exception|assert' | head -20)
print -r -- "${FAILING:-$(print -r -- $TEXT | tail -20)}" | cut -c1-200
exit 1
