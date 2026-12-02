#!/usr/bin/env bash
# app/matrix/tools/route-refusal-test.sh <nginx> <app/matrix/config/nginx.conf>
#
# The door's routes, read from the request as it was sent, proven against a real nginx
# ([[nginx-path-rules-estate]]; checks.matrix-route-refusal). The config under test is the file the pod
# mounts, with its build-hostile lines swapped: its listener and its three upstreams become unix sockets,
# its certificate lines go, and the well-known folder moves here. Behind it stand fixture apps that answer
# every request with the request they were handed, in a header — so each case is read back twice: did
# nginx refuse it, and if not, which program got it and what did that program get.
#
# A refused case is 404 and reaches no program. A passed case reaches the right one exactly as sent (the
# MatrixRTC service gets its prefix stripped: its proxy_pass carries a path of its own).
#
# The same walk-arounds are then fired at the config with the refusal line taken out, and must reach
# Synapse there: that is the shape of 2026-11-30, when Synapse answered one with a 401 asking for an
# admin's token. If they stop being let through there, this script can no longer see the hole it is for.
#
# What it cannot see: how Synapse itself picks a resource (its first path segments as sent, measured on the
# live door 2026-11-30) and HTTP/2, which a unix socket without TLS does not speak.
set -euo pipefail
ngx=$1
conf=$(realpath "$2")
d=$(mktemp -d)
fails=0

temps() { # $1 = prefix for this process's temp dirs
  printf 'client_body_temp_path %s/%s-cb; proxy_temp_path %s/%s-px; fastcgi_temp_path %s/%s-fc; uwsgi_temp_path %s/%s-uw; scgi_temp_path %s/%s-sc;' \
    "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1"
}

# --- the fixture apps: each says who it is and what it was handed ---------------------------------
{
  echo "pid $d/app.pid; error_log $d/error.log warn; events { worker_connections 64; }"
  echo "http { access_log off; $(temps app)"
  for app in synapse lkjwt whatsapp; do
    echo "  server { listen unix:$d/$app.sock;"
    echo "    location / { add_header X-App $app always; add_header X-Seen \"\$request_uri\" always; return 200 \"$app\\n\"; } }"
  done
  echo "}"
} > "$d/run-app.conf"

# --- the pod's config, its build-hostile lines swapped ----------------------------------------------
cp "$conf" "$d/pod.conf" && chmod u+w "$d/pod.conf"   # the store's copy is read-only
# The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
# beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
# this door's own rules, alone, as before the rule.
: > "$d/refuse-ambiguous-paths.conf"
swap() { # file, exact-line pattern (after leading blanks), replacement ('' deletes the line)
  local n
  n=$(grep -c -E "^[[:space:]]*$2\$" "$1" || true)
  [ "$n" = 1 ] || { echo "route-refusal-test: expected exactly one line '$2' in $1, found $n"; exit 1; }
  if [ -n "$3" ]; then sed -i -E "s|^([[:space:]]*)$2\$|\\1$3|" "$1"; else sed -i -E "\\|^[[:space:]]*$2\$|d" "$1"; fi
}
swap "$d/pod.conf" 'upstream synapse \{ server 127\.0\.0\.1:8008; \}'   "upstream synapse { server unix:$d/synapse.sock; }"
swap "$d/pod.conf" 'upstream lkjwt \{ server 127\.0\.0\.1:8080; \}'     "upstream lkjwt { server unix:$d/lkjwt.sock; }"
swap "$d/pod.conf" 'upstream whatsapp \{ server 127\.0\.0\.1:29318; \}' "upstream whatsapp { server unix:$d/whatsapp.sock; }"
swap "$d/pod.conf" 'listen 443 ssl;'                                   "listen unix:$d/front.sock;"
swap "$d/pod.conf" 'http2 on;'                                         ''
swap "$d/pod.conf" 'ssl_certificate +/etc/tls/fullchain\.pem;'         ''
swap "$d/pod.conf" 'ssl_certificate_key /etc/tls/key\.pem;'            ''
swap "$d/pod.conf" 'alias /etc/nginx/well-known/;'                     "alias $d/well-known/;"
mkdir -p "$d/well-known"
echo '{"m.homeserver":{"base_url":"https://matrix.manamesh.org"}}' > "$d/well-known/client"

# the same config without the refusal: the shape the walk-arounds got through
cp "$d/pod.conf" "$d/pod-old.conf"
swap "$d/pod-old.conf" 'if \(\$matrix_route_as_sent = 0\) \{ return 404; \}' ''

front() { # $1 = name, $2 = the server{} file it includes — its own file, never one it includes
  cat > "$d/run-$1.conf" <<EOF
pid $d/$1.pid; error_log $d/error.log warn; events { worker_connections 64; }
http { access_log off; $(temps "$1") include $2; }
EOF
}
front front "$d/pod.conf"
front old "$d/pod-old.conf"

started=()
start() { "$ngx" -p "$d" -c "$d/run-$1.conf" -e "$d/error.log" || { cat "$d/error.log"; exit 1; }; started+=("$1"); }
stop() { # each started nginx, waited out: the next one binds the same sockets
  local c pid
  for c in "${started[@]}"; do
    [ -s "$d/$c.pid" ] || continue
    pid=$(cat "$d/$c.pid"); kill -QUIT "$pid" 2>/dev/null || continue
    for _ in $(seq 50); do kill -0 "$pid" 2>/dev/null || break; sleep 0.1; done
  done
}
trap stop EXIT
start app
start front

ask() { # path → "status app seen" ('-' for app and seen when no program was asked; silverbullet's read_back)
  local h
  h=$(curl --path-as-is -s -o /dev/null -D - --unix-socket "$d/front.sock" \
        -H 'Host: matrix.manamesh.org' "http://matrix.manamesh.org$1" | tr -d '\r')
  printf '%s %s %s\n' "$(sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p' <<<"$h" | grep . || echo 000)" \
    "$(sed -n 's/^[Xx]-[Aa]pp: //p' <<<"$h" | grep . || echo -)" \
    "$(sed -n 's/^[Xx]-[Ss]een: //p' <<<"$h" | grep . || echo -)"
}
passed() { # path app seen-as
  local got; got=$(ask "$1")
  if [ "$got" = "200 $2 $3" ]; then echo "ok      passed  $1 -> $2 as $3"
  else echo "FAIL    passed  $1: wanted 200 $2 $3, got $got"; fails=$((fails + 1)); fi
}
static() { # path
  local got; got=$(ask "$1")
  if [ "$got" = "200 - -" ]; then echo "ok      served  $1 from the folder"
  else echo "FAIL    served  $1: wanted 200 from the folder, got $got"; fails=$((fails + 1)); fi
}
refused() { # path
  local got; got=$(ask "$1")
  if [ "$got" = "404 - -" ]; then echo "ok      refused $1"
  else echo "FAIL    refused $1: wanted 404 and no program asked, got $got"; fails=$((fails + 1)); fi
}

# the door's four routes, written plainly
passed '/_matrix/client/versions' synapse '/_matrix/client/versions'
passed '/_matrix/client/v3/rooms/%21abc%3Amanamesh.org/state/m.room.member/%40d%3Amanamesh.org' synapse \
       '/_matrix/client/v3/rooms/%21abc%3Amanamesh.org/state/m.room.member/%40d%3Amanamesh.org'
passed '/_synapse/client/password_reset/email/submit_token?sid=1' synapse '/_synapse/client/password_reset/email/submit_token?sid=1'
passed '/_matrix/mau/ready' whatsapp '/_matrix/mau/ready'
passed '/livekit/jwt/sfu/get' lkjwt '/sfu/get'
static '/.well-known/matrix/client'

# the admin API, however its path is written
walks=(
  '/_synapse/admin/v1/server_version/../../../../_matrix/client/versions'
  '/_synapse/admin/v2/users/x%2F..%2F..%2F..%2F..%2F..%2F_matrix%2Fclient%2Fversions'
  '/_synapse/admin/v2/users/x%2f%2e%2e%2f%2e%2e%2f%2e%2e%2f%2e%2e%2f%2e%2e%2f_matrix%2fclient%2fversions'
  '/_synapse/admin/v1/%2e%2e/%2e%2e/%2e%2e/_matrix/client/versions'
  '/%5fsynapse/admin/v2/users/x%2F..%2F..%2F..%2F..%2F..%2F_matrix%2Fclient%2Fversions'
)
refused '/_synapse/admin/v1/server_version'
refused '//_synapse/admin/v1/server_version'
refused '/_matrix/../_synapse/admin/v1/server_version'
refused '/_matrix/client/../../_synapse/admin/v1/server_version'
for w in "${walks[@]}"; do refused "$w"; done
# nothing else on this door
refused '/'
refused '/_synapse/clientx'
refused '/.well-known/matrix/../../etc/passwd'

# the hole this is for: the config without the refusal lets every walk-around through to Synapse
stop; started=(); start app; start old
for w in "${walks[@]}"; do
  got=$(ask "$w")
  if [ "${got%% *}" = 200 ] && [ "$(echo "$got" | awk '{print $2}')" = synapse ]; then
    echo "ok      without the refusal, $w reaches Synapse (the harness sees the hole)"
  else
    echo "FAIL    without the refusal, $w: wanted it through to Synapse, got $got — this test can no longer see the hole"
    fails=$((fails + 1))
  fi
done

echo "matrix route refusal on $("$ngx" -v 2>&1): $fails FAIL"
[ "$fails" = 0 ]
