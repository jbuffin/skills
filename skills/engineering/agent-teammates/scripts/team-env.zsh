# Sourced by the Codex, Copilot and Admiral driver operations, with D set to the team directory: team_env.py's rules.
# The variables and their defaults are in the team.env table in SKILL.md.
source ${0:A:h}/advisor-family.zsh
unset HARNESS   # HARNESS comes from team.env alone, never from the caller's environment
ADMIRAL_SHIP_ENV=$ADMIRAL_SHIP   # what the caller's environment holds; an autopilot caller may pass --ship only for that
[[ -f $D/team.env ]] && source $D/team.env
[[ -n $ADMIRAL_SHIP_ENV ]] && ADMIRAL_SHIP=$ADMIRAL_SHIP_ENV
: ${MODEL:=sonnet}; : ${ADVISOR:=opus}; : ${STALL_MIN:=10}; : ${PERMISSION_MODE:=auto}; : ${VIEWER:=none}
: ${LAUNCH_WAIT:=90}; : ${LAUNCH_POLL:=2}
: ${HARNESS:=claude}   # a team.env from before drivers has no HARNESS line; every earlier run was Claude
TEAM_SCRIPTS=${0:A:h}
# select_driver <harness> [name [where]]: sets TH, HARNESS_DRIVER (the harness's own driver) and DRIVER (the one the shared
# scripts call); on a bad name it prints why and returns 5.
select_driver() {
  local h=$1 what=${2:-harness} where=$3
  [[ $h =~ '^[a-z0-9-]+$' ]] || { echo "invalid $what '$h'${where:+ in $where}: use lowercase letters, digits and '-'"; return 5; }
  # as a harness, admiral would call itself
  [[ $h == admiral ]] && { echo "admiral is a host driver, not a harness: set $what to the harness and ADMIRAL_SHIP to the ship"; return 5; }
  [[ -d $TEAM_SCRIPTS/drivers/$h ]] || { echo "no driver for harness $h ($TEAM_SCRIPTS/drivers/$h)"; return 5; }
  TH=$h
  HARNESS_DRIVER=$TEAM_SCRIPTS/drivers/$h   # the teammate's harness's own driver; the admiral driver defers to it
  DRIVER=$HARNESS_DRIVER
  # under autopilot Admiral refuses codex and copilot boats, so those keep their own driver
  [[ -n $ADMIRAL_SHIP && ( $h == claude || $ADMIRAL_AUTOPILOT != 1 ) ]] && DRIVER=$TEAM_SCRIPTS/drivers/admiral
  return 0
}
if [[ -n $TEAMMATE_HARNESS ]]; then select_driver $TEAMMATE_HARNESS TEAMMATE_HARNESS || exit 5
else select_driver $HARNESS HARNESS $D/team.env || exit 5; fi
: ${CMUX:=${CMUX_BUNDLED_CLI_PATH:-/Applications/cmux.app/Contents/Resources/bin/cmux}}
REG=$D/teammates.tsv     # name id tasked-epoch|closed viewer-ref|- workdir harness (a five-column row is the run's harness)
mkdir -p $D/reports; [[ -e $REG ]] || touch $REG 2>/dev/null   # quiet in a writer's sandbox, which can't write here
