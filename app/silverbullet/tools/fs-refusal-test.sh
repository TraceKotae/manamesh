#!/usr/bin/env bash
# app/silverbullet/tools/fs-refusal-test.sh <nginx> <app/silverbullet/config/nginx.conf>
#
# The pod's /.fs refusal, proven against a real nginx (ADR-0091; [[silverbullet-file-api-write-fence]]).
# A member of a synced space reaches the space's files by path through the file API; the server does not
# gate a dot-folder or a dot-file on a read or a write by exact path, only on the listing, so a write
# member could plant a git driver in `.git/` + `.gitattributes` that the server's own sync runs as the
# token-holding seat. The browser editor only ever touches CONTENT files, so nginx refuses every /.fs
# request — any method, reads too — whose path opens a hidden (dot) segment.
#
# The config under test is the file the pod mounts, with its listeners and upstream swapped to unix
# sockets and its certificate lines dropped so it runs in a build. Behind it stands a fixture that echoes
# the request it was handed in a header, so each case is read back twice: did nginx refuse it (403, and the
# app saw nothing), and if not, what did the server get. A refused case must be 403 for GET and for PUT.
#
# The same cases are fired at a "no fence" copy — the pod config with the one `if ($sb_fs = refuse)` block
# removed — which MUST let every dot path through: if the fence's absence does not open the hole here, this
# script can no longer see it.
#
# What it cannot see: how the server itself maps a /.fs path to disk (measured 2026-10-11 on the pod's own
# 2.12.0 image: axum 0.8.9 percent-decodes the {*path} once, so `%2e`->'.' and `%2f`->'/', no deeper — the
# map's comment in config/nginx.conf records it), and HTTP/2, which a unix socket without TLS does not speak.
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

# --- the pod's config, its build-hostile lines swapped ------------------------------------------
cp "$conf" "$d/pod.conf"
# The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
# beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
# this door's own rules, alone, as before the rule.
: > "$d/refuse-ambiguous-paths.conf"
swap() { # exact-line pattern (after leading blanks), replacement ('' deletes the line)
  local n
  n=$(grep -c -E "^[[:space:]]*$1\$" "$d/pod.conf" || true)
  [ "$n" = 1 ] || { echo "fs-refusal-test: expected exactly one line '$1' in $conf, found $n"; exit 1; }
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

# --- the same config with the /.fs fence removed, for the contrast ------------------------------
# Its own listen sockets, so it can run beside the fenced front; the upstream (a connect) is shared.
cp "$d/pod.conf" "$d/nofence.pod.conf"
sed -i -E '/sb_fs = refuse/,/\}/d' "$d/nofence.pod.conf"
grep -q 'sb_fs = refuse' "$d/nofence.pod.conf" && { echo "fs-refusal-test: could not remove the fs fence for the contrast"; exit 1; }
sed -i "s|$d/front.sock|$d/nofence.sock|; s|$d/plain.sock|$d/nofence-plain.sock|" "$d/nofence.pod.conf"
cat > "$d/nofence.conf" <<EOF
pid $d/nofence.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps nofence)
  include $d/nofence.pod.conf;
}
EOF

pids=()
for c in app front nofence; do
  "$ngx" -p "$d" -c "$d/$c.conf" -e "$d/error.log" -g 'daemon off;' &
  pids+=($!)
done
trap 'kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true' EXIT

up=no
for _ in $(seq 2000); do
  if curl -s -o /dev/null --unix-socket "$d/app.sock" http://app/ \
    && curl -s -o /dev/null --unix-socket "$d/front.sock" http://seat/.ping \
    && curl -s -o /dev/null --unix-socket "$d/nofence.sock" http://seat/.ping; then
    up=yes
    break
  fi
done
if [ "$up" != yes ]; then
  echo "the fixture never answered ($("$ngx" -v 2>&1)):"
  cat "$d/error.log"
  exit 1
fi

# "<status>|<what the app was handed, or - when it was handed nothing>" for a request target sent byte
# for byte as written (curl --request-target), HTTP/1.1, with the given method.
read_back() { # socket method target
  local h
  h=$(curl -s -o /dev/null -D - -X "$2" --unix-socket "$1" --request-target "$3" http://sb-research.manamesh.org/ | tr -d '\r')
  printf '%s|%s' "$(sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p' <<<"$h")" \
    "$(sed -n 's/^[Xx]-[Ss]een: //p' <<<"$h" | grep . || echo -)"
}

fail=0
count=0
check() { # socket verdict target [refused: status when not 403 | passed: what the app is handed when not the target]
  local got want m
  for m in GET PUT; do
    case "$2" in
      refused) want="${4:-403}|-" ;;
      passed)  want="200|${4:-$3}" ;;
      *) echo "fs-refusal-test: unknown verdict '$2'"; exit 1 ;;
    esac
    got=$(read_back "$1" "$m" "$3")
    count=$((count + 1))
    if [ "$got" = "$want" ]; then
      printf 'ok   %-7s %-4s %s\n' "$2" "$m" "$3"
    else
      printf 'FAIL %-7s %-4s %s — got [%s] want [%s]\n' "$2" "$m" "$3" "$got" "$want"
      fail=1
    fi
  done
}

seat=$d/front.sock

# --- refused: a /.fs path that opens a hidden segment, every spelling the server decodes --------
check "$seat" refused '/.fs/.git/config'
check "$seat" refused '/.fs/.git/HEAD'
check "$seat" refused '/.fs/.git/hooks/pre-commit'
check "$seat" refused '/.fs/.gitattributes'
check "$seat" refused '/.fs/.gitignore'
check "$seat" refused '/.fs/.git/info/attributes'
check "$seat" refused '/.fs/sub/.git/config'
check "$seat" refused '/.fs/a/b/.gitattributes'
check "$seat" refused '/.fs/sub/.hidden'
check "$seat" refused '/.fs/.'
check "$seat" refused '/.fs/..'
# an encoded dot opening the segment (%2e -> '.')
check "$seat" refused '/.fs/%2egit/config'
check "$seat" refused '/.fs/%2Egitattributes'
check "$seat" refused '/.fs/sub/%2egit/config'
# an encoded slash as the segment boundary (%2f -> '/'), hiding the dot segment from a naive reader
check "$seat" refused '/.fs/.git%2fconfig'
check "$seat" refused '/.fs/x%2f.git%2fconfig'
check "$seat" refused '/.fs/x%2F.gitattributes'
check "$seat" refused '/.fs/%2e%67it/config'    # %2e then a literal letter: still a dot-opened segment
# the query may carry a dot path and must not itself be refused, but the PATH here opens one
check "$seat" refused '/.fs/.git/config?x=1'

# --- passed: content files, handed to the server exactly as sent (any method) -------------------
check "$seat" passed '/.fs/index.md'
check "$seat" passed '/.fs/Notes.md'
check "$seat" passed '/.fs/CONFIG.md'
check "$seat" passed '/.fs/Library/Std/Config.md'
check "$seat" passed '/.fs/construction-tree.md'
check "$seat" passed '/.fs/sub/page.md'
check "$seat" passed '/.fs/Inbox/2026-10-11/14-36-56.md'
check "$seat" passed '/.fs/attachments/diagram.png'
# dots that do not open a segment: mid-name, and a name that merely contains "git"
check "$seat" passed '/.fs/a.b.c.md'
check "$seat" passed '/.fs/gitattributes.md'
check "$seat" passed '/.fs/notes/git.md'
check "$seat" passed '/.fs/v1.2.3.md'
# a dot in the QUERY is left alone — the server splits it off at the literal ?
check "$seat" passed '/.fs/page.md?from=.git/config' '/.fs/page.md?from=.git/config'
check "$seat" passed '/.fs/page.md?x=/.proxy/gitlab.manamesh.org/' '/.fs/page.md?x=/.proxy/gitlab.manamesh.org/'
# the listing endpoints, and paths that only look like the prefix
check "$seat" passed '/.fs'
check "$seat" passed '/.fs/'
check "$seat" passed '/.fsx/.git'            # not the file API: a different (nonexistent) endpoint, left alone
# other endpoints are not the file API and keep their own handling
check "$seat" passed '/'
check "$seat" passed '/index'
check "$seat" passed '/.ping'

# --- the contrast: without the fence, every hidden path reaches the app -------------------------
nf=$d/nofence.sock
check "$nf" passed '/.fs/.git/config'         '/.fs/.git/config'
check "$nf" passed '/.fs/.gitattributes'      '/.fs/.gitattributes'
check "$nf" passed '/.fs/%2egit/config'       '/.fs/%2egit/config'
check "$nf" passed '/.fs/x%2f.git%2fconfig'   '/.fs/x%2f.git%2fconfig'

echo "$("$ngx" -v 2>&1): $count cases, $([ "$fail" = 0 ] && echo 'fs refusal proven' || echo 'fs refusal BROKEN')"
exit "$fail"
