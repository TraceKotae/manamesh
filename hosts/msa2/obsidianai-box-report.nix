# hosts/msa2/obsidianai-box-report.nix — the box's self-test script as a snippet, so its one branch can
# be fired at build (checks.obsidianai-box-report); the mold of ./obsidianai-doors-report.nix.
#
# The checker reads, decides and pushes by itself (./obsidianai-box/box_check.py). What is left for the
# shell is the case in which the checker is not there to push: it crashed. Then the row is told so at
# once — `checker-crashed` — instead of being left to its heartbeat. The push is best-effort and never
# fails the unit.
#
# ⚠ Comments stay out here, never inside the '' text — the text is the unit's script.
{ check, curl, pushUrl, tokenFile, args }:
''
  set -uo pipefail
  if ! ${check} ${args}; then
    echo "obsidianai-box: the checker crashed"
    tok="$(cat ${tokenFile})"
    ${curl} -fsS -m 10 -X POST -H "Authorization: Bearer $tok" \
      "${pushUrl}?success=false&error=checker-crashed" >/dev/null 2>&1 || true
  fi
''
