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
CDP_PY=$cdp python3 "$here/code-check.py" --chromium "$chromium" --base "https://$PRIMARY:$FRONT_PORT" \
  --space-dir "$folder" --password-file "$ADMIN_PW_FILE" --content "$content" \
  --access-log "$RIG/nginx-access.log" --work "$RIG"
