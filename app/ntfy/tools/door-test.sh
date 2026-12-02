#!/usr/bin/env bash
# app/ntfy/tools/door-test.sh — the door rule, proven against the nginx and the ntfy the pod runs
# (checks.ntfy-door; [[poke-topics-fixed-body-row]], ADR-0008 and ADR-0033 amended 2026-10-12).
#
# The rule (app/ntfy/config/nginx.conf, its header's ⭐): a topic that only carries pokes takes at most a
# poke. nginx answers 413 to a publish whose body is larger than a poke on every address that is no page
# door, and ntfy never sees it. It is for one mistake: a GitLab webhook made by hand sends the whole event
# as its body, to a topic every peer that reaches ntfy can read for twelve hours.
#
# What runs here is the pod's own ([[ntfy-docker]], 2026-11-23; the lane-1 container's until then): the
# nginx binary and the main config of the nginx image the pod loads, with the pod's two files in its
# conf.d as compose mounts them — config/nginx.conf and the page rule — and the ntfy binary of the ntfy
# image the pod loads, with the pod's config/server.yml. The check hands in the two image tarballs; their
# layers are unpacked here, and nginx, a musl build, runs through its image's own loader with the image's
# own `daemon off;`. Three things are swapped so that it runs in a build: nginx's listeners move to the
# build's loopback and its certificate lines are dropped, its log, pid and temp paths move to a scratch
# folder, and so do ntfy's two state files. Nothing else is changed. Every answer is read twice: what
# nginx said, and what ntfy holds for the topic afterwards, asked of ntfy itself.
#
# What it holds, each with the run that shows the assertion can fail:
#   1. on a poke topic — the eight the estate has, and one nobody listed — a poke is taken and kept; a
#      body of 2000 bytes, under the smallest whole event ever read from a topic (2.1 KB), is answered
#      413 and nothing of it is kept: POST and PUT, with a length and without one, HTTP/1.1 and HTTP/2,
#      in one piece and in drips;
#   2. the rule's own edge: a body of exactly the cap is taken, one byte more is not;
#   3. a page still reaches the phone: each of the six publishers of pages — the press, Gatus, the
#      games reaper, nas's Pi watchdog, msa2's stranger check and msa2's doors watch — has its declared
#      address read from where it is declared, and a page of 2000 bytes sent there the way that
#      publisher sends it is taken and kept;
#   4. no spelling of a page door's address puts a page on a poke topic, and a GitLab event sent to the
#      root, where ntfy's own JSON goes, is answered 400 for lack of a topic;
#   5. the two contrasts: the same config with the cap taken out must let the 2000 bytes onto a poke
#      topic, and with the poke door's request buffering taken out must keep a piece of a body sent in
#      drips — if either does not open its hole here, this script can no longer see it.
#
# What the rule does not stop is fired too and said, not judged: ntfy's own JSON at the root names its
# topic inside the body, so the root's page fits any topic; and a message carried in the address or in a
# header has no body to measure. Neither is a webhook's event.
#
# What it cannot see: TLS (the certificate lines are dropped, so HTTP/2 is spoken without it), the
# sidecar's netns (both listen on the build's loopback, as they do on the netns's), the layers' whiteouts
# (none of the files used here needs one), and what GitLab does with a 413 — it backs the hook off, by
# its own documentation; not fired here.
set -euo pipefail
: "${nginxImage:?}" "${ntfyImage:?}" "${podNginx:?}" "${podServer:?}" "${pageRule:?}" "${pressTopic:?}" "${piWatchScript:?}" "${gatusConfig:?}" "${reaperFlow:?}" "${strangerStart:?}" "${doorsStart:?}"

say() { echo "$*"; }
# To stderr: some of what fails here runs inside a `$(…)`, which would keep a word said on stdout to itself —
# fired 2026-10-12, when four of eight reds made on purpose ended the run without their reason.
fail() { echo "door-test: $*" >&2; exit 1; }

d=$(mktemp -d)

# An image's root, unpacked layer by layer in its manifest's order — what docker mounts, short of whiteouts.
unpack() { # <image tarball> <dir>
  local layers layer
  mkdir -p "$2"
  layers=$(tar -xOf "$1" manifest.json | python3 -c 'import json, sys; print(" ".join(json.load(sys.stdin)[0]["Layers"]))') \
    || fail "$1 has no manifest that names its layers"
  [ -n "$layers" ] || fail "$1 names no layers"
  for layer in $layers; do
    tar -xOf "$1" "$layer" | tar -x -C "$2" --no-same-owner --exclude='dev/*' || fail "layer $layer of $1 did not unpack"
  done
}
unpack "$nginxImage" "$d/nginx-root"
unpack "$ntfyImage" "$d/ntfy-root"
NR=$d/nginx-root
ntfy=$d/ntfy-root/usr/bin/ntfy
if ! loader=$(find "$NR/lib" -maxdepth 1 -name 'ld-musl-*.so.1' -print -quit) || [ -z "$loader" ] \
  || [ ! -x "$NR/usr/sbin/nginx" ] || [ ! -f "$NR/etc/nginx/nginx.conf" ]; then
  fail "the nginx image holds no musl loader, /usr/sbin/nginx or /etc/nginx/nginx.conf — it is no longer the image this script was written for"
fi
[ -x "$ntfy" ] || fail "the ntfy image holds no /usr/bin/ntfy"
# The image's nginx, through the image's own loader and libraries. An array and not a function: a function
# started with `&` runs in a subshell, `$!` names the subshell, and killing it leaves nginx answering — fired
# 2026-11-23, when the next variant's probes were answered by the nginx before it.
NGINX=("$loader" --library-path "$NR/lib:$NR/usr/lib" "$NR/usr/sbin/nginx")
conf=$podNginx
yml=$podServer
[ -f "$conf" ] && [ -f "$yml" ] && [ -f "$pageRule" ] || fail "the pod's config/nginx.conf, config/server.yml or the page rule was not handed in"
FRONT=http://127.0.0.1:18443
# errexit-ok: $yml was read as a file above, so sed cannot fail on it; the guard is for no listen-http in it
BACK=$(sed -n -E 's/^listen-http: *"?([0-9.]+:[0-9]+)"?.*/\1/p' "$yml")
[ -n "$BACK" ] || fail "ntfy's settings name no listen-http"
BACK=http://$BACK
NG=; NT=
down() { [ -z "$NG" ] || kill "$NG" 2>/dev/null || true; [ -z "$NT" ] || kill "$NT" 2>/dev/null || true; wait 2>/dev/null || true; NG=; NT=; }
trap down EXIT

# One line of the config, swapped: the pattern must match exactly one line, or the config is no longer
# the one this script was written for.
swap() { # <file> <exact line, a regex after leading blanks> <replacement; '' deletes the line>
  local n; n=$(grep -c -E "^[[:space:]]*$2\$" "$1" || true)
  [ "$n" = 1 ] || fail "expected exactly one line '$2' in $(basename "$1") under test, found $n"
  if [ -n "$3" ]; then sed -i -E "s|^([[:space:]]*)$2\$|\\1$3|" "$1"; else sed -i -E "\\|^[[:space:]]*$2\$|d" "$1"; fi
}

# The cap as the config under test has it: the one size the ntfy server block sets for itself, at its own
# depth — a location's 15M never matches, being no number of bytes.
# errexit-ok: $conf was read as a file above, so awk cannot fail on it; the guard is for no cap in it
cap=$(awk '/server_name ntfy\.manamesh\.org;/{f=1} f&&/^    client_max_body_size [0-9]+;$/{gsub(/[^0-9]/,""); print; exit}' "$conf")
[ -n "$cap" ] || fail "the ntfy server block sets no client_max_body_size in bytes: the rule is not in the config"
doors=$(awk '/server_name ntfy\.manamesh\.org;/{f=1} f&&/^    location = /{print $3}' "$conf" | tr '\n' ' ')
say "the config under test: a cap of $cap bytes; page doors: $doors"

up() { # <name> [cap-out|buffering-out] -> ntfy and nginx running, the variant's change made and read back
  local name=$1 variant=${2-} r=$d/$1
  down
  # Nothing may answer the front before this run's nginx does: a front left over would answer its probes.
  for _ in $(seq 1 50); do curl -s -o /dev/null -m 1 "$FRONT/" || break; sleep 0.1; done
  ! curl -s -o /dev/null -m 1 "$FRONT/" || fail "something still answers $FRONT before $name starts — a front left over would answer its probes"
  mkdir -p "$r/state" "$r/tmp" "$r/conf.d"
  # The estate's ambiguous-path rule (modules/nginx-ambiguous-paths.nix) opens each server and is read
  # beside the main config; it has a proof of its own, so here it is an empty file: what is fired is
  # this door's own rules, alone, as before the rule.
  : > "$r/refuse-ambiguous-paths.conf"
  sed -E "s|^(cache-file\|auth-file): *\"?/var/lib/ntfy/([a-z.]+)\"?\$|\\1: \"$r/state/\\2\"|" "$yml" > "$r/server.yml"
  [ "$(grep -c "$r/state/" "$r/server.yml")" = 2 ] || fail "ntfy's two state files were not both moved"
  # The nginx image's main config, its paths moved: what includes the pod's conf.d in the pod.
  cp "$NR/etc/nginx/nginx.conf" "$r/nginx.conf"; chmod u+w "$r/nginx.conf"
  swap "$r/nginx.conf" 'error_log +/var/log/nginx/error\.log notice;' "error_log $r/nginx-error.log warn;"
  swap "$r/nginx.conf" 'pid +/run/nginx\.pid;' "pid $r/nginx.pid;"
  swap "$r/nginx.conf" 'include +/etc/nginx/mime\.types;' "include $NR/etc/nginx/mime.types;"
  swap "$r/nginx.conf" 'access_log +/var/log/nginx/access\.log +main;' 'access_log off;'
  swap "$r/nginx.conf" 'include /etc/nginx/conf\.d/\*\.conf;' "include $r/conf.d/*.conf;"
  swap "$r/nginx.conf" 'http \{' "http { client_body_temp_path $r/tmp/cb; proxy_temp_path $r/tmp/px; fastcgi_temp_path $r/tmp/fc; uwsgi_temp_path $r/tmp/uw; scgi_temp_path $r/tmp/sc;"
  # The pod's conf.d, as compose mounts it: its site, and the page rule beside it.
  cp "$conf" "$r/conf.d/default.conf"; chmod u+w "$r/conf.d/default.conf"
  cp "$pageRule" "$r/conf.d/page-revalidate.conf"
  swap "$r/conf.d/default.conf" 'listen 80 default_server;' 'listen 127.0.0.1:18480 default_server;'
  swap "$r/conf.d/default.conf" 'listen 443 ssl;' 'listen 127.0.0.1:18443;'
  swap "$r/conf.d/default.conf" 'listen \[::\]:443 ssl;' ''
  swap "$r/conf.d/default.conf" 'ssl_certificate +/etc/tls/fullchain\.pem;' ''
  swap "$r/conf.d/default.conf" 'ssl_certificate_key +/etc/tls/key\.pem;' ''
  case "$variant" in
    cap-out) swap "$r/conf.d/default.conf" "client_max_body_size $cap;" 'client_max_body_size 15M;' ;;
    buffering-out) swap "$r/conf.d/default.conf" 'proxy_request_buffering on;' '' ;;
    '') ;;
    *) fail "no such variant: $variant" ;;
  esac
  "$ntfy" serve -c "$r/server.yml" > "$r/ntfy.log" 2>&1 & NT=$!
  # `daemon off;` is the image's own CMD (`nginx -g 'daemon off;'`): its main config leaves it out.
  "${NGINX[@]}" -p "$r" -c "$r/nginx.conf" -e "$r/nginx-error.log" -g 'daemon off;' > "$r/nginx.out" 2>&1 & NG=$!
  for _ in $(seq 1 150); do
    curl -fs -o /dev/null -m 2 "$FRONT/v1/health" && return 0
    kill -0 "$NG" 2>/dev/null || { cat "$r/nginx.out" "$r/nginx-error.log"; fail "nginx exited ($name)"; }
    kill -0 "$NT" 2>/dev/null || { tail -n 20 "$r/ntfy.log"; fail "ntfy exited ($name)"; }
    sleep 0.1
  done
  fail "the front did not answer /v1/health within 15 s ($name)"
}

bytes() { head -c "$1" /dev/zero | tr '\0' 'a' 2>/dev/null || true; }   # quiet when the reader has heard enough
# What ntfy holds for a topic, asked of ntfy itself: the sizes of its messages, e.g. `15 2000`; empty for none.
held() {
  curl -fsS -m 5 "$BACK/$1/json?poll=1" | python3 -c '
import json, sys
print(" ".join(str(len(json.loads(l)["message"].encode())) for l in sys.stdin if l.strip() and json.loads(l).get("event") == "message"))'
}
n=0
# One publish: nginx must answer <code>, and ntfy must then hold exactly <sizes> for <topic>.
expect() { # <code> <sizes held afterwards, '' for none> <topic> <what it is> <curl arguments…>
  local code=$1 want=$2 topic=$3 what=$4 got has; shift 4
  got=$(curl -s -o /dev/null -w '%{http_code}' -m 20 "$@") || true
  has=$(held "$topic") || fail "ntfy could not be asked what it holds for $topic ($what)"
  n=$((n + 1))
  [ "$got" = "$code" ] || fail "$what: answered $got, want $code (ntfy holds '$has' for $topic)"
  [ "$has" = "$want" ] || fail "$what: answered $got, and ntfy holds '$has' for $topic, want '$want'"
  printf '  %-78s %s, holds [%s]\n' "$what" "$got" "$has"
}
# The same, said and not judged — for what the rule does not stop. A 429 is ntfy's rate limit for this
# client, not an answer to the probe: it could not look, so the run stops — fired 2026-10-18, when a fifth
# page publisher spent the budget and two of these lines read "429, holds []" under a GREEN.
seen() { # <topic> <what it is> <curl arguments…>
  local topic=$1 what=$2 got; shift 2
  got=$(curl -s -o /dev/null -w '%{http_code}' -m 20 "$@") || true
  [ "$got" != 429 ] || fail "$what: answered 429 — ntfy's rate limit for one client, so the probe could not look; this run asks one ntfy too much (give the section an 'up' of its own)"
  printf '  %-78s %s, holds [%s]\n' "seen, not judged: $what" "$got" "$(held "$topic")"
}
drips() { for _ in $(seq 1 20); do bytes 100; sleep 0.05; done; }   # 2000 bytes, a hundred at a time

bytes 2000 > "$d/b2000"
POKE='{"poke":"push"}'
EVENT=$(python3 -c 'import json; print(json.dumps({"object_kind": "push", "project": {"name": "x" * 1900}}))')

# ---- 1 and 2: the rule ------------------------------------------------------------------------------
up rule
say
say "== 1. a poke topic takes a poke and nothing larger"
for t in manamesh-deploy manamesh-ci-poke forgebee-deploy wallbee-deploy manamesh-builders manamesh-pibuilder obsidianai-scan silverbullet-sync a-topic-nobody-listed; do
  expect 200 15 "$t" "$t: a poke of 15 bytes" -d "$POKE" "$FRONT/$t"
  expect 413 15 "$t" "$t: 2000 bytes" --data-binary @"$d/b2000" "$FRONT/$t"
done
t=shapes
expect 413 '' $t "2000 bytes, PUT" -X PUT --data-binary @"$d/b2000" "$FRONT/$t"
expect 413 '' $t "2000 bytes, HTTP/1.1 without a length, one piece" --http1.1 -T - "$FRONT/$t" < "$d/b2000"
expect 413 '' $t "2000 bytes, HTTP/1.1 without a length, in drips" --http1.1 -T - "$FRONT/$t" < <(drips)
expect 413 '' $t "2000 bytes, HTTP/2 with a length" --http2-prior-knowledge --data-binary @"$d/b2000" "$FRONT/$t"
expect 413 '' $t "2000 bytes, HTTP/2 without a length, one piece" --http2-prior-knowledge -T - "$FRONT/$t" < "$d/b2000"
expect 413 '' $t "2000 bytes, HTTP/2 without a length, in drips" --http2-prior-knowledge -T - "$FRONT/$t" < <(drips)
expect 413 '' $t "a GitLab-like event of ${#EVENT} bytes" -H 'Content-Type: application/json' --data-binary "$EVENT" "$FRONT/$t"
expect 200 100 $t "100 bytes without a length, HTTP/2 (under the cap)" --http2-prior-knowledge -T - "$FRONT/$t" < <(bytes 100)

say
say "== 2. the edge: $cap bytes are taken, $((cap + 1)) are not"
expect 200 "$cap" edge "exactly $cap bytes" --data-binary "$(bytes "$cap")" "$FRONT/edge"
expect 413 "$cap" edge "$((cap + 1)) bytes" --data-binary "$(bytes $((cap + 1)))" "$FRONT/edge"

# ---- 3: every publisher of pages, at the address it declares ------------------------------------------
# An ntfy of its own from here on: one ntfy answers one client ~60 requests at once (its default burst),
# and sections 1-4 with what the rule does not stop ask more than that.
up pages
say
say "== 3. a page of 2000 bytes at each page publisher's declared address"
door_of() { # <address> <whose> -> its path, which must be one of the config's page doors
  local path; path=$(printf '%s' "$1" | sed -n -E 's|^https://ntfy\.manamesh\.org(/[A-Za-z0-9_-]*)?$|\1|p')
  case "$1" in https://ntfy.manamesh.org|https://ntfy.manamesh.org/*) ;; *) fail "$2 publishes to '$1', which is not this ntfy" ;; esac
  [ -n "$path" ] || path=/
  case " $doors " in *" $path "*) ;; *) fail "$2 publishes pages to $path, which is no page door ($doors): its pages would be answered 413 — add a 'location = $path' page door to app/ntfy/config/nginx.conf" ;; esac
  printf '%s' "$path"
}
press=$(door_of "$pressTopic" "the press (hosts/msa2/press/roster.nix, pages)")
expect 200 2000 "${press#/}" "the press: plain text to $press" --data-binary @"$d/b2000" "$FRONT$press"

watch_url=$(printf '%s' "$piWatchScript" | grep -o -E 'https://ntfy\.manamesh\.org[A-Za-z0-9/_-]*' | sort -u)
[ "$(printf '%s\n' "$watch_url" | grep -c .)" = 1 ] || fail "nas's Pi watchdog names not exactly one ntfy address: '$watch_url'"
watch=$(door_of "$watch_url" "nas's Pi watchdog (hosts/nas/pi-watchdog.nix)")
expect 200 "2000" "${watch#/}" "nas's Pi watchdog: text with a title to $watch" -X POST -H 'X-Title: Pi monitoring DOWN' -H 'X-Priority: 5' --data-binary @"$d/b2000" "$FRONT$watch"

reaper_url=$(python3 - "$reaperFlow" <<'PY'
import sys, yaml
found = []
def walk(node):
    if isinstance(node, dict):
        uri = node.get("uri")
        if isinstance(uri, str) and "ntfy.manamesh.org" in uri:
            found.append(uri)
        for value in node.values():
            walk(value)
    elif isinstance(node, list):
        for value in node:
            walk(value)
walk(yaml.safe_load(open(sys.argv[1])))
print("\n".join(sorted(set(found))))
PY
)
[ "$(printf '%s\n' "$reaper_url" | grep -c .)" = 1 ] || fail "the games reaper's flow names not exactly one ntfy address: '$reaper_url'"
reaper=$(door_of "$reaper_url" "the games reaper (app/kestra-flows/games-reaper.yaml)")
expect 200 "2000 2000" "${reaper#/}" "the games reaper: text with a title to $reaper" -X POST -H 'X-Title: games reaper' -H 'X-Tags: zzz' --data-binary @"$d/b2000" "$FRONT$reaper"

read -r gatus_url gatus_topic < <(python3 - "$gatusConfig" <<'PY'
import sys, yaml
ntfy = (yaml.safe_load(open(sys.argv[1])).get("alerting") or {}).get("ntfy") or {}
print(ntfy.get("url", "-"), ntfy.get("topic", "-"))
PY
)
gatus=$(door_of "$gatus_url" "Gatus (control/watchpi/gatus/config.yaml, alerting.ntfy.url)")
[ "$gatus" = / ] || fail "Gatus's address is $gatus and not the root: this script sends its alert as ntfy's JSON to the root, and no longer knows how Gatus publishes"
case " $doors " in *" /$gatus_topic "*) ;; *) fail "Gatus's alerts go to the topic '$gatus_topic', which is no page door ($doors)" ;; esac
alert=$(python3 -c 'import json, sys; print(json.dumps({"topic": sys.argv[1], "title": "Gatus: services/x", "message": "a" * 2000, "tags": ["rotating_light"], "priority": 4}))' "$gatus_topic")
expect 200 "2000 2000 2000" "$gatus_topic" "Gatus: ntfy's JSON of ${#alert} bytes to the root, for $gatus_topic" -H 'Content-Type: application/json' --data-binary "$alert" "$FRONT/"

stranger_url=$(printf '%s' "$strangerStart" | grep -o -E -- '--ntfy [^ ]+' | sed 's/^--ntfy //' | sort -u)
[ "$(printf '%s\n' "$stranger_url" | grep -c .)" = 1 ] || fail "msa2's stranger check names not exactly one ntfy address: '$stranger_url'"
stranger=$(door_of "$stranger_url" "msa2's stranger check (hosts/msa2/omada-stats.nix, lan-stranger's --ntfy)")
before=$(held "${stranger#/}") || fail "ntfy could not be asked what it holds for ${stranger#/}"
expect 200 "${before:+$before }2000" "${stranger#/}" "msa2's stranger check: text with a title to $stranger" -X POST -H 'X-Title: Stranger on 31 (SmartWiFi)' -H 'X-Priority: 4' -H 'X-Tags: warning' --data-binary @"$d/b2000" "$FRONT$stranger"

gear_url=$(printf '%s' "$doorsStart" | grep -o -E -- '--ntfy [^ ]+' | sed 's/^--ntfy //' | sort -u)
[ "$(printf '%s\n' "$gear_url" | grep -c .)" = 1 ] || fail "msa2's doors watch names not exactly one ntfy address: '$gear_url'"
gear=$(door_of "$gear_url" "msa2's doors watch (hosts/msa2/lan-gear-doors.nix, lan-gear-doors' --ntfy)")
before=$(held "${gear#/}") || fail "ntfy could not be asked what it holds for ${gear#/}"
expect 200 "${before:+$before }2000" "${gear#/}" "msa2's doors watch: text with a title to $gear" -X POST -H 'X-Title: Network gear: a door answers' -H 'X-Priority: 4' -H 'X-Tags: warning' --data-binary @"$d/b2000" "$FRONT$gear"

# ---- 4: no way round by a spelling, and the root is no door for an event -------------------------------
say
say "== 4. no spelling of a page door puts a page on a poke topic"
t=round
expect 413 '' $t "dot-dot from a page door" --path-as-is --data-binary @"$d/b2000" "$FRONT/manamesh-alerts/../$t"
expect 413 '' $t "the same, the slashes encoded" --data-binary @"$d/b2000" "$FRONT/manamesh-alerts%2F..%2F$t"
expect 413 '' $t "the same, the dots encoded" --path-as-is --data-binary @"$d/b2000" "$FRONT/manamesh-alerts/%2e%2e/$t"
expect 413 '' $t "a page door's name as a prefix" --data-binary @"$d/b2000" "$FRONT/manamesh-alerts-$t"
expect 413 '' $t "a page door with a slash behind it" --data-binary @"$d/b2000" "$FRONT/manamesh-alerts/"
expect 413 '' $t "two topics in one address" --data-binary @"$d/b2000" "$FRONT/manamesh-alerts,$t"
expect 400 '' $t "a GitLab-like event of ${#EVENT} bytes to the root: no topic in it" -H 'Content-Type: application/json' --data-binary "$EVENT" "$FRONT/"

say
say "== what the rule does not stop"
big=$(python3 -c 'import json; print(json.dumps({"topic": "not-stopped", "message": "a" * 2000}))')
seen not-stopped "ntfy's own JSON at the root naming a poke topic, ${#big} bytes" -H 'Content-Type: application/json' --data-binary "$big" "$FRONT/"
seen not-stopped "a message of 300 bytes carried in the address" "$FRONT/not-stopped/publish?message=$(bytes 300)"
seen not-stopped "a message of 300 bytes carried in a header" -X POST -H "X-Message: $(bytes 300)" "$FRONT/not-stopped"
held_rule=$n

# ---- 5: the contrasts --------------------------------------------------------------------------------
say
say "== 5a. the contrast: the cap taken out — the 2000 bytes must land"
up cap-out cap-out
expect 200 2000 manamesh-ci-poke "no cap: 2000 bytes on a poke topic" --data-binary @"$d/b2000" "$FRONT/manamesh-ci-poke"
expect 200 "2000 ${#EVENT}" manamesh-ci-poke "no cap: a GitLab-like event of ${#EVENT} bytes on a poke topic" -H 'Content-Type: application/json' --data-binary "$EVENT" "$FRONT/manamesh-ci-poke"

say
say "== 5b. the contrast: the poke door's request buffering taken out — a piece of a dripped body must be kept"
up buffering-out buffering-out
expect 413 100 shapes "no buffering: 2000 bytes without a length, in drips — the first hundred are kept" --http1.1 -T - "$FRONT/shapes" < <(drips)
expect 413 9 shapes-2 "no buffering: 2000 bytes without a length, one piece — ntfy keeps its word for an empty body" --http2-prior-knowledge -T - "$FRONT/shapes-2" < "$d/b2000"
down

say
say "door-test: GREEN — $("${NGINX[@]}" -v 2>&1 | sed 's/^nginx version: //') from the nginx image in front of $("$ntfy" --version 2>&1 | sed -n 1p) from the ntfy image: a poke topic takes $cap bytes and no more, by every way a body is sent ($held_rule publishes read back from ntfy), each of the six publishers of pages has a door that takes its page, and both contrasts opened their hole"
