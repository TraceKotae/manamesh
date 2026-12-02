#!/usr/bin/env bash
# hosts/msa2/obsidianai-doors/doors-configs-test.sh — both doors' own configuration files, run in the
# gate (checks.obsidianai-doors), so a press that moves squid or nginx into a version that reads a
# line differently reds its merge request instead of reaching msa2. The rig met that once: squid read
# `::ffff:0:0/96` as every IPv4 address there is (NixMain, 2026-10-19).
#
# The files are the pods' own (app/obsidianai-squid/config/squid.conf, app/obsidianai-gateway/config/
# nginx.conf, forward.conf and todoist.conf); only their paths, their listening address and the API's
# and Todoist's addresses are rewritten, each rewrite held to the number of times it must match — a
# line this cannot find fails the check, never a quiet skip. What squid refuses it refuses before it connects; an address it would
# pass is the control, seen trying — a sandboxed build has no network and gets 503, the forge's runner
# builds with one and gets through (2026-10-23): either is the control, refused never is. The API and
# Todoist are stand-ins on loopback behind TLS of a CA made here, so the gateway's verification is
# exercised too.
#
# env: SQUID_PKG NGINX_PKG PYTHON_PKG OPENSSL_PKG CURL_PKG (store paths — never NGINX, which nginx reads itself), SQUID_CONF NGINX_CONF FORWARD_CONF TODOIST_CONF, UPSTREAM_PY
set -euo pipefail
: "${SQUID_PKG:?}" "${NGINX_PKG:?}" "${PYTHON_PKG:?}" "${OPENSSL_PKG:?}" "${CURL_PKG:?}"
: "${SQUID_CONF:?}" "${NGINX_CONF:?}" "${FORWARD_CONF:?}" "${TODOIST_CONF:?}" "${UPSTREAM_PY:?}"
W=$(mktemp -d)
fails=0
ok() { printf 'ok      %s\n' "$*"; }
fail() { printf 'FAIL    %s\n' "$*"; fails=$((fails + 1)); }
cleanup() {
  [ -n "${SQUID_PID:-}" ] && kill "$SQUID_PID" 2>/dev/null
  [ -n "${NGINX_PID:-}" ] && kill "$NGINX_PID" 2>/dev/null
  [ -n "${UP_PID:-}" ] && kill "$UP_PID" 2>/dev/null
  [ -n "${TD_PID:-}" ] && kill "$TD_PID" 2>/dev/null
  true
}
trap cleanup EXIT

# rewrite <file> <out> <count> <from> <to> … — each <from> must occur exactly <count> times
rewrite() {
  local src=$1 out=$2 text n
  shift 2
  text=$(<"$src")
  while [ $# -gt 0 ]; do
    n=$(grep -o -F -- "$2" <<< "$text" | wc -l)
    if [ "$n" -ne "$1" ]; then
      echo "rewrite: '$2' occurs $n time(s) in $src, wanted $1 — the file moved under this check" >&2
      exit 1
    fi
    text=${text//"$2"/"$3"}
    shift 3
  done
  printf '%s\n' "$text" > "$out"
}

wait_answer() {  # <what> <command…> — until the command prints a status that is not 000, 10 s
  local what=$1 got
  shift
  for _ in $(seq 50); do
    got=$("$@" 2>/dev/null || true)
    [ -n "$got" ] && [ "$got" != 000 ] && [ "$got" != "000/000" ] && return 0
    sleep 0.2
  done
  echo "$what never answered" >&2
  return 1
}

# ───────────────────────────── squid ─────────────────────────────
S=$W/squid
mkdir -p "$S/log" "$S/router" "$S/logins"
if "$SQUID_PKG/bin/squid" -k parse -f "$SQUID_CONF" > "$S/parse-own.out" 2>&1; then
  ok "squid -k parse of the pod's own file, unrewritten"
else
  fail "squid -k parse of the pod's own file"; tail -n 5 "$S/parse-own.out"
fi

PW=gatepw$$
HASH=$(printf '%s' "$PW" | "$OPENSSL_PKG/bin/openssl" passwd -apr1 -stdin)
printf 'gate:%s\n' "$HASH" > "$S/logins/logins.htpasswd"
# the router's list: one global address — never contacted; refused before squid connects
printf '# fixture\n1.1.1.1\n' > "$S/router/wan.acl"
printf '1.0.0.1 both.doors.test outward.doors.test\n127.0.0.1 both.doors.test inward.doors.test\n' > "$S/hosts"
rewrite "$SQUID_CONF" "$S/squid.conf" \
  1 'http_port 0.0.0.0:3128' 'http_port 127.0.0.1:39128' \
  1 'coredump_dir /tmp' "coredump_dir $S" \
  2 'stdio:/var/log/squid/' "stdio:$S/log/" \
  1 '/libexec/basic_ncsa_auth' "$SQUID_PKG/libexec/basic_ncsa_auth" \
  1 'basic_ncsa_auth /logins/logins.htpasswd' "basic_ncsa_auth $S/logins/logins.htpasswd" \
  1 '"/router/wan.acl"' "\"$S/router/wan.acl\""
# no resolver in the build: names come from a hosts file of the check's own
printf 'hosts_file %s/hosts\ndns_nameservers 127.0.0.1\n' "$S" >> "$S/squid.conf"
"$SQUID_PKG/bin/squid" -N -f "$S/squid.conf" > "$S/run.out" 2>&1 &
SQUID_PID=$!
via() {  # <with-name|without> <url> → "<tunnel status>/<answer status>"
  local cfg=""
  [ "$1" = with-name ] && cfg="proxy-user = \"gate:$PW\""
  printf '%s\n' "$cfg" | "$CURL_PKG/bin/curl" -K - -s -o /dev/null --max-time 10 \
    -x http://127.0.0.1:39128 -w '%{http_connect}/%{http_code}' "$2" || true
}
wait_answer squid via without http://example.invalid/ || { tail -n 20 "$S/run.out" "$S/log/cache.log"; exit 1; }

want() {  # <label> <want> <got>
  if [ "$3" = "$2" ]; then ok "squid, $1: $3"; else fail "squid, $1: wanted $2, got $3"; fi
}
want "no name, http://example.invalid/" "000/407" "$(via without http://example.invalid/)"
for u in https://127.0.0.1/ https://10.0.0.1/ https://100.64.0.1/ https://172.17.0.1/ \
         https://192.168.0.1/ https://169.254.169.254/ "https://[::1]/" "https://[fd00::1]/" \
         "https://[64:ff9b::a00:1]/" https://inward.doors.test/ https://both.doors.test/; do
  want "a name, $u (not global)" "403/000" "$(via with-name "$u")"
done
for u in http://127.0.0.1/ "http://[::ffff:127.0.0.1]/" http://0.0.0.0/ http://169.254.169.254/; do
  want "a name, $u (not global)" "000/403" "$(via with-name "$u")"
done
want "a name, https://1.1.1.1/ (the router's list)" "403/000" "$(via with-name https://1.1.1.1/)"
want "a name, http://1.1.1.1/ (the router's list)" "000/403" "$(via with-name http://1.1.1.1/)"
want "a name, https://1.0.0.1:22/ (a port but 443)" "403/000" "$(via with-name https://1.0.0.1:22/)"
want "a name, http://1.0.0.1:8080/ (a port but 80 and 443)" "000/403" "$(via with-name http://1.0.0.1:8080/)"
# the controls: global and not on the list, so squid TRIES — and the build has no network
for u in https://1.0.0.1/ https://outward.doors.test/; do
  got=$(via with-name "$u")
  case $got in
    403/*|*/403) fail "squid, a name, $u (global, not listed): refused — the control says the list or the set is too wide ($got)" ;;
    *) ok "squid, a name, $u (global, not listed): squid tried to connect ($got) — the control" ;;
  esac
done
sleep 1
# every refused line names no address it went to; the controls' lines are not refusals
# TCP_DENIED or TCP_DENIED_ABORTED — the second when curl hangs up before squid has sent its
# whole error page (the forge's runner, 2026-10-23); either is squid's own refusal
# errexit-ok: || true takes grep -c's exit 1 on a count of 0; a log it cannot read leaves this empty, which the -eq 19 below fails
refused=$(grep -c -E ' 403 TCP_DENIED[A-Z_]*/HIER_NONE -:- ' "$S/log/access.log" || true)
# errexit-ok: a log it cannot read counts 0 here, and $refused, read from the same log, fails the check first
went=$(grep ' 403 ' "$S/log/access.log" | grep -v -c ' -:- ' || true)
if [ "$refused" -eq 19 ] && [ "$went" -eq 0 ]; then
  ok "squid's log: 19 refusals, each naming no address it went to, each under the run's name"
else
  fail "squid's log: wanted 19 refusals with no address, read $refused — and $went 403 line(s) naming one"
  grep ' 403 ' "$S/log/access.log" | cut -d' ' -f2-9 >&2
fi
if grep -q '^[^ ]* gate 127\.0\.0\.1 CONNECT 1\.1\.1\.1:443 403 ' "$S/log/access.log"; then
  ok "squid's log: a line names the run ('gate')"
else
  fail "squid's log: no line names the run"
fi
kill "$SQUID_PID"; wait "$SQUID_PID" 2>/dev/null || true; SQUID_PID=

# ───────────────────────────── the gateway ─────────────────────────────
G=$W/gateway
mkdir -p "$G/log" "$G/tmp" "$G/secret" "$G/standins" "$G/ca" "$G/other"
# The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
# beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
# this door's own rules, alone, as before the rule.
: > "$G/refuse-ambiguous-paths.conf"
O=$OPENSSL_PKG/bin/openssl
"$O" req -x509 -newkey rsa:2048 -nodes -keyout "$G/ca/ca.key" -out "$G/ca/ca.crt" -days 2 -subj /CN=gate-ca 2>/dev/null
"$O" req -x509 -newkey rsa:2048 -nodes -keyout "$G/other/ca.key" -out "$G/other/ca.crt" -days 2 -subj /CN=other-ca 2>/dev/null
"$O" req -newkey rsa:2048 -nodes -keyout "$G/ca/up.key" -out "$G/ca/up.csr" -subj "/CN=api.anthropic.com" 2>/dev/null
printf 'subjectAltName=DNS:api.anthropic.com\n' > "$G/ca/ext"
"$O" x509 -req -in "$G/ca/up.csr" -CA "$G/ca/ca.crt" -CAkey "$G/ca/ca.key" -CAcreateserial \
  -out "$G/ca/up.crt" -days 2 -extfile "$G/ca/ext" 2>/dev/null
"$O" req -newkey rsa:2048 -nodes -keyout "$G/ca/td.key" -out "$G/ca/td.csr" -subj "/CN=api.todoist.com" 2>/dev/null
printf 'subjectAltName=DNS:api.todoist.com\n' > "$G/ca/td-ext"
"$O" x509 -req -in "$G/ca/td.csr" -CA "$G/ca/ca.crt" -CAkey "$G/ca/ca.key" -CAcreateserial \
  -out "$G/ca/td.crt" -days 2 -extfile "$G/ca/td-ext" 2>/dev/null
REAL=gate-real-token-$$
REAL_TD=gate-real-todoist-$$
printf 'proxy_set_header Authorization "Bearer %s";\n' "$REAL" > "$G/secret/auth.conf"
printf 'proxy_set_header Authorization "Bearer %s";\n' "$REAL_TD" > "$G/secret/todoist-auth.conf"
printf '"Bearer gate-standin-one" run-one;\n' > "$G/standins/standins.map"
printf '"Bearer gate-todoist-one" run-one;\n' > "$G/standins/todoist.map"
rewrite "$NGINX_CONF" "$G/nginx.conf" \
  1 'listen 0.0.0.0:8081;' 'listen 127.0.0.1:39081;' \
  1 'server api.anthropic.com:443 resolve;' 'server 127.0.0.1:39443;' \
  1 'server api.todoist.com:443 resolve;' 'server 127.0.0.1:39444;' \
  2 'include /etc/nginx/forward.conf;' "include $G/forward.conf;" \
  2 'include /etc/nginx/todoist.conf;' "include $G/todoist.conf;" \
  1 'include /standins/standins.map;' "include $G/standins/standins.map;" \
  1 'include /standins/todoist.map;' "include $G/standins/todoist.map;" \
  1 'error_log /var/log/nginx/' "error_log $G/log/" \
  1 'access_log /var/log/nginx/' "access_log $G/log/" \
  1 'pid /tmp/nginx.pid;' "pid $G/tmp/nginx.pid;" \
  5 'path /tmp/' "path $G/tmp/"
grep -c "$G/forward.conf" "$G/nginx.conf" | grep -qx 2 || { echo "nginx.conf: forward.conf not included by both paths" >&2; exit 1; }
rewrite "$FORWARD_CONF" "$G/forward.conf" \
  1 'include /secret/auth.conf;' "include $G/secret/auth.conf;" \
  1 '/etc/ssl/certs/ca-bundle.crt' "$G/ca/ca.crt"
rewrite "$TODOIST_CONF" "$G/todoist.conf" \
  1 'include /secret/todoist-auth.conf;' "include $G/secret/todoist-auth.conf;" \
  1 '/etc/ssl/certs/ca-bundle.crt' "$G/ca/ca.crt"
"$PYTHON_PKG/bin/python3" "$UPSTREAM_PY" 39443 "$G/ca/up.crt" "$G/ca/up.key" > "$G/up.out" 2>&1 &
UP_PID=$!
"$PYTHON_PKG/bin/python3" "$UPSTREAM_PY" 39444 "$G/ca/td.crt" "$G/ca/td.key" > "$G/td.out" 2>&1 &
TD_PID=$!
# the stand-ins must answer before the gateway is asked: nginx comes up faster than python, and on
# the forge's runner the first POST went 10 ms after nginx answered, to a port nobody held yet
for hp in api.anthropic.com:39443 api.todoist.com:39444; do
  for _ in $(seq 50); do
    "$CURL_PKG/bin/curl" -s -o /dev/null --max-time 2 --cacert "$G/ca/ca.crt" \
      --resolve "$hp:127.0.0.1" "https://$hp/" && break
    sleep 0.2
  done
done
start_nginx() {
  "$NGINX_PKG/bin/nginx" -t -q -e stderr -c "$G/nginx.conf" || { fail "nginx -t refused the rewritten configuration"; exit 1; }
  "$NGINX_PKG/bin/nginx" -e stderr -c "$G/nginx.conf" -g 'daemon off;' > "$G/run.out" 2>&1 &
  NGINX_PID=$!
}
start_nginx
gw() {  # <method> <path> [token] → status, the body to $G/body
  local cfg=""
  [ -n "${3:-}" ] && cfg="header = \"Authorization: Bearer $3\""
  # --path-as-is: curl sends the path as written, so an odd one reaches the gateway as the box would send it
  printf '%s\n' "$cfg" | "$CURL_PKG/bin/curl" -K - --path-as-is -s -o "$G/body" --max-time 10 -X "$1" \
    -H 'X-Api-Key: a-key-that-must-not-pass' -w '%{http_code}' -d '{}' "http://127.0.0.1:39081$2" || true
}
gwget() { printf '%s\n' "${2:+header = \"Authorization: Bearer $2\"}" | "$CURL_PKG/bin/curl" -K - -s -o /dev/null --max-time 10 -w '%{http_code}' "http://127.0.0.1:39081$1" || true; }
wait_answer gateway gwget /v1/models || { tail -n 20 "$G/run.out"; exit 1; }

gwant() { if [ "$3" = "$2" ]; then ok "the gateway, $1: $3"; else fail "the gateway, $1: wanted $2, got $3"; fi; }
gwant "no stand-in, POST /v1/messages" 401 "$(gw POST /v1/messages)"
gwant "a stand-in it does not list, POST /v1/messages" 401 "$(gw POST /v1/messages gate-standin-unlisted)"
gwant "no stand-in, GET /v1/models" 403 "$(gwget /v1/models)"
gwant "a listed stand-in, GET /v1/models" 403 "$(gwget /v1/models gate-standin-one)"
gwant "a stand-in it does not list, GET /v1/messages" 401 "$(gwget /v1/messages gate-standin-unlisted)"
gwant "a listed stand-in, GET /v1/messages (its method refused, nothing sent)" 403 "$(gwget /v1/messages gate-standin-one)"
got=$(gw POST /v1/messages gate-standin-one)
if [ "$got" = 200 ] && grep -q "\"authorization\": \"Bearer $REAL\"" "$G/body" \
   && grep -q '"x_api_key": null' "$G/body" && grep -q '"host": "api.anthropic.com"' "$G/body" \
   && ! grep -q gate-standin-one "$G/body"; then
  ok "the gateway, a listed stand-in, POST /v1/messages: on to the API with the real token in its place, the stand-in and X-Api-Key gone, Host api.anthropic.com"
else
  fail "the gateway, a listed stand-in, POST /v1/messages: $got — what the API saw: $(head -c 300 <<<"$(tr -d '\r\n' < "$G/body")")"
fi
gwant "a listed stand-in, POST /v1/messages/count_tokens" 200 "$(gw POST /v1/messages/count_tokens gate-standin-one)"
gwant "a listed stand-in, POST /v1/complete (no such path here)" 403 "$(gw POST /v1/complete gate-standin-one)"
# A path written so nginx reads one of the two, which the API would get as written: each is refused
# before anything is sent (forward.conf, the third refusal; [[nginx-path-rules-estate]]). Every one of
# them reached the API before 2026-11-30 — this list is the bench's, measured on both nginx lines.
for p in '/v1/x/../messages' '/v1/files/..%2Fmessages' '/v1/organizations/me/../../messages' \
         '/v1//messages' '/v1/%6dessages' '/v1/messages/count_tokens/../count_tokens'; do
  gwant "a listed stand-in, POST $p (nginx reads an allowed path; the API would get this one)" 403 "$(gw POST "$p" gate-standin-one)"
done
gwant "a listed stand-in, POST /v1/messages?beta=true (the SDK's query string passes)" 200 "$(gw POST '/v1/messages?beta=true' gate-standin-one)"

# ── Todoist: the daily room's three calls, for a stand-in of the Todoist list alone ──
td() {  # <method> <path> [token] [curl option…] → status, what Todoist's stand-in saw to $G/body
  local m=$1 path=$2 cfg="" body=()
  shift 2
  if [ $# -gt 0 ]; then [ -n "$1" ] && cfg="header = \"Authorization: Bearer $1\""; shift; fi
  [ "$m" = POST ] && body=(-d '{"content":"x"}')
  : > "$G/body"
  printf '%s\n' "$cfg" | "$CURL_PKG/bin/curl" -K - -s -o "$G/body" --max-time 10 -X "$m" "${body[@]}" \
    "$@" -w '%{http_code}' "http://127.0.0.1:39081$path" || true
}
saw() {  # <label> <status got> <method> <upstream path> — what Todoist's stand-in saw for a passed call
  if [ "$2" = 200 ] && grep -q "\"path\": \"$4\"" "$G/body" && grep -q "\"method\": \"$3\"" "$G/body" \
     && grep -q "\"authorization\": \"Bearer $REAL_TD\"" "$G/body" && grep -q '"host": "api.todoist.com"' "$G/body" \
     && ! grep -q gate-todoist "$G/body"; then
    ok "the gateway, Todoist, $1: on to Todoist as $3 $4, the real token in the stand-in's place, Host api.todoist.com"
  else
    fail "the gateway, Todoist, $1: $2 — what Todoist saw: $(head -c 300 <<<"$(tr -d '\r\n' < "$G/body")")"
  fi
}
TT=/todoist/api/v1/tasks
gwant "Todoist, no stand-in, GET $TT" 401 "$(td GET $TT)"
gwant "Todoist, a stand-in it does not list, GET $TT" 401 "$(td GET $TT gate-todoist-unlisted)"
gwant "Todoist, a listed model stand-in, GET $TT (never opens Todoist)" 401 "$(td GET $TT gate-standin-one)"
gwant "Todoist, a listed model stand-in, POST $TT/6Jf8VQXxpwv56VQ7/close" 401 "$(td POST $TT/6Jf8VQXxpwv56VQ7/close gate-standin-one)"
gwant "a listed Todoist stand-in, POST /v1/messages (never opens the model)" 401 "$(gw POST /v1/messages gate-todoist-one)"
gwant "a listed Todoist stand-in, GET /v1/messages" 401 "$(gwget /v1/messages gate-todoist-one)"
saw "list, GET $TT?cursor=c1&limit=200" "$(td GET "$TT?cursor=c1&limit=200" gate-todoist-one)" GET "/api/v1/tasks?cursor=c1&limit=200"
saw "create, POST $TT" "$(td POST $TT gate-todoist-one)" POST /api/v1/tasks
saw "close, POST $TT/6Jf8VQXxpwv56VQ7/close" "$(td POST $TT/6Jf8VQXxpwv56VQ7/close gate-todoist-one)" POST /api/v1/tasks/6Jf8VQXxpwv56VQ7/close
# what goes on is the path nginx judged, never the request as sent ([[nginx-path-rules-estate]])
saw "a path with a .. as sent, GET /todoist/api/v1/x/../tasks" "$(td GET /todoist/api/v1/x/../tasks gate-todoist-one --path-as-is)" GET /api/v1/tasks
for call in "DELETE $TT" "PUT $TT" "GET $TT/6Jf8VQXxpwv56VQ7/close" "DELETE $TT/6Jf8VQXxpwv56VQ7/close" \
            "GET /todoist/api/v1/projects" "POST $TT/6Jf8VQXxpwv56VQ7" "POST $TT/6Jf8VQXxpwv56VQ7/reopen" \
            "POST $TT/6Jf8.VQ7/close" "POST /todoist/api/v1/tasks/%2e%2e/projects" "GET /todoist/api/v1/tasks/" \
            "GET /todoist/sync/v9/sync" "GET /todoist"; do
  gwant "a listed Todoist stand-in, $call (a call the room does not make, nothing sent)" 403 "$(td ${call% *} "${call#* }" gate-todoist-one)"
done
# a reload, as obsidianai-gateway-standins does: a new list is read, the old stand-in is gone
printf '"Bearer gate-standin-two" run-two;\n' > "$G/standins/standins.map.new"
mv "$G/standins/standins.map.new" "$G/standins/standins.map"
printf '"Bearer gate-todoist-two" run-two;\n' > "$G/standins/todoist.map.new"
mv "$G/standins/todoist.map.new" "$G/standins/todoist.map"
kill -HUP "$NGINX_PID"
# done when the new list answers for both, three times running: for a moment after a reload the
# worker on its way out can still take a connection, on the old list (the forge's runner, 2026-10-23)
streak=0
for _ in $(seq 100); do
  if [ "$(gwget /v1/messages gate-standin-two)" = 403 ] && [ "$(gwget /v1/messages gate-standin-one)" = 401 ]; then
    streak=$((streak + 1)); [ "$streak" -ge 3 ] && break
  else
    streak=0
  fi
  sleep 0.1
done
gwant "after a reload, the new stand-in, GET /v1/messages" 403 "$(gwget /v1/messages gate-standin-two)"
gwant "after a reload, the dropped stand-in, GET /v1/messages" 401 "$(gwget /v1/messages gate-standin-one)"
gwant "after a reload, the new Todoist stand-in, DELETE $TT" 403 "$(td DELETE $TT gate-todoist-two)"
gwant "after a reload, the dropped Todoist stand-in, DELETE $TT" 401 "$(td DELETE $TT gate-todoist-one)"
if grep -q 'box=run-one method=POST path=/v1/messages status=200 upstream=200' "$G/log/access.log"; then
  ok "the gateway's log: the run's name, the path, both statuses"
else
  fail "the gateway's log: no line for run-one's POST"
fi
if grep -qF 'method=POST path=/v1/files/..%2Fmessages status=403 upstream=- ' "$G/log/access.log"; then
  ok "the gateway's log: a refused odd path under its own spelling, sent nowhere"
else
  fail "the gateway's log: no line naming the refused /v1/files/..%2Fmessages as it was sent"
fi
if grep -q "box=run-one method=POST path=$TT/6Jf8VQXxpwv56VQ7/close status=200 upstream=200" "$G/log/access.log" \
   && grep -q "box=run-one method=DELETE path=$TT status=403 upstream=- " "$G/log/access.log"; then
  ok "the gateway's log: a Todoist call under the run's name, the path as asked, both statuses; a refused one sent nowhere"
else
  fail "the gateway's log: no line for run-one's Todoist close, or for its refused DELETE"
fi
if grep -q -e "$REAL" -e "$REAL_TD" -e gate-standin -e gate-todoist "$G/log/access.log" "$G/log/error.log" 2>/dev/null; then
  fail "the gateway's logs hold a token or a stand-in"
else
  ok "the gateway's logs: no token, no stand-in"
fi
kill "$NGINX_PID"; wait "$NGINX_PID" 2>/dev/null || true; NGINX_PID=
# the API's and Todoist's certificates are verified: trusting another CA, the same calls end at the gateway
sed -i "s|$G/ca/ca.crt|$G/other/ca.crt|" "$G/forward.conf" "$G/todoist.conf"
start_nginx
wait_answer gateway gwget /v1/models || exit 1
gwant "the API's certificate from a CA it does not trust, POST /v1/messages" 502 "$(gw POST /v1/messages gate-standin-two)"
gwant "Todoist's certificate from a CA it does not trust, GET $TT" 502 "$(td GET $TT gate-todoist-two)"

printf 'doors configs: %s FAIL\n' "$fails"
[ "$fails" -eq 0 ]
