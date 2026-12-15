#!/bin/bash
# Runs the daily data steps and pushes one commit per step to GitHub.
# Started by launchd (~/Library/LaunchAgents/com.tharun.timesfm-daily.plist)
# at 09:00, 15:00 and 21:00, on login, and after the Mac wakes if a run was missed.
# The GitHub Actions workflow (.github/workflows/daily-update.yml) does the same
# job in the cloud when the Mac is off; whichever runs first does each step.
#
# Works in its own clone (~/.timesfm-daily) so it never touches your working copy.
# Usage: daily_commit.sh            -> run whatever is due today
#        daily_commit.sh prices|report|log   -> force one step

main() {
  set -uo pipefail
  export PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin
  local REPO="$HOME/.timesfm-daily"
  local PY="/Users/tharun/Python_Folders/Times_FM/.venv/bin/python"
  local REMOTE="https://github.com/tharun-duggi/Times_FM.git"

  echo "=== $(date) ==="
  if [ ! -d "$REPO/.git" ]; then
    git clone -q -b tharun "$REMOTE" "$REPO" || { echo "clone failed"; return 1; }
  fi
  cd "$REPO" || return 1
  git config user.name "tharunduggi"
  git config user.email "duggitharun909@gmail.com"
  git checkout -q tharun
  # This clone is automation-only: always start from GitHub's latest state, so a
  # step the cloud workflow already did today is seen as done and skipped.
  if git fetch -q origin; then
    git reset -q --hard origin/tharun
  else
    echo "fetch failed (offline?), continuing with local state"
  fi

  local steps="${1:-$("$PY" scripts/daily_update.py pending)}"
  [ -z "$steps" ] && echo "nothing due"

  local s msg
  for s in $steps; do
    "$PY" scripts/daily_update.py "$s" || { echo "step $s failed"; continue; }
    case "$s" in
      prices) msg="Update daily closing prices" ;;
      report) msg="Add daily market report" ;;
      log)    msg="Log daily data status" ;;
    esac
    git add data reports logs
    git diff --cached --quiet || git commit -q -m "$msg ($(date +%Y-%m-%d))"
  done

  # Push anything not yet on GitHub (including commits from a run that was offline).
  if [ -n "$(git log origin/tharun..tharun --oneline 2>/dev/null)" ]; then
    if ! git push -q origin tharun; then
      # Cloud run pushed first; drop ours; the next run recomputes what is due.
      echo "push rejected; resetting to GitHub state"
      git fetch -q origin && git reset -q --hard origin/tharun
      return 0
    fi
    echo "pushed tharun"
    # The contribution graph counts the default branch (main), so mirror there.
    git push -q origin tharun:main && echo "pushed main" || echo "main has diverged from tharun; not pushed"
  fi
}
main "$@"
