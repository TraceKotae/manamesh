#!/usr/bin/env bash
# app/silverbullet/tools/code-check.sh <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <chromium> <cdp.py> <content.py> <work dir>
#
# What the client the recipe ships runs out of a space's files, held against what silverbullet-sync turns
# away (checks.silverbullet-code; [[silverbullet-sync-space-lua-fence]]). The rig is image-rig.sh; the
# space is the one the setup seat makes at the primary name, filled with one file per spelling before the
# server starts (the listing is read at start); the probe is code-check.py, which signs a headless
# Chromium in, opens the files and asks the worker's own content.py about the same bytes.
set -euo pipefail
image=$1; compose=$2; conf=$3; gitlfs=$4; chromium=$5; cdp=$6; content=$7; work=$8
here=$(dirname "$(realpath "$0")")
# shellcheck source=image-rig.sh
. "$here/image-rig.sh"

fail() { echo "code-check: $*" >&2; exit 1; }

rig_up "$image" "$compose" "$conf" "$gitlfs" "$work"
# the first space's folder, from the setup seat's own record of it
folder=$(python3 - "$DATA" <<'PY'
import json, os, sys
data = sys.argv[1]
spaces = json.load(open(os.path.join(data, "spaces.json")))
entries = spaces.values() if isinstance(spaces, dict) else spaces
for s in entries:
    if isinstance(s, dict) and s.get("name") == "Notes":
        f = s.get("folder") or ""
        print(f if f.startswith("/") else os.path.join(data, f))
        break
else:
    sys.exit("spaces.json names no space Notes: " + json.dumps(spaces)[:300])
PY
) || fail "the first space's folder could not be read from spaces.json"
[ -d "$folder" ] || fail "the first space's folder $folder is not there"
rig_server_stop
python3 "$here/code-check.py" --write-only --space-dir "$folder" --chromium x --base x --password-file x --content x
rig_server_start

# The contrast for a web page from the space ([[silverbullet-html-file-runs-as-page]]): the front once more
# on a port of its own, from the same config without the one line that sends the page policy. A cookie
# is the host's whatever the port, so the browser is signed in there too; a page's script must run there,
# or the look at the real front — where it must not — could not have seen one run.
BARE_PORT=$((FRONT_PORT + 1))
cp "$RIG/pod.conf" "$RIG/bare.pod.conf"
[ "$(grep -c 'add_header Content-Security-Policy' "$RIG/bare.pod.conf")" = 1 ] \
  || fail "the pod's nginx.conf sends the page policy in not exactly one line: the contrast cannot be made"
sed -i -e '/add_header Content-Security-Policy/d' \
  -e "s|listen 127.0.0.1:$FRONT_PORT ssl;|listen 127.0.0.1:$BARE_PORT ssl;|" \
  -e "s|listen unix:$RIG/plain.sock;|listen unix:$RIG/bare-plain.sock;|" "$RIG/bare.pod.conf"
grep -q "listen 127.0.0.1:$BARE_PORT ssl;" "$RIG/bare.pod.conf" || fail "the bare front's port was not set"
sed -e "s|$RIG/front.pid|$RIG/bare.pid|" -e "s|$RIG/nginx-access.log|$RIG/bare-access.log|" \
  -e "s|$RIG/ngx-|$RIG/bare-ngx-|g" -e "s|$RIG/pod.conf|$RIG/bare.pod.conf|" "$RIG/front.conf" > "$RIG/bare.conf"
grep -q "include $RIG/bare.pod.conf;" "$RIG/bare.conf" || fail "the bare front does not include its own config"
nginx -p "$RIG" -c "$RIG/bare.conf" -e "$RIG/bare-error.log" -g 'daemon off;' &
BARE_PID=$!
trap 'kill "$BARE_PID" 2>/dev/null || true; rig_down' EXIT
for _ in $(seq 1 150); do
  curl -fsS -o /dev/null --cacert "$FRONT_CERT" --connect-to "$PRIMARY:443:127.0.0.1:$BARE_PORT" "https://$PRIMARY/.ping" 2>/dev/null && break
  kill -0 "$BARE_PID" 2>/dev/null || { cat "$RIG/bare-error.log"; fail "the bare front's nginx exited"; }
  sleep 0.2
done
curl -fsS -o /dev/null --cacert "$FRONT_CERT" --connect-to "$PRIMARY:443:127.0.0.1:$BARE_PORT" "https://$PRIMARY/.ping" \
  || fail "the bare front did not answer within 30 s"

CDP_PY=$cdp python3 "$here/code-check.py" --chromium "$chromium" --base "https://$PRIMARY:$FRONT_PORT" \
  --bare-base "https://$PRIMARY:$BARE_PORT" \
  --space-dir "$folder" --password-file "$ADMIN_PW_FILE" --content "$content" \
  --access-log "$RIG/nginx-access.log" --work "$RIG"
