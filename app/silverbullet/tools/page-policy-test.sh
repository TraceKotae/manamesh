#!/usr/bin/env bash
# app/silverbullet/tools/page-policy-test.sh <nginx> <app/silverbullet/config/nginx.conf>
#
# Which answers of the pod leave with the policy that shows a page and runs nothing, proven against a real
# nginx (checks.silverbullet-page-policy; ADR-0091 amended 2026-10-12; [[silverbullet-html-file-runs-as-page]]).
# The file API hands out an `.html` file from a space as a web page under the space's own name, and its
# script is then the signed-in member. The pod's nginx sets `Content-Security-Policy: sandbox; …` on an
# answer that is a space's file and of a type a browser shows as a document that can carry script — and on
# nothing else, least of all on the app's own pages, which are text/html too.
#
# The config under test is the file the pod mounts, with its listeners moved to unix sockets and its
# certificate lines dropped so that it runs in a build. Behind it stands a fixture that answers what the
# request's own query asks for — a type, the file API's mark or none, a status — so each case says exactly
# which answer the rule was shown. Every case reads three things back: the status, the policy (absent, or
# the one line, written out), and that the pod's five other headers are still there once each — a header
# set in the wrong place would have dropped them.
#
# Two contrasts, each of which must change the answer or this script can no longer see what it is for:
#   * the config without the policy's `add_header` — a space's `.html` file must leave without a policy;
#   * the config with the rule's "is a space's file" taken out, the type alone deciding — the app's own page
#     must then get the policy, which is the mistake the rule's second half exists to prevent.
#
# What it cannot see: what a browser does with the policy — checks.silverbullet-code opens such a file in
# the client's own browser and fails if its script ran — whether the server still marks its files
# (`X-Permission`; measured on the pod's image 2026-10-12, and the address decides when it does not), and
# HTTP/2, which a unix socket without TLS does not speak.
set -euo pipefail
ngx=$1
conf=$(realpath "$2")
d=$(mktemp -d)
POLICY="sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:"

temps() { # $1 = prefix for this process's temp dirs
  printf 'client_body_temp_path %s/%s-cb; proxy_temp_path %s/%s-px; fastcgi_temp_path %s/%s-fc; uwsgi_temp_path %s/%s-uw; scgi_temp_path %s/%s-sc;' \
    "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1" "$d" "$1"
}

# --- the fixture app: answers what the query asks for -------------------------------------------
#   t=<kind of type>   m=<the file API's mark, or absent>   c=<status, 200 when absent>
cat > "$d/app.py" <<'PY'
import socketserver, sys, urllib.parse
from http.server import BaseHTTPRequestHandler

TYPES = {
    "html": "text/html", "htmlc": "text/html; charset=utf-8", "HTML": "TEXT/HTML;charset=UTF-8",
    "htmlx": "text/htmlx", "xhtml": "application/xhtml+xml", "svg": "image/svg+xml", "xml": "text/xml",
    "axml": "application/xml", "js": "text/javascript", "css": "text/css", "txt": "text/plain",
    "json": "application/json", "png": "image/png", "pdf": "application/pdf", "bin": "application/octet-stream",
}

class Fixture(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *args): pass
    def address_string(self): return "front"
    def answer(self):
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        code = int(q.get("c", ["200"])[0])
        body = b"" if code in (204, 304) or self.command == "HEAD" else b"fixture\n"
        self.send_response(code)
        kind = q.get("t", [""])[0]
        if kind in TYPES:
            self.send_header("Content-Type", TYPES[kind])
        if "m" in q:
            self.send_header("X-Permission", q["m"][0])
        self.send_header("Content-Length", str(len(b"fixture\n") if self.command == "HEAD" and code == 200 else len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_GET = do_HEAD = do_PUT = answer

class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

Server(sys.argv[1], Fixture).serve_forever()
PY

# --- the pod's config, its build-hostile lines swapped ------------------------------------------
swap() { # <file> exact-line pattern (after leading blanks), replacement ('' deletes the line)
  local n
  n=$(grep -c -E "^[[:space:]]*$2\$" "$1" || true)
  [ "$n" = 1 ] || { echo "page-policy-test: expected exactly one line '$2' in $conf, found $n"; exit 1; }
  if [ -n "$3" ]; then sed -i -E "s|^([[:space:]]*)$2\$|\\1$3|" "$1"; else sed -i -E "\\|^[[:space:]]*$2\$|d" "$1"; fi
}
# The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
# beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
# this door's own rules, alone, as before the rule.
: > "$d/refuse-ambiguous-paths.conf"
front() { # <name> -> $d/<name>.conf around a copy of the pod's config listening on $d/<name>.sock
  cp "$conf" "$d/$1.pod.conf"; chmod u+w "$d/$1.pod.conf"
  swap "$d/$1.pod.conf" 'upstream silverbullet_app \{ server 127\.0\.0\.1:3000; \}' "upstream silverbullet_app { server unix:$d/app.sock; }"
  swap "$d/$1.pod.conf" 'listen 443 ssl;'                "listen unix:$d/$1.sock;"
  swap "$d/$1.pod.conf" 'listen \[::\]:443 ssl;'         ''
  swap "$d/$1.pod.conf" 'http2 on;'                      ''
  swap "$d/$1.pod.conf" 'ssl_certificate +/etc/tls/fullchain\.pem;' ''
  swap "$d/$1.pod.conf" 'ssl_certificate_key /etc/tls/key\.pem;'    ''
  swap "$d/$1.pod.conf" 'listen 80;'                     "listen unix:$d/$1-plain.sock;"
  swap "$d/$1.pod.conf" 'listen \[::\]:80;'              ''
  cat > "$d/$1.conf" <<EOF
pid $d/$1.pid;
error_log $d/error.log warn;
events { worker_connections 64; }
http {
  access_log off;
  $(temps "$1")
  include $d/$1.pod.conf;
}
EOF
}
front seat
# the contrast without the header: the one line that sends the policy, gone
front noheader
# shellcheck disable=SC2016  # the pattern names nginx's variable, not the shell's
swap "$d/noheader.pod.conf" 'add_header Content-Security-Policy +\$sb_page_policy always;' ''
# the contrast where the type alone decides: the rule's "is a space's file" taken out of its pattern
front typeonly
grep -c -F '"~*^[^:]+:[ \t]*(?:text/html' "$d/typeonly.pod.conf" | grep -qx 1 \
  || { echo "page-policy-test: the rule's pattern is not the one this script was written for"; exit 1; }
sed -i 's|"~\*^\[^:\]+:\[ \\t\]\*(?:text/html|"~*^[^:]*:[ \\t]*(?:text/html|' "$d/typeonly.pod.conf"
grep -q -F '"~*^[^:]*:[ \t]*(?:text/html' "$d/typeonly.pod.conf" \
  || { echo "page-policy-test: could not take the file test out of the rule for the contrast"; exit 1; }

pids=()
python3 "$d/app.py" "$d/app.sock" & pids+=($!)
for c in seat noheader typeonly; do
  "$ngx" -p "$d" -c "$d/$c.conf" -e "$d/error.log" -g 'daemon off;' &
  pids+=($!)
done
trap 'kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true' EXIT

up=no
for _ in $(seq 2000); do
  # -f: a front that is up before the fixture answers 502, which is no answer
  if curl -fs -o /dev/null --unix-socket "$d/seat.sock" http://seat/.ping \
    && curl -fs -o /dev/null --unix-socket "$d/noheader.sock" http://seat/.ping \
    && curl -fs -o /dev/null --unix-socket "$d/typeonly.sock" http://seat/.ping; then
    up=yes
    break
  fi
done
if [ "$up" != yes ]; then
  echo "the fixture never answered ($("$ngx" -v 2>&1)):"
  cat "$d/error.log"
  exit 1
fi

# "<status>|<the policy, or - for none>|<how often each of the pod's five other headers came>" for a request
# target sent byte for byte as written.
read_back() { # socket method target
  local h
  h=$(curl -s -o /dev/null -D - -X "$2" --unix-socket "$1" --request-target "$3" http://sb-research.manamesh.org/ | tr -d '\r')
  printf '%s|%s|%s' "$(sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p' <<<"$h")" \
    "$(grep -i '^content-security-policy: ' <<<"$h" | sed 's/^[^:]*: //' | paste -sd '+' | grep . || echo -)" \
    "$(for n in strict-transport-security x-content-type-options x-frame-options x-robots-tag x-manamesh-pod; do grep -ci "^$n: " <<<"$h" || true; done | paste -sd '')"
}

fail=0
count=0
check() { # socket <policy|none> target what [status when not 200] [method when not GET]
  local got want
  case "$2" in
    policy) want="${5:-200}|$POLICY|11111" ;;
    none)   want="${5:-200}|-|11111" ;;
    *) echo "page-policy-test: unknown verdict '$2'"; exit 1 ;;
  esac
  got=$(read_back "$1" "${6:-GET}" "$3")
  count=$((count + 1))
  if [ "$got" = "$want" ]; then
    printf 'ok   %-6s %-44s %s\n' "$2" "$3" "$4"
  else
    printf 'FAIL %-6s %-44s %s — got [%s] want [%s]\n' "$2" "$3" "$4" "$got" "$want"
    fail=1
  fi
}

seat=$d/seat.sock

# --- a space's file that a browser would show as a page: the policy ------------------------------
check "$seat" policy '/.fs/court/ruling.html?t=html&m=rw'      'an .html file, as the server sends it'
check "$seat" policy '/.fs/court/ruling.htm?t=htmlc&m=rw'      'the type with a charset'
check "$seat" policy '/.fs/court/ruling.html?t=HTML&m=ro'      'the type in capitals, a read-only member'
check "$seat" policy '/.fs/a.xhtml?t=xhtml&m=rw'               'XHTML'
check "$seat" policy '/.fs/a.svg?t=svg&m=rw'                   'an SVG'
check "$seat" policy '/.fs/a.xml?t=xml&m=rw'                   'XML, as text'
check "$seat" policy '/.fs/a.xml?t=axml&m=rw'                  'XML, as application'
check "$seat" policy '/.fs/court/ruling.html?t=html&m=rw'      'the same file asked for with HEAD' 200 HEAD
# either half of "is a space's file" is enough
check "$seat" policy '/.fs/court/ruling.html?t=html'           'by its address alone: a server that stopped marking its files'
check "$seat" policy '/.fs%2fcourt%2fruling.html?t=html'       'by its address, the slash encoded'
check "$seat" policy '/.FS/court/ruling.html?t=html'           'by its address, in capitals'
check "$seat" policy '/notes/.fs/ruling.html?t=html&m=rw'      'by the mark alone: a file under an address this config does not know'
check "$seat" policy '/some/page?t=html&m=rw'                  'by the mark alone, anywhere'

# --- everything else: no policy ---------------------------------------------------------------------
check "$seat" none '/?t=html'                                  "the app's own page"
check "$seat" none '/index?t=html'                             "the app's page for a note"
check "$seat" none '/Folder/Deep%20Note?t=htmlc'               "the app's page for a note in a folder"
check "$seat" none '/.auth?t=html'                             'the sign-in page'
check "$seat" none '/.dashboard/?t=html'                       'the Dashboard'
check "$seat" none '/.fsx/a.html?t=html'                       'an address that only looks like the file API'
check "$seat" none '/x/.fs/a.html?t=html'                      'the file API named deeper in an address, unmarked'
check "$seat" none '/.fs/plug.plug.js?t=js&m=rw'               'a plug: the client starts it as a worker'
check "$seat" none '/.fs/style.css?t=css&m=rw'                 'a stylesheet'
check "$seat" none '/.fs/notes.txt?t=txt&m=rw'                 'plain text'
check "$seat" none '/.fs/index.md?t=txt&m=rw'                  'a page'
check "$seat" none '/.fs/data.json?t=json&m=rw'                'JSON'
check "$seat" none '/.fs/doc.pdf?t=pdf&m=rw'                   'a PDF'
check "$seat" none '/.fs/pic.png?t=png&m=rw'                   'an image'
check "$seat" none '/.fs/a.html?t=bin&m=rw'                    'an .html file asked for as bytes (Accept: application/octet-stream)'
check "$seat" none '/.fs/a.html?t=htmlx&m=rw'                  'a type that only begins like text/html'
check "$seat" none '/.fs/a.html?m=rw'                          'an answer that names no type'
check "$seat" none '/.fs/a.html?c=304'                         'not modified: a 304 names no type (the header says what follows)' 304
check "$seat" none '/.fs/a.html?t=json&c=401'                  'not signed in' 401
check "$seat" none '/.fs/a.html?t=json&c=404'                  'no such file' 404

# --- the contrasts ------------------------------------------------------------------------------------
check "$d/noheader.sock" none   '/.fs/court/ruling.html?t=html&m=rw' "contrast, the header's line gone: a space's .html file leaves bare"
check "$d/typeonly.sock" policy '/?t=html'                           "contrast, the type alone deciding: the app's own page is stopped"
check "$d/typeonly.sock" policy '/.auth?t=html'                      'contrast, the type alone deciding: so is the sign-in page'

echo "$("$ngx" -v 2>&1): $count cases, $([ "$fail" = 0 ] && echo 'page policy proven' || echo 'page policy BROKEN')"
exit "$fail"
