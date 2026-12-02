# app/silverbullet/tools/image-rig.sh — the pod's own image as a rig, without docker (ADR-0091;
# [[silverbullet-image-in-gate]]). Sourced: by image-check.sh and address-check.sh in the build
# (checks.silverbullet-image, checks.silverbullet-addresses), and by hand on a workstation that has nix
# and no docker (README §Trying the image without docker).
#
# What it runs is the pod's own files: the recipe's image unpacked layer by layer (the server in it is
# a static binary, so it runs on the sandbox's loopback with no container), the setup seat's script and
# both seats' environments read out of compose.yaml, and config/nginx.conf in front of it ending TLS
# with a certificate made here for the names its `server_name` line carries. Two things the pod has are
# stood in for: the two secrets its env file carries (a password and a client secret, made here, never
# printed), and GitLab — a bare repository on disk is the twin, reached by a file:// URL, Git LFS
# objects included. One thing is swapped: the seats' two absolute paths, /data and /silverbullet, become
# the rig's folders, because a build cannot create /data.
#
# Needs on PATH: bash, git, curl, python3 with yaml, openssl, nginx, jq; git-lfs is given by path.
#
#   rig_up <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <work dir>
#       -> RIG ROOTFS DATA SB_PORT FRONT_PORT FRONT_CERT PRIMARY SPACE_HOST TWIN_DIR TWIN_URL TWIN_WORK
#          ADMIN_PW_FILE PROVIDER_ID ISSUER IMAGE_VERSION, the server answering on 127.0.0.1:$SB_PORT and
#          the front on 127.0.0.1:$FRONT_PORT; everything stopped again when the caller exits
#   rig_server_start / rig_server_stop   the server alone (a scenario restarts it)
#   rig_seat <command…>                  run a program as the server's seat would: the seat's environment,
#                                        where msa2's programs run theirs through `docker exec` — the
#                                        bundles' `"seat": []` says the sandbox is the seat
#   rig_bundle <file> [former address] / rig_watch_bundle <file> <state file>
#                                        the two msa2 programs' input, the rig's shape, for the twin at
#                                        $TWIN_URL; a former address is what a declaration names when the
#                                        twin has moved (hosts/msa2/silverbullet-users.nix, `formerly`)
#   rig_twin_head / rig_space_head       where the twin ($TWIN_DIR — a scenario that moves it sets both
#                                        that and TWIN_URL) and the space's clone stand
#   rig_down                             stop everything (rig_up traps it on EXIT)

rig_say() { echo "rig: $*"; }
rig_fail() { echo "rig: $*" >&2; exit 1; }

rig_unpack() { # image.tar
  mkdir -p "$RIG/img" "$ROOTFS"
  tar -xf "$1" -C "$RIG/img"
  python3 - "$RIG/img/manifest.json" > "$RIG/layers.txt" <<'PY' || rig_fail "the image's manifest could not be read"
import json, sys
m = json.load(open(sys.argv[1]))
assert len(m) == 1, "one image per archive"
print("\n".join(m[0]["Layers"]))
PY
  while read -r layer; do
    tar -xf "$RIG/img/$layer" -C "$ROOTFS" --exclude='dev/*' || rig_fail "layer $layer did not unpack"
  done < "$RIG/layers.txt"
  [ -x "$ROOTFS/silverbullet" ] || rig_fail "the image holds no /silverbullet"
  IMAGE_VERSION=$(python3 - "$RIG/img/manifest.json" "$RIG/img" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))[0]
cfg = json.load(open(f"{sys.argv[2]}/{m['Config']}"))
print(cfg.get("config", {}).get("Labels", {}).get("org.opencontainers.image.version", "unlabelled"))
PY
  )
  rig_say "image $IMAGE_VERSION unpacked: $(wc -l < "$RIG/layers.txt") layers, /silverbullet $(stat -c %s "$ROOTFS/silverbullet") bytes"
}

rig_compose() { # compose.yaml -> setup.sh setup.env server.env
  python3 - "$1" "$RIG" <<'PY' || rig_fail "compose.yaml: see the line above"
import shlex, sys, yaml

compose, rig = sys.argv[1], sys.argv[2]
services = yaml.safe_load(open(compose))["services"]
setup, server = services["setup"], services["silverbullet"]
cmd = setup["command"]
if not (isinstance(cmd, list) and len(cmd) == 1 and isinstance(cmd[0], str)):
    sys.exit("the setup seat's command is not one script, the one form this rig runs")
script = cmd[0].replace("$$", "$")  # `$$` is compose's spelling of `$`
if "/silverbullet setup /data" not in script or script.count("/data") < 3:
    sys.exit("the setup seat's script no longer names /silverbullet and /data as this rig expects")
# the two absolute paths of the pod, swapped for the rig's folders; nothing else is changed
script = script.replace("/silverbullet setup", "$ROOTFS/silverbullet setup").replace("/data", "$DATA")
open(f"{rig}/setup.sh", "w").write(script)


def env_file(env, path):
    if not isinstance(env, dict):
        sys.exit(f"{path}: the seat's environment is not a mapping")
    with open(path, "w") as f:
        for key, value in env.items():
            value = str(value).replace("$$", "$")
            if value.startswith("${"):  # from the pod's env file (sops): the rig stands it in, see rig_up
                f.write(f"# {key}: a stand-in, set by the rig\n")
            else:
                f.write(f"export {key}={shlex.quote(value)}\n")


env_file(setup.get("environment"), f"{rig}/setup.env")
env_file(server.get("environment"), f"{rig}/server.env")
PY
}

rig_setup() { # the pod's setup seat, on an empty data folder
  mkdir -p "$DATA"
  # a chain, not set -e: the || makes this subshell a condition, where bash ignores errexit
  ( set -u
    . "$RIG/setup.env" &&
    export SB_ADMIN_PASSWORD SB_OIDC_CLIENT_SECRET ROOTFS DATA &&
    sh "$RIG/setup.sh" ) > "$RIG/setup.log" 2>&1 || { cat "$RIG/setup.log"; rig_fail "the setup seat refused (above)"; }
  grep -q '^setup: ok' "$RIG/setup.log" || { cat "$RIG/setup.log"; rig_fail "the setup seat did not say ok"; }
  PROVIDER_ID=$(sh -c '. "$1"; echo "$OIDC_PROVIDER_ID"' sh "$RIG/setup.env")
  ISSUER=$(sh -c '. "$1"; echo "$OIDC_ISSUER"' sh "$RIG/setup.env")
  PRIMARY=$(sh -c '. "$1"; echo "${PRIMARY_URL#https://}"' sh "$RIG/setup.env")
  [ -n "$PROVIDER_ID" ] && [ -n "$ISSUER" ] && [ -n "$PRIMARY" ] || rig_fail "the setup seat's environment names no provider, issuer or primary URL"
  rig_say "setup: $(tail -n 1 "$RIG/setup.log" | cut -c1-160)"
}

rig_server_start() {
  ( set -eu
    . "$RIG/server.env"
    export SB_HOSTNAME=127.0.0.1 SB_PORT SILVERBULLET_GITLAB_TOKEN HOME="$RIG/home" PATH="$RIG/bin:$PATH"
    exec "$ROOTFS/silverbullet" "$DATA" ) >> "$RIG/server.log" 2>&1 &
  SERVER_PID=$!
  local t0 now
  t0=$(date +%s)
  until curl -fsS -o /dev/null "http://127.0.0.1:$SB_PORT/.ping" 2>/dev/null; do
    kill -0 "$SERVER_PID" 2>/dev/null || { tail -n 20 "$RIG/server.log"; rig_fail "the server exited before it answered"; }
    now=$(date +%s); [ $((now - t0)) -lt 60 ] || rig_fail "the server did not answer /.ping within 60 s"
    sleep 0.2
  done
}

rig_server_stop() {
  if [ -n "${SERVER_PID:-}" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
    kill "$SERVER_PID"; wait "$SERVER_PID" 2>/dev/null || true
  fi
  SERVER_PID=
}

rig_front() { # nginx.conf -> nginx ending TLS on 127.0.0.1:$FRONT_PORT with the pod's config
  cp "$1" "$RIG/pod.conf"
  # The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
  # beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
  # this door's own rules, alone, as before the rule.
  : > "$RIG/refuse-ambiguous-paths.conf"
  swap() { # exact-line pattern (after leading blanks), replacement ('' deletes the line)
    local n
    n=$(grep -c -E "^[[:space:]]*$1\$" "$RIG/pod.conf" || true)
    [ "$n" = 1 ] || rig_fail "expected exactly one line '$1' in the pod's nginx.conf, found $n"
    if [ -n "$2" ]; then sed -i -E "s|^([[:space:]]*)$1\$|\\1$2|" "$RIG/pod.conf"; else sed -i -E "\\|^[[:space:]]*$1\$|d" "$RIG/pod.conf"; fi
  }
  swap 'upstream silverbullet_app \{ server 127\.0\.0\.1:3000; \}' "upstream silverbullet_app { server 127.0.0.1:$SB_PORT; }"
  swap 'listen 443 ssl;'                "listen 127.0.0.1:$FRONT_PORT ssl;"
  swap 'listen \[::\]:443 ssl;'         ''
  swap 'ssl_certificate +/etc/tls/fullchain\.pem;' "ssl_certificate $RIG/front.crt;"
  swap 'ssl_certificate_key /etc/tls/key\.pem;'    "ssl_certificate_key $RIG/front.key;"
  swap 'listen 80;'                     "listen unix:$RIG/plain.sock;"
  swap 'listen \[::\]:80;'              ''
  # the names the pod answers, from its own server_name line: the first is the primary, the second a
  # space's own hostname
  local names
  names=$(sed -n -E 's/^[[:space:]]*server_name (.*);$/\1/p' "$RIG/pod.conf" | head -n 1)
  SPACE_HOST=$(echo "$names" | awk '{print $2}')
  [ "$(echo "$names" | awk '{print $1}')" = "$PRIMARY" ] || rig_fail "nginx.conf's first server_name is not the setup seat's primary host ($names vs $PRIMARY)"
  [ -n "$SPACE_HOST" ] || rig_fail "nginx.conf names no second hostname for a space of its own"
  local alt="DNS:$PRIMARY"
  for n in $names; do [ "$n" = "$PRIMARY" ] || alt="$alt,DNS:$n"; done
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 3 \
    -keyout "$RIG/front.key" -out "$RIG/front.crt" -subj "/CN=$PRIMARY" \
    -addext "subjectAltName=$alt" -addext "basicConstraints=critical,CA:TRUE" > /dev/null 2>&1 \
    || rig_fail "openssl could not make the rig's certificate"
  FRONT_CERT=$RIG/front.crt
  local temps="client_body_temp_path $RIG/ngx-cb; proxy_temp_path $RIG/ngx-px; fastcgi_temp_path $RIG/ngx-fc; uwsgi_temp_path $RIG/ngx-uw; scgi_temp_path $RIG/ngx-sc;"
  cat > "$RIG/front.conf" <<CONF
pid $RIG/front.pid;
error_log $RIG/nginx-error.log warn;
events { worker_connections 64; }
http {
  access_log $RIG/nginx-access.log;
  $temps
  include $RIG/pod.conf;
}
CONF
  nginx -p "$RIG" -c "$RIG/front.conf" -e "$RIG/nginx-error.log" -g 'daemon off;' &
  FRONT_PID=$!
  local t0 now
  t0=$(date +%s)
  until curl -fsS -o /dev/null --cacert "$FRONT_CERT" --connect-to "$PRIMARY:443:127.0.0.1:$FRONT_PORT" "https://$PRIMARY/.ping" 2>/dev/null; do
    kill -0 "$FRONT_PID" 2>/dev/null || { cat "$RIG/nginx-error.log"; rig_fail "nginx exited"; }
    now=$(date +%s); [ $((now - t0)) -lt 30 ] || { cat "$RIG/nginx-error.log"; rig_fail "the front did not answer within 30 s"; }
    sleep 0.2
  done
  rig_say "front: $(nginx -v 2>&1 | sed 's/^nginx version: //') ending TLS for $names on 127.0.0.1:$FRONT_PORT"
}

rig_twin() { # a bare repository standing in for the twin on GitLab, with a vault-like tree and one LFS-routed file
  TWIN_DIR=$RIG/twin.git
  git init -q --bare -b main "$TWIN_DIR"
  TWIN_URL="file://$TWIN_DIR"
  TWIN_WORK=$RIG/twin-work
  git init -q -b main "$TWIN_WORK"
  printf '*.pdf filter=lfs diff=lfs merge=lfs -text\n' > "$TWIN_WORK/.gitattributes"
  printf -- '---\ntitle: Research\n---\n\nThe vault, as the rig has it. See [[Folder/Deep Note]].\n' > "$TWIN_WORK/index.md"
  mkdir -p "$TWIN_WORK/Folder"
  printf '# Deep Note\n\nIn a folder.\n' > "$TWIN_WORK/Folder/Deep Note.md"
  { printf '%%PDF-1.4 the rig\n'; head -c 4000 /dev/urandom; } > "$TWIN_WORK/doc.pdf"
  # a chain, not set -e: the || makes this subshell a condition, where bash ignores errexit
  ( set -u; cd "$TWIN_WORK" &&
    . "$RIG/server.env" && export PATH="$RIG/bin:$PATH" &&
    git add -A && git commit -q -m 'the vault, as the rig has it' &&
    git remote add origin "$TWIN_URL" &&
    git push -q origin main ) > "$RIG/twin.log" 2>&1 || { cat "$RIG/twin.log"; rig_fail "the twin could not be made"; }
  [ "$(git -C "$TWIN_WORK" cat-file -p HEAD:doc.pdf | head -n 1)" = 'version https://git-lfs.github.com/spec/v1' ] \
    || rig_fail "the twin's PDF is not an LFS pointer: the pod's settings did not route it"
  rig_say "twin: $TWIN_URL at $(rig_twin_head | cut -c1-8), the PDF an LFS pointer with its object uploaded"
}

rig_twin_head() { git --git-dir="$TWIN_DIR" rev-parse refs/heads/main; }
rig_space_head() { git -C "$DATA/spaces/research-de" rev-parse HEAD 2>/dev/null || echo none; }

rig_bundle() { # <file> [former address] — the accounts check's input, msa2's shape
  python3 - "$1" "${2:-}" <<PY
import json, os, sys
sync = {"vault": "research-de", "url": "$TWIN_URL", "branch": "main", "pullIntervalSecs": 3600}
if sys.argv[2]:
    sync["formerly"] = sys.argv[2]
json.dump({
    "users": {"daniel": {"fullName": "Daniel", "email": "daniel@example.invalid", "enabled": True}},
    "spaces": {
        "Notes": {"binding": {"prefix": ""}, "members": ["daniel"]},
        "Research DE": {"binding": {"host": "$SPACE_HOST"}, "members": ["daniel"], "folder": "spaces/research-de",
                             "sync": sync},
    },
    "provider_id": "$PROVIDER_ID", "issuer": "$ISSUER", "password_file": "$ADMIN_PW_FILE",
    "address": "127.0.0.1", "port": $FRONT_PORT, "seat": [], "data_dir": "$DATA",
}, open("$1", "w"), indent=1)
PY
}

rig_watch_bundle() { # <file> <state file> — the look's input
  python3 - "$1" "$2" <<PY
import json, sys
json.dump({
    "spaces": {"Research DE": {"folder": "spaces/research-de",
                                    "sync": {"vault": "research-de", "url": "$TWIN_URL", "branch": "main", "pullIntervalSecs": 3600}}},
    "seat": [], "password_file": "$ADMIN_PW_FILE", "state_file": sys.argv[2],
    "address": "127.0.0.1", "port": $FRONT_PORT, "data_dir": "$DATA",
}, open(sys.argv[1], "w"), indent=1)
PY
}

rig_seat() { # <command…> — run a program as the server's seat runs one: its environment, its git, its git-lfs
  ( set -eu
    . "$RIG/server.env"
    export SILVERBULLET_GITLAB_TOKEN HOME="$RIG/home" PATH="$RIG/bin:$PATH"
    exec "$@" )
}

rig_down() {
  rig_server_stop
  if [ -n "${FRONT_PID:-}" ] && kill -0 "$FRONT_PID" 2>/dev/null; then kill "$FRONT_PID"; wait "$FRONT_PID" 2>/dev/null || true; fi
  FRONT_PID=
}

rig_up() { # <image.tar> <compose.yaml> <nginx.conf> <git-lfs> <work dir>
  RIG=$(realpath "$5"); mkdir -p "$RIG/bin" "$RIG/home"
  ROOTFS=$RIG/rootfs; DATA=$RIG/data
  : "${SB_PORT:=3000}" "${FRONT_PORT:=8443}"
  SERVER_PID=; FRONT_PID=
  trap rig_down EXIT
  # the seats' PATH has git-lfs at /usr/local/bin; here it is the same file under that name, beside git
  ln -sfn "$4" "$RIG/bin/git-lfs"
  export PATH="$RIG/bin:$PATH" GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL="$RIG/home/.gitconfig"
  export GIT_AUTHOR_NAME=rig GIT_AUTHOR_EMAIL=rig@example.invalid GIT_COMMITTER_NAME=rig GIT_COMMITTER_EMAIL=rig@example.invalid
  touch "$GIT_CONFIG_GLOBAL"
  # the two secrets the pod's env file carries, stood in: made here, written to the files the programs
  # read them from, never printed
  SB_ADMIN_PASSWORD=$(head -c 24 /dev/urandom | base64 | tr -d '/+=' | cut -c1-24)
  SB_OIDC_CLIENT_SECRET=$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
  SILVERBULLET_GITLAB_TOKEN=rig-token-never-sent
  ADMIN_PW_FILE=$RIG/admin.pw
  (umask 077; printf '%s\n' "$SB_ADMIN_PASSWORD" > "$ADMIN_PW_FILE")
  export SB_PORT FRONT_PORT SB_ADMIN_PASSWORD SB_OIDC_CLIENT_SECRET SILVERBULLET_GITLAB_TOKEN
  rig_unpack "$1"
  rig_compose "$2"
  rig_setup
  rig_twin
  rig_server_start
  rig_front "$3"
  export RIG ROOTFS DATA FRONT_CERT PRIMARY SPACE_HOST TWIN_DIR TWIN_URL TWIN_WORK ADMIN_PW_FILE PROVIDER_ID ISSUER IMAGE_VERSION
  export CURL_CA_BUNDLE=$FRONT_CERT
}
