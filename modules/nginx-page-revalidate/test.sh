#!/usr/bin/env bash
# modules/nginx-page-revalidate/test.sh <nginx> <page-revalidate.conf>
#
# The page rule, proven against a real nginx. A fixture app (its own nginx, NO rule) replays
# the Cache-Control shapes measured on the estate 2026-09-17; a front nginx carries only the
# rule, the way a seat does, and every case is read back through the front. Unix sockets
# only, so the build needs no network.
#
# The fixture is its own process on purpose: `expires` at http level applies to EVERY server
# in that nginx, and proxy_pass forwards Sec-Fetch-Dest, so a fixture sharing the front's http
# block runs the rule itself and the front appears to leave the app's header alone. The first
# hand run of this proof did exactly that; the `app-unruled` case below keeps it from coming back.
set -euo pipefail
ngx=$1
rule=$(realpath "$2")
d=$(mktemp -d)
mkdir -p "$d/www"
printf '<html>a page nginx serves from disk</html>\n' > "$d/www/page.html"

temps() { # $1 = prefix for this process's temp dirs
  printf 'client_body_temp_path %s/%s-cb; proxy_temp_path %s/%s-px; fastcgi_temp_path %s/%s-fc; uwsgi_temp_path %s/%s-uw; scgi_temp_path %s/%s-sc;' \
    "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1"
}

cat > "$d/app.conf" <<EOF
pid $d/app.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps app)
  server {
    listen unix:$d/app.sock;
    # ytptube v2.6.7's page shell, the one a browser kept for a year
    location = /shell-1y   { default_type "text/html; charset=utf-8"; add_header Cache-Control "public, max-age=31536000"; return 200 "shell"; }
    # ytptube v2.7.2's
    location = /shell-0    { default_type "text/html; charset=utf-8"; add_header Cache-Control "public, max-age=0, must-revalidate"; return 200 "shell"; }
    # vaultwarden's web vault
    location = /page-600   { default_type "text/html; charset=utf-8"; add_header Cache-Control "public, max-age=600"; return 200 "page"; }
    # nextcloud's pages, then craig's
    location = /no-store   { default_type "text/html; charset=UTF-8"; add_header Cache-Control "no-cache, no-store, must-revalidate"; return 200 "page"; }
    location = /no-store-2 { default_type "text/html; charset=utf-8"; add_header Cache-Control "private, no-cache, no-store, max-age=0, must-revalidate"; return 200 "page"; }
    # a page that says nothing (kestra, status)
    location = /page-bare  { default_type "text/html"; return 200 "page"; }
    location = /asset.js   { default_type "application/javascript"; add_header Cache-Control "public, max-age=31536000, immutable"; return 200 "x"; }
    location = /api        { default_type "application/json"; add_header Cache-Control "public, max-age=300"; return 200 "{}"; }
    # a revalidated page: no Content-Type, and the app's long max-age again
    location = /page-304   { add_header Cache-Control "public, max-age=31536000"; return 304; }
    location = /gone       { default_type "text/html"; add_header Cache-Control "public, max-age=31536000" always; return 404 "gone"; }
  }
}
EOF

cat > "$d/front.conf" <<EOF
pid $d/front.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps front)
  types { text/html html; }
  server {
    listen unix:$d/front.sock;
    add_header X-Content-Type-Options "nosniff" always;  # a seat's own server-level headers
    location = /page.html { root $d/www; }
    location / { proxy_pass http://unix:$d/app.sock:; }
  }
  # AFTER the server, where both seats put it: conf.d/page-revalidate.conf sorts after
  # default.conf, and services.nginx renders appendHttpConfig at the end of http {}.
  include $rule;
}
EOF

"$ngx" -p "$d" -c "$d/app.conf" -e "$d/error.log" -g 'daemon off;' &
app_pid=$!
"$ngx" -p "$d" -c "$d/front.conf" -e "$d/error.log" -g 'daemon off;' &
front_pid=$!
trap 'kill "$app_pid" "$front_pid" 2>/dev/null || true; wait 2>/dev/null || true' EXIT

up=no
for _ in $(seq 2000); do
  if curl -s -o /dev/null --unix-socket "$d/app.sock" http://app/page-bare \
    && curl -s -o /dev/null --unix-socket "$d/front.sock" http://seat/page-bare; then
    up=yes
    break
  fi
done
if [ "$up" != yes ]; then
  echo "the fixture never answered ($("$ngx" -v 2>&1)):"
  cat "$d/error.log"
  exit 1
fi

# The Cache-Control a response carries (every line, joined by ' | ') and whether it has an
# Expires. A request with no Sec-Fetch-Dest is a client that does not send one.
read_back() { # socket path dest
  local h
  h=$(curl -s -o /dev/null -D - --unix-socket "$1" ${3:+-H "Sec-Fetch-Dest: $3"} "http://seat$2" | tr -d '\r')
  printf '%s|%s' \
    "$(sed -n 's/^[Cc]ache-[Cc]ontrol: //p' <<<"$h" | awk 'NR>1{printf " | "}{printf "%s",$0}')" \
    "$(grep -qi '^expires:' <<<"$h" && echo expires || echo no-expires)"
}

fail=0
check() { # name socket path dest expected-cache-control expires|no-expires
  local got want="$5|$6"
  got=$(read_back "$2" "$3" "$4")
  if [ "$got" = "$want" ]; then
    printf 'ok   %-15s %s\n' "$1" "$got"
  else
    printf 'FAIL %-15s got [%s] want [%s]\n' "$1" "$got" "$want"
    fail=1
  fi
}

app=$d/app.sock
seat=$d/front.sock
check app-unruled   "$app"  /shell-1y   document "public, max-age=31536000" no-expires
check shell-1y      "$seat" /shell-1y   document "no-cache" expires
check shell-1y-get  "$seat" /shell-1y   ""       "no-cache" expires
check shell-0       "$seat" /shell-0    document "public, max-age=0, must-revalidate" no-expires
check page-600      "$seat" /page-600   document "no-cache" expires
check no-store      "$seat" /no-store   document "no-cache, no-store, must-revalidate" no-expires
check no-store-2    "$seat" /no-store-2 document "private, no-cache, no-store, max-age=0, must-revalidate" no-expires
check page-bare     "$seat" /page-bare  document "no-cache" expires
check page-disk     "$seat" /page.html  document "no-cache" expires
check page-iframe   "$seat" /page.html  iframe   "no-cache" expires
check asset         "$seat" /asset.js   script   "public, max-age=31536000, immutable" no-expires
check api           "$seat" /api        empty    "public, max-age=300" no-expires
check api-opened    "$seat" /api        document "no-cache" expires
check page-304      "$seat" /page-304   document "no-cache" expires
check fetch-304     "$seat" /page-304   empty    "public, max-age=31536000" no-expires
check gone          "$seat" /gone       document "public, max-age=31536000" no-expires

echo "$("$ngx" -v 2>&1): $([ "$fail" = 0 ] && echo 'page rule proven' || echo 'page rule BROKEN')"
exit "$fail"
