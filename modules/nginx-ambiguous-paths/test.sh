#!/usr/bin/env bash
# modules/nginx-ambiguous-paths/test.sh <nginx> <rule-dir>
#
# The ambiguous-path rule, proven against a real nginx ([[nginx-ambiguous-paths-refused]]). <rule-dir>
# holds the two files the estate loads: refuse-ambiguous-paths.conf, and
# refuse-ambiguous-paths-but-encoded-slash.conf for a door excused from that one line. The fronts are
# laid out the way a lane-2 seat is: a main config that includes conf.d/*.conf, where each server's
# first line is the RELATIVE include, so nginx must find the file beside its main config, as it does
# in /etc/nginx. Behind them a fixture app answers every request with the request it was handed, in
# a header. Unix sockets only, so the build needs no network.
#
# Three fronts: `full` loads the rule, `excused` the variant, `bare` nothing — the shape of
# 2026-11-30. Refused means 400 and no program asked; passed means the app got the path exactly as
# it was sent. Every walk-around must reach the app through `bare` as sent, or this test could no
# longer see the hole it is for.
#
# What it cannot see: HTTP/2 (no TLS on a unix socket; the live doors answer over it), and the
# vendor image's own nginx build (nixpkgs' mainline stands in for it, as for the page rule).
set -euo pipefail
ngx=$1
rules=$(realpath "$2")
d=$(mktemp -d)
mkdir -p "$d/conf.d" "$d/tmp"
cp "$rules/refuse-ambiguous-paths.conf" "$rules/refuse-ambiguous-paths-but-encoded-slash.conf" "$d/"

front() { # name, its include line ('' for none)
  printf 'server {\n    %s\n    listen unix:%s/%s.sock;\n    location / { proxy_pass http://unix:%s/app.sock:; }\n}\n' \
    "$2" "$d" "$1" "$d"
}
{
  printf 'server {\n    listen unix:%s/app.sock;\n' "$d"
  printf '    location / { add_header X-App app always; add_header X-Seen "$request_uri" always; return 200 "app\\n"; }\n}\n'
  front full 'include refuse-ambiguous-paths.conf;'
  front excused 'include refuse-ambiguous-paths-but-encoded-slash.conf;'
  front bare ''
} > "$d/conf.d/default.conf"
cat > "$d/nginx.conf" <<EOF
pid $d/nginx.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  client_body_temp_path $d/tmp/cb; proxy_temp_path $d/tmp/px; fastcgi_temp_path $d/tmp/fc;
  uwsgi_temp_path $d/tmp/uw; scgi_temp_path $d/tmp/sc;
  include $d/conf.d/*.conf;
}
EOF

"$ngx" -p "$d" -c "$d/nginx.conf" -e "$d/error.log" -g 'daemon off;' &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; wait 2>/dev/null || true' EXIT
up=no
for _ in $(seq 2000); do
  if curl -s -o /dev/null --unix-socket "$d/app.sock" http://app/ \
    && curl -s -o /dev/null --unix-socket "$d/bare.sock" http://seat/; then
    up=yes
    break
  fi
done
if [ "$up" != yes ]; then
  echo "the fixture never answered ($("$ngx" -v 2>&1)):"
  cat "$d/error.log"
  exit 1
fi

ask() { # front path -> "status app seen" ('-' for app and seen when no program was asked)
  # --request-target sends the path byte for byte: from a URL, curl writes %2e as %2E and %5c as
  # %5C, so the lower-case spellings would never be sent at all.
  local h
  h=$(curl -s -o /dev/null -D - --unix-socket "$d/$1.sock" --request-target "$2" http://seat/ | tr -d '\r')
  printf '%s %s %s\n' "$(sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p' <<<"$h" | grep . || echo 000)" \
    "$(sed -n 's/^[Xx]-[Aa]pp: //p' <<<"$h" | grep . || echo -)" \
    "$(sed -n 's/^[Xx]-[Ss]een: //p' <<<"$h" | grep . || echo -)"
}
fail=0
count=0
refused() { # front path
  local got
  got=$(ask "$1" "$2"); count=$((count + 1))
  if [ "$got" = "400 - -" ]; then printf 'ok   %-7s refused %s\n' "$1" "$2"
  else printf 'FAIL %-7s refused %s: wanted 400 and no program asked, got %s\n' "$1" "$2" "$got"; fail=1; fi
}
passed() { # front path — the app must get it exactly as sent
  local got
  got=$(ask "$1" "$2"); count=$((count + 1))
  if [ "$got" = "200 app $2" ]; then printf 'ok   %-7s passed  %s\n' "$1" "$2"
  else printf 'FAIL %-7s passed  %s: wanted it at the app as sent, got %s\n' "$1" "$2" "$got"; fail=1; fi
}

# A dot segment or a backslash: the rule and its variant both refuse each, and an nginx without them
# hands each to the program behind as it was sent. Session 8's walk-arounds are among them, one per door.
walks=(
  '/a/../b' '/a/./b' '/a/b/..' '/a/b/.' '/a/b/..?q=1' '/a/b/.?q=1'
  '/a/%2e%2e/b' '/a/%2E%2E/b' '/a/.%2e/b' '/a/%2e./b' '/a/%2e/b' '/a/b/%2e%2e'
  '/_synapse/admin/v1/server_version/../../../../_matrix/client/versions'
  '/_synapse/admin/v1/%2e%2e/%2e%2e/%2e%2e/_matrix/client/versions'
  '/v1/x/../messages' '/v1/organizations/me/../../messages'
  '/.setup/..' '/.setup/x/../..'
  '/a\b' '/a\..\b' '/a/..\b' '/a%5cb' '/a%5C..%5Cb' '/a/%5c'
)
# A dot segment behind an encoded slash: the variant refuses these too, for the dots.
slashwalks=(
  '/_synapse/admin/v2/users/x%2F..%2F..%2F..%2F..%2F..%2F_matrix%2Fclient%2Fversions'
  '/v1/files/..%2Fmessages' '/.setup/..%2F' '/.setup%2F..%2F'
  '/api/userdata/..%2F..%2Fcomfy.settings.json'
)
# An encoded slash alone: the rule refuses it, the variant passes it — ComfyUI's userdata calls among them.
encslash=(
  '/a%2Fb' '/a%2fb' '/api/userdata/workflows%2Fmy%20flow.json'
  '/api/userdata/workflows%2Fa.json/move/workflows%2Fb.json'
)
# Paths that climb above the root: nginx refuses them itself, so they are no hole, and stay refused.
climbs=( '/..' '/a/../..' '/%2e%2e' )
# Real paths, and the shapes the rule leaves alone on purpose: every front hands them on as sent.
real=(
  '/' '/a/b' '/a/b/' '/index.html' '/.well-known/matrix/client'
  '/_matrix/client/v3/pushrules/global/override/.m.rule.master'
  '/_matrix/client/v3/rooms/%21abc%3Amanamesh.org/state/m.room.member/%40d%3Amanamesh.org'
  '/remote.php/dav/files/daniel/Caf%C3%A9%20Men%C3%BC/100%25.txt'
  '/a/.../b' '/a/..b' '/a/b..' '/a/.b' '/a/%2e%2e%2e/b' '/a/%2ehidden' '/file.tar.gz'
  '/a/b?next=../c' '/a/b?p=%2F..%2F&q=a\b' '/v1/messages?beta=true'
  '/a//b' '/v1/%6dessages' '/a/b%3Fc'
)

for p in "${walks[@]}" "${slashwalks[@]}" "${encslash[@]}"; do passed bare "$p"; done
for p in "${walks[@]}" "${slashwalks[@]}" "${encslash[@]}" "${climbs[@]}"; do refused full "$p"; done
for p in "${walks[@]}" "${slashwalks[@]}" "${climbs[@]}"; do refused excused "$p"; done
for p in "${encslash[@]}"; do passed excused "$p"; done
for p in "${real[@]}"; do passed full "$p"; passed excused "$p"; passed bare "$p"; done

echo "$("$ngx" -v 2>&1): $count cases, $([ "$fail" = 0 ] && echo 'ambiguous-path rule proven' || echo 'ambiguous-path rule BROKEN')"
exit "$fail"
