# silverbullet-spaces until 2026-10-27: a stopped pod's docker failure ended the run before the
# line written for it.
set -uo pipefail
addr=$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' silverbullet-sidecar 2>/dev/null)
if [ "$(docker inspect -f '{{.State.Running}}' silverbullet-app 2>/dev/null)" != true ] || [ -z "$addr" ]; then
  echo "unread: silverbullet-app is not running — nothing pushed"
  exit 0
fi
