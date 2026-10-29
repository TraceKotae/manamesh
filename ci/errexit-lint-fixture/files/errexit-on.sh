#!/usr/bin/env bash
# A tool that turns errexit on itself: the guard below is written for the read's failure, which
# errexit never lets reach it — the .sh pass must red it.
set -euo pipefail
v=$(cat /nonexistent/config)
[ -n "$v" ] || { echo "no config" >&2; exit 1; }
