# recording-lane-reporter until 2026-10-27: the status read on the line after the assignment,
# where errexit never lets a checker that said 3 or crashed reach it.
set -uo pipefail
why="$(mktemp)"
err="$(timeout 150 recording-lane-check --env-file /run/env 2>"$why")"
rc=$?
case "$rc" in
  0) echo "clear" ;;
  3) echo "unread — nothing pushed"; exit 0 ;;
  *) echo "the checker ended $rc — pushing checker-crashed" ;;
esac
