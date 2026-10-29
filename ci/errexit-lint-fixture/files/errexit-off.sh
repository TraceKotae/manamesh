#!/usr/bin/env bash
# The same lines without errexit: the guard does run, so the .sh pass must not red it.
v=$(cat /nonexistent/config)
[ -n "$v" ] || { echo "no config" >&2; exit 1; }
