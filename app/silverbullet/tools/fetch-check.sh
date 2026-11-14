#!/usr/bin/env bash
# app/silverbullet/tools/fetch-check.sh <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <chromium> <cdp.py> <content.py> <work dir>
#
# Which marks in a space's notes make the client the recipe ships fetch an address or take a command, held
# against what silverbullet-sync turns away (checks.silverbullet-fetch; [[silverbullet-sync-fetch-mark-fence]]).
# The rig is image-rig.sh; the space is the one the setup seat makes at the primary name, filled with one note
# per spelling before the server starts (the listing is read at start); the probe is fetch-check.py, which
# signs a headless Chromium in, runs the member's actions over the notes and asks the worker's own content.py
# about the same bytes. A fetch is seen at the rig's front: every one the client asks the server for is a
# request for /.proxy/<host>/… in nginx's access log, whether or not the server could reach the host — and
# in the gate's build it reaches none.
set -euo pipefail
image=$1; compose=$2; conf=$3; gitlfs=$4; chromium=$5; cdp=$6; content=$7; work=$8
here=$(dirname "$(realpath "$0")")
# shellcheck source=image-rig.sh
. "$here/image-rig.sh"
fail() { echo "fetch-check: $*" >&2; exit 1; }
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
python3 "$here/fetch-check.py" --write-only --space-dir "$folder" --chromium x --base x --password-file x --content x
rig_server_start

CDP_PY=$cdp python3 "$here/fetch-check.py" --chromium "$chromium" --base "https://$PRIMARY:$FRONT_PORT" \
  --space-dir "$folder" --password-file "$ADMIN_PW_FILE" --content "$content" \
  --access-log "$RIG/nginx-access.log" --work "$RIG"
