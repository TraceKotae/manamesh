#!/usr/bin/env bash
# app/silverbullet/tools/address-check.sh <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <chromium> <cdp.py> <note_links.py> <work dir>
#
# obsidianai's addresses into a space, opened in the client the recipe ships (checks.silverbullet-addresses;
# [[silverbullet-image-in-gate]]). The rig is image-rig.sh; the space is the one the setup seat makes at the
# primary name, filled with files of awkward names before the server starts (the listing is read at start);
# the probe is address-check.py, which signs a headless Chromium in and asks the page which file it shows.
set -euo pipefail
image=$1; compose=$2; conf=$3; gitlfs=$4; chromium=$5; cdp=$6; notelinks=$7; work=$8
here=$(dirname "$(realpath "$0")")
# shellcheck source=image-rig.sh
. "$here/image-rig.sh"

fail() { echo "address-check: $*" >&2; exit 1; }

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
python3 "$here/address-check.py" --write-only --space-dir "$folder" --chromium x --base x --password-file x --note-links x
rig_server_start
CDP_PY=$cdp python3 "$here/address-check.py" --chromium "$chromium" --base "https://$PRIMARY:$FRONT_PORT" \
  --space-dir "$folder" --password-file "$ADMIN_PW_FILE" --note-links "$notelinks" --work "$RIG"
