#!/usr/bin/env bash
# app/silverbullet/tools/proxy-refusal-test.sh <nginx> <app/silverbullet/config/nginx.conf>
#
# The pod's /.proxy refusal, proven against a real nginx (ADR-0091; [[silverbullet-gitlab-route]]).
# The config under test is the file the pod mounts, with five lines swapped so it runs in a build:
# its listeners and its upstream become unix sockets and its certificate lines go. Behind it stands a
# fixture app that answers every request with the request it was handed, in a header — so each case
# is read back twice: did nginx refuse it, and if not, what did the server get.
#
# A refused case is 403 and never reaches the app. A passed case reaches it exactly as it was sent.
# The same cases are then fired at the refusal of 2026-09-28, a `location`, which must let the
# walk-arounds through: if it stops them here, this script can no longer see the hole it is for.
#
# It expects exactly ONE https `server` block in the config. A second one — a space on its own
# hostname — makes the swaps below fail by name, on purpose: that block needs the refusal too, and
# gets its own socket and its own run of these cases here.
#
# What it cannot see: how the server itself reads a request (2.11.1's rules are in the config's
# comment, measured in a rig on 2026-10-05) and HTTP/2, which a unix socket without TLS does not speak.
set -euo pipefail
ngx=$1
conf=$(realpath "$2")
d=$(mktemp -d)

temps() { # $1 = prefix for this process's temp dirs
  printf 'client_body_temp_path %s/%s-cb; proxy_temp_path %s/%s-px; fastcgi_temp_path %s/%s-fc; uwsgi_temp_path %s/%s-uw; scgi_temp_path %s/%s-sc;' \
    "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1"
}

# --- the fixture app: says what it was handed -------------------------------------------------
cat > "$d/app.conf" <<EOF
pid $d/app.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps app)
  server {
    listen unix:$d/app.sock;
    location / { add_header X-Seen "\$request_uri" always; return 200 "app\n"; }
  }
}
EOF

# --- the pod's config, its five build-hostile lines swapped -------------------------------------
cp "$conf" "$d/pod.conf"
# The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
# beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
# this door's own rules, alone, as before the rule.
: > "$d/refuse-ambiguous-paths.conf"
swap() { # exact-line pattern (after leading blanks), replacement ('' deletes the line)
  local n
  n=$(grep -c -E "^[[:space:]]*$1\$" "$d/pod.conf" || true)
  [ "$n" = 1 ] || { echo "proxy-refusal-test: expected exactly one line '$1' in $conf, found $n"; exit 1; }
  if [ -n "$2" ]; then sed -i -E "s|^([[:space:]]*)$1\$|\\1$2|" "$d/pod.conf"; else sed -i -E "\\|^[[:space:]]*$1\$|d" "$d/pod.conf"; fi
}
swap 'upstream silverbullet_app \{ server 127\.0\.0\.1:3000; \}' "upstream silverbullet_app { server unix:$d/app.sock; }"
swap 'listen 443 ssl;'                "listen unix:$d/front.sock;"
swap 'listen \[::\]:443 ssl;'         ''
swap 'http2 on;'                      ''
swap 'ssl_certificate +/etc/tls/fullchain\.pem;' ''
swap 'ssl_certificate_key /etc/tls/key\.pem;'    ''
swap 'listen 80;'                     "listen unix:$d/plain.sock;"
swap 'listen \[::\]:80;'              ''

cat > "$d/front.conf" <<EOF
pid $d/front.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps front)
  include $d/pod.conf;
}
EOF

# --- the refusal as it was from 2026-09-28 to 2026-10-05, for the contrast ----------------------
cat > "$d/old.conf" <<EOF
pid $d/old.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps old)
  server {
    listen unix:$d/old.sock;
    location / { proxy_pass http://unix:$d/app.sock:; }
    location ~* ^/\\.proxy/+(localhost|127\\.|[0-9]+\\.[0-9]+\\.[0-9]+\\.[0-9]+|host\\.docker\\.internal) { return 403; }
  }
}
EOF

pids=()
for c in app front old; do
  "$ngx" -p "$d" -c "$d/$c.conf" -e "$d/error.log" -g 'daemon off;' &
  pids+=($!)
done
trap 'kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true' EXIT

up=no
for _ in $(seq 2000); do
  if curl -s -o /dev/null --unix-socket "$d/app.sock" http://app/ \
    && curl -s -o /dev/null --unix-socket "$d/front.sock" http://seat/.ping \
    && curl -s -o /dev/null --unix-socket "$d/old.sock" http://seat/.ping; then
    up=yes
    break
  fi
done
if [ "$up" != yes ]; then
  echo "the fixture never answered ($("$ngx" -v 2>&1)):"
  cat "$d/error.log"
  exit 1
fi

# "<status>|<what the app was handed, or - when it was handed nothing>" for a request target sent
# byte for byte as written (curl --request-target), HTTP/1.1.
read_back() { # socket target
  local h
  h=$(curl -s -o /dev/null -D - --unix-socket "$1" --request-target "$2" http://silverbullet.manamesh.org/ | tr -d '\r')
  printf '%s|%s' "$(sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p' <<<"$h")" \
    "$(sed -n 's/^[Xx]-[Ss]een: //p' <<<"$h" | grep . || echo -)"
}

fail=0
count=0
check() { # socket verdict target [refused: its status when not 403 | passed: what the app is handed when not the target]
  local got want
  case "$2" in
    refused) want="${4:-403}|-" ;;
    passed)  want="200|${4:-$3}" ;;
    *) echo "proxy-refusal-test: unknown verdict '$2'"; exit 1 ;;
  esac
  got=$(read_back "$1" "$3")
  count=$((count + 1))
  if [ "$got" = "$want" ]; then
    printf 'ok   %-7s %s\n' "$2" "$3"
  else
    printf 'FAIL %-7s %s — got [%s] want [%s]\n' "$2" "$3" "$got" "$want"
    fail=1
  fi
}

seat=$d/front.sock

# --- plain-http targets: the server would fetch these over http ---------------------------------
check "$seat" refused '/.proxy/127.0.0.1:3000/.ping'
check "$seat" refused '/.proxy/localhost:3000/x'
check "$seat" refused '/.proxy/LOCALHOST/x'
check "$seat" refused '/.proxy/10.1.2.3/x'
check "$seat" refused '/.proxy/host.docker.internal:11434/api'
check "$seat" refused '/.proxy/localhost.evil.example/x'
check "$seat" refused '/.proxy/127.1/x'
check "$seat" refused '/.proxy/1.2.3.4.example.com/x'
check "$seat" refused '/.proxy/127.0.0.1%3A3000/.ping'
check "$seat" refused '/.proxy/localhost%3A3000/.ping'

# --- the walk-arounds of 2026-10-05: a `..` behind the host, as sent and encoded ---------------
check "$seat" refused '/.proxy/127.0.0.1:3000/../.ping'
check "$seat" refused '/.proxy/127.0.0.1:3000%2F..%2F.ping'
check "$seat" refused '/.proxy/127.0.0.1:3000/%2e%2e/.ping'
check "$seat" refused '/.proxy/127.0.0.1:3000/../../index'
check "$seat" refused '/.proxy/127.0.0.1:3000%5C..%5C.ping'
# digits that are not ASCII: the server's own list counts them as digits, its URL parser turns the
# full-width ones into 127.0.0.1, and a location that compares bytes sees neither
check "$seat" refused '/.proxy/%EF%BC%91%EF%BC%92%EF%BC%97.0.0.1:3000/.ping'
check "$seat" refused '/.proxy/１２７.0.0.1:3000/.ping'

# --- GitLab's two names, however they are written -------------------------------------------------
check "$seat" refused '/.proxy/gitlab.manamesh.org/'
check "$seat" refused '/.proxy/gitlab.manamesh.org'
check "$seat" refused '/.proxy/gitlab.manamesh.org/users/sign_in'
check "$seat" refused '/.proxy/GitLab.Manamesh.Org/x'
check "$seat" refused '/.proxy/gitlab.manamesh.org./x'
check "$seat" refused '/.proxy/gitlab.manamesh.org:443/x'
check "$seat" refused '/.proxy/gitlab.manamesh.org:/x'
check "$seat" refused '/.proxy/gitlab.manamesh.org?x=1'
check "$seat" refused '/.proxy/registry.manamesh.org/v2/'
check "$seat" refused '/.proxy/gitlab.manamesh.org/../x'
check "$seat" refused '/.proxy/gitlab.manamesh.org/../../x'
check "$seat" refused '/.proxy/gitlab.manamesh.org%2F..%2F..%2Fx'

# --- every name netbird/dns.tf points at a service the pod reaches, handed in by the check ------
if [ -n "${PROXY_REFUSED_NAMES:-}" ]; then
  for name in $PROXY_REFUSED_NAMES; do
    check "$seat" refused "/.proxy/$name"
    check "$seat" refused "/.proxy/$name/x"
  done
else
  echo "note: PROXY_REFUSED_NAMES is not set, so no name was taken from netbird/dns.tf (the check sets it)"
fi

# --- a host part the server could read differently from nginx -----------------------------------
check "$seat" refused '/.proxy/gitlab%2Emanamesh.org/x'
check "$seat" refused '/.proxy/gitlab%252Emanamesh.org/x'
check "$seat" refused '/.proxy/%67itlab.manamesh.org/x'
check "$seat" refused '/.proxy/x@gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/x%40gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/example.com%2F@gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/example.com%5C@gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/example.com%23@gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/git%09lab.manamesh.org/x'
check "$seat" refused '/.proxy//gitlab.manamesh.org/x'
check "$seat" refused '/.proxy/%2Fgitlab.manamesh.org/x'
check "$seat" refused '/.proxy/[::1]:3000/x'
check "$seat" refused '/.proxy/2130706433/x'
check "$seat" refused '/.proxy/0x7f000001/x'
check "$seat" refused '/.proxy/example.0x7f/x'
check "$seat" refused '/.proxy/xn--gitlab-.manamesh.org/x'
check "$seat" refused '/.proxy/a.XN--80ak6aa92e.com/x'
check "$seat" refused '/.proxy/gitlab/x'
check "$seat" refused '/.proxy/example_host.com/x'
check "$seat" refused '/.proxy/-example.com/x'
check "$seat" refused '/.proxy/example.com:999999/x'
check "$seat" refused '/.proxy/'
check "$seat" refused '/.proxy'
check "$seat" refused '/.proxy/../x'

# --- a /.proxy that is not at the front of the request as sent ----------------------------------
check "$seat" refused '/x/../.proxy/gitlab.manamesh.org/x'
check "$seat" refused '/x/../.proxy/example.com/x'
check "$seat" refused '//.proxy/gitlab.manamesh.org/x'
check "$seat" refused '/./.proxy/example.com/x'
check "$seat" refused '/%2Eproxy/gitlab.manamesh.org/x'
check "$seat" refused '/.%70roxy/gitlab.manamesh.org/x'
check "$seat" refused '/space/.proxy/example.com/x'
check "$seat" refused 'http://silverbullet.manamesh.org/x/../.proxy/gitlab.manamesh.org/x'
check "$seat" refused 'http://silverbullet.manamesh.org/.proxy/gitlab.manamesh.org/../../x'

# --- a `..` behind a plainly written host: refused wherever it stands in the path ---------------
# (Daniel, 2026-10-05; until 2026-10-06 the first two of these were handed to the server as sent)
check "$seat" refused '/.proxy/example.com/a/../b'
check "$seat" refused '/.proxy/example.com/a/../../../b'
check "$seat" refused '/.proxy/example.com/..'
check "$seat" refused '/.proxy/example.com/../x'
check "$seat" refused '/.proxy/example.com/a/b/..'
check "$seat" refused '/.proxy/example.com/a/..?q=1'
check "$seat" refused '/.proxy/example.com:8443/v1/../v2'
check "$seat" refused '/.proxy/Example.COM./a/../b'
check "$seat" refused 'http://silverbullet.manamesh.org/.proxy/example.com/a/../b'
# the door that stays open to a writer is open without one too
check "$seat" refused '/.proxy/auth.manamesh.org/application/../x'
# what a reader may take for a slash, or for the end of the path
check "$seat" refused '/.proxy/example.com/a%2F..%2Fb'
check "$seat" refused '/.proxy/example.com/a%2f..'
check "$seat" refused '/.proxy/example.com/a\..\b'
check "$seat" refused '/.proxy/example.com/a%5C..%5Cb'
check "$seat" refused '/.proxy/example.com/a%252F..%252Fb'
check "$seat" refused '/.proxy/example.com/a/..%3Fq=1'
check "$seat" refused '/.proxy/example.com/a/..%23x'
check "$seat" refused '/.proxy/example.com/a/..#x'
check "$seat" refused '/.proxy/example.com/a/..%20'
check "$seat" refused '/.proxy/example.com/a/..;x/b'
# an encoded dot, at any depth of encoding, and the escapes `%2e` can be made of
check "$seat" refused '/.proxy/example.com/a/%2e%2e/b'
check "$seat" refused '/.proxy/example.com/a/%2E%2E/b'
check "$seat" refused '/.proxy/example.com/a/.%2e/b'
check "$seat" refused '/.proxy/example.com/a/%2e./b'
check "$seat" refused '/.proxy/example.com/a/%252e%252e/b'
check "$seat" refused '/.proxy/example.com/a/%25252E%25252E/b'
check "$seat" refused '/.proxy/example.com/a/%25%32%65%25%32%45/b'
check "$seat" refused '/.proxy/example.com/a/file%2Etxt'
# a tab or a line break between the dots, which the server's URL reader deletes
check "$seat" refused '/.proxy/example.com/a/.%09./b'
check "$seat" refused '/.proxy/example.com/a/.%0A./b'
check "$seat" refused '/.proxy/example.com/a/.%0d./b'
# an escape that is not one is nginx's own to turn away, before the map is asked
check "$seat" refused '/.proxy/example.com/a/%2%65%2%65/b' 400
check "$seat" refused '/.proxy/example.com/a/%%32e%%32e/b' 400
check "$seat" refused '/.proxy/example.com/a/%2%09e%2%09e/b' 400

# --- passed: a plainly written host, handed to the server exactly as it was sent ----------------
check "$seat" passed '/.proxy/example.com/x'
check "$seat" passed '/.proxy/example.com'
check "$seat" passed '/.proxy/Example.COM./x'
check "$seat" passed '/.proxy/raw.githubusercontent.com/silverbulletmd/silverbullet/main/README.md'
check "$seat" passed '/.proxy/esm.sh/mermaid@11.4.0?bundle'
check "$seat" passed '/.proxy/api.example.com:8443/v1?a=1&b=/.proxy/gitlab.manamesh.org/'
check "$seat" passed '/.proxy/example.com/a%20b/c%2Fd?q=%2e%2e'
check "$seat" passed '/.proxy/example.com/.proxy/gitlab.manamesh.org/x'
check "$seat" passed '/.proxy/gitlab.manamesh.org.example.com/x'
check "$seat" passed '/.proxy/notgitlab.manamesh.org/x'
# dots inside a name are no `..`, a single dot is none, and nobody resolves one in the query
check "$seat" passed '/.proxy/github.com/silverbulletmd/silverbullet/compare/2.11.1...2.12.0'
check "$seat" passed '/.proxy/example.com/a/v1..v2/b'
check "$seat" passed '/.proxy/example.com/a/..b/c'
check "$seat" passed '/.proxy/example.com/a/b../c'
check "$seat" passed '/.proxy/example.com/a/.../b'
check "$seat" passed '/.proxy/example.com/a/./b'
check "$seat" passed '/.proxy/example.com/x?path=../y&range=1..5'
check "$seat" passed '/.proxy/example.com/x?../y'
# an escape somebody does write: a tilde, a percent sign, a letter outside ASCII
check "$seat" passed '/.proxy/example.com/%7Euser/100%25/caf%C3%A9.md'
# Authentik's people's door stays as ADR-0091 has it: a door every writer opens from their own device
check "$seat" passed '/.proxy/auth.manamesh.org/application/o/silverbullet/'

# --- everything that is not a fetch is left as it was -------------------------------------------
check "$seat" passed '/'
check "$seat" passed '/index'
check "$seat" passed '/.ping'
check "$seat" passed '/.events'
check "$seat" passed '/.fs/index.md?from=/.proxy/gitlab.manamesh.org/'
check "$seat" passed '/.proxyfoo/gitlab.manamesh.org/x'
# a request line that names the scheme and host: nginx judges, and hands on, its path alone
check "$seat" passed 'http://silverbullet.manamesh.org/.proxy/example.com/x' '/.proxy/example.com/x'
check "$seat" refused '/.setup' 404
check "$seat" refused '/.setup/anything' 404
# /.setup however its path is written: refused when the request as sent, or nginx's tidied copy of it,
# begins with it — `/.setup/..` is `/` to nginx and `.setup` first to the server, and until 2026-11-30
# the four below went through ([[nginx-path-rules-estate]])
check "$seat" refused '/.setup/..' 404
check "$seat" refused '/.setup/x/../..' 404
check "$seat" refused '/.setup/..%2F' 404
check "$seat" refused '/.setup%2F..%2F' 404
check "$seat" refused '/%2esetup/' 404
check "$seat" refused '/x/../.setup/' 404
check "$d/plain.sock" refused '/.proxy/example.com/x' 301

# --- the contrast: the refusal of 2026-09-28 stops the plain shape and is walked past ------------
old=$d/old.sock
check "$old" refused '/.proxy/127.0.0.1:3000/.ping'
check "$old" passed  '/.proxy/127.0.0.1:3000/../.ping'
check "$old" passed  '/.proxy/127.0.0.1:3000%2F..%2F.ping'
check "$old" passed  '/.proxy/%EF%BC%91%EF%BC%92%EF%BC%97.0.0.1:3000/.ping'
check "$old" passed  '/.proxy/gitlab.manamesh.org/x'

echo "$("$ngx" -v 2>&1): $count cases, $([ "$fail" = 0 ] && echo 'proxy refusal proven' || echo 'proxy refusal BROKEN')"
exit "$fail"
