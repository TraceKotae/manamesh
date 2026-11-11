#!/usr/bin/env bash
# tools/netbird-token.sh — NetBird's API token gets a new value, and the old one is refused.
#
# The token is the one in secrets/netbird-token.yaml: service user `terraform`, Admin role, at
# most 365 days (NetBird's limit). Two boxes read it — forgebee, the applier since 2026-11-11, and
# watchpi, for Gatus's mesh rows until Gatus moves — and the work happens on watchpi, over ssh, with
# watchpi's own age key, which is a recipient of the file. So a new value is only ever in that
# box's memory and in the file: never on a station, in a clipboard (what is copied on NixMain lands
# on its plain disk, cliphist) or in an agent's transcript. When watchpi retires, BOX below becomes
# forgebee, which holds the same checkout, key path and tools ([[watchtower-on-beelink]]).
#
#   list                 the service user's tokens: id, name, dates. No values.
#   mint                 the current token makes its successor, which is tried and then written
#                        into secrets/netbird-token.yaml in this checkout. Nothing is revoked.
#   retire TOKEN_ID REV  delete the old token, then read back that the value at REV (a commit
#                        that holds it) is refused and the current one still works.
#   --self-test          every ending, against a stand-in API, with throwaway keys
#
# The order is the rule: new value, every reader on it, `list` showing the old token's last use
# frozen, and only then `retire`. The procedure is "The API token" in netbird/README.md.
#
# A value stays in shell variables here: it reaches curl through a file descriptor, sops and jq
# through a pipe, and bash's own `printf` and `[` start no process, so no process's arguments or
# environment ever hold it. The only ciphertext printed is `mint`'s stdout, and that is the file.
set -euo pipefail

self=netbird-token.sh
BOX=daniel@watchpi
FILE=secrets/netbird-token.yaml
NAME='["TF_VAR_netbird_token"]'
SHAPE='^nbp_[A-Za-z0-9]{36}$'
DAYS=365
API=${NETBIRD_TOKEN_API:-https://api.netbird.io/api}
REPO=${NETBIRD_TOKEN_REPO:-/var/lib/manamesh/repo}
AGE_KEY=${NETBIRD_TOKEN_AGE_KEY:-/var/lib/manamesh/age.key}
WORK_ROOT=${NETBIRD_TOKEN_TMP:-/run}
WAIT=${NETBIRD_TOKEN_WAIT:-3}

usage() {
  cat >&2 <<EOF
usage: $self list
       $self mint
       $self retire TOKEN_ID REV
       $self --self-test
EOF
  exit 2
}

say() { printf '%s\n' "$*" >&2; }
die() {
  say "$self: $*"
  exit 1
}

# ------------------------------------------------------------------ the half that runs on the box

api() { # TOKEN METHOD PATH [JSON]: sets $code and $body. An unreachable API is code 000.
  local token=$1 method=$2 path=$3 data=${4-} out extra=()
  [ -z "$data" ] || extra=(-H 'Content-Type: application/json' --data-binary "$data")
  code=000 body=
  out=$(curl -sS --max-time 60 -X "$method" -H @<(printf 'Authorization: Token %s\n' "$token") \
    -H 'Accept: application/json' ${extra[@]+"${extra[@]}"} -w '\n%{http_code}' "$API$path" 2>/dev/null) || return 0
  code=${out##*$'\n'} body=${out%$'\n'*}
}

value_of() { sops decrypt --extract "$NAME" "$1" 2>/dev/null; }

write_value() { # VALUE FILE. sops wants a JSON string here: a raw value is refused, file untouched
  printf '%s' "$1" | jq -Rs . | sops set --value-stdin "$2" "$NAME" >/dev/null 2>&1
}

# who can open the file, and the data key they open it with: a write of one value leaves this alone
stanzas() { sed -n '/^    age:/,/^    lastmodified:/p' "$1" | grep -v '^    lastmodified:'; }

find_service_user() { # TOKEN: sets $svc to the service user this token belongs to
  api "$1" GET /users
  [ "$code" = 200 ] || die "NetBird did not answer /users with this token: http $code"
  svc=$(printf '%s' "$body" | jq -r '[.[] | select(.is_current and .is_service_user) | .id] | if length == 1 then .[0] else empty end') \
    || die "NetBird's answer to /users was not the list this tool reads"
  [ -n "$svc" ] || die "this token does not belong to exactly one service user"
}

read_tokens() { # TOKEN: sets $tokens, oldest first, the fields a list may show and no others
  api "$1" GET "/users/$svc/tokens"
  [ "$code" = 200 ] || die "NetBird did not list the tokens: http $code"
  tokens=$(printf '%s' "$body" | jq -c '[.[] | {id, name, created_at, expiration_date, last_used}] | sort_by(.created_at)') \
    || die "NetBird's answer to the token list was not the list this tool reads"
}

show_tokens() {
  printf '%s' "$tokens" | jq -r '.[] | "\(.id)  \(.name)  created \(.created_at[0:19])  expires \(.expiration_date[0:10])  last used \((.last_used // "never")[0:19])"' >&2
}

# NetBird's two ways of saying no: 401 to a value it cannot parse, 404 `invalid token: pat: … not
# found` to one it once issued (measured 2026-10-30). Any other 404 may be a moved path, and a
# probe that did not reach the check says nothing about the token.
refused() {
  [ "$code" != 401 ] || return 0
  [ "$code" = 404 ] && printf '%s' "$body" | jq -e '(.message // "") | startswith("invalid token")' >/dev/null 2>&1
}

make_work() {
  work=$(mktemp -d -p "$WORK_ROOT" netbird-token.XXXXXX)
  trap 'rm -rf "$work"' EXIT
}

box_list() {
  local token
  token=$(value_of "$REPO/$FILE") || die "this box could not open $FILE"
  find_service_user "$token"
  read_tokens "$token"
  show_tokens
}

box_mint() { # SHA256 of the file on the branch, so the new file is that one with one value changed
  local want=$1 base=$REPO/$FILE current new id expires before try
  [ "$(sha256sum "$base" | cut -d' ' -f1)" = "$want" ] \
    || die "this box's $FILE is not the one on your branch: is a landing on its way? Nothing made."
  current=$(value_of "$base") || die "this box could not open $FILE. Nothing made."
  [[ $current =~ $SHAPE ]] || die "the current token has an unexpected shape, so a check of a new one cannot be trusted. Nothing made."
  find_service_user "$current"
  read_tokens "$current"
  [ "$(printf '%s' "$tokens" | jq length)" = 1 ] \
    || die "$(printf '%s' "$tokens" | jq length) tokens exist, and mint leaves one old and one new: retire first. Nothing made."

  # The write is fired on a copy with the value the file already holds, before there is
  # anything to clean up.
  make_work
  before=$(stanzas "$base") || true
  [ -n "$before" ] || die "no recipients found in $FILE: its layout is not the one this tool reads. Nothing made."
  cp "$base" "$work/try.yaml"
  write_value "$current" "$work/try.yaml" || die "writing to a copy of $FILE failed. Nothing made."
  [ "$(value_of "$work/try.yaml")" = "$current" ] || die "a copy of $FILE did not read back. Nothing made."
  [ "$(stanzas "$work/try.yaml")" = "$before" ] || die "writing a value changed who can open the file. Nothing made."

  api "$current" POST "/users/$svc/tokens" "$(jq -nc --arg n "terraform-$(date -u +%F)" --argjson d "$DAYS" '{name: $n, expires_in: $d}')"
  [ "$code" = 200 ] || die "NetBird answered http $code to the mint. Read \`list\` before trying again; the dashboard is the other way (netbird/README.md)."
  # An answer this cannot read is the same as one naming no token, and says what to do next.
  new=$(printf '%s' "$body" | jq -r '.plain_token // empty' 2>/dev/null) || new=
  id=$(printf '%s' "$body" | jq -r '.personal_access_token.id // empty' 2>/dev/null) || id=
  expires=$(printf '%s' "$body" | jq -r '.personal_access_token.expiration_date // empty' 2>/dev/null) || expires=
  body=
  [ -n "$id" ] || die "NetBird's answer named no token id. Read \`list\`: a token may have been made."
  abandon() {
    api "$current" DELETE "/users/$svc/tokens/$id"
    die "$1. The new token was deleted again: http $code. The file is untouched."
  }

  [[ $new =~ $SHAPE ]] || abandon "the new token has an unexpected shape"
  for try in 1 2 3 4 5; do
    api "$new" GET /users
    [ "$code" != 200 ] || break
    sleep "$WAIT"
  done
  [ "$code" = 200 ] || abandon "the new token was refused on $try tries: http $code"
  [ "$(printf '%s' "$body" | jq -r '[.[] | select(.is_current and .is_service_user) | .id] | .[0] // empty' 2>/dev/null)" = "$svc" ] \
    || abandon "the new token does not belong to the service user that made it"

  cp "$base" "$work/new.yaml"
  write_value "$new" "$work/new.yaml" || abandon "writing the new value failed"
  [ "$(value_of "$work/new.yaml")" = "$new" ] || abandon "the file did not read back the new value"
  [ "$(stanzas "$work/new.yaml")" = "$before" ] || abandon "writing the new value changed who can open the file"
  say "made $id, expires ${expires:0:10}: accepted by NetBird, written, read back with this box's key, recipients and data key unchanged"
  cat "$work/new.yaml"
}

box_retire() { # TOKEN_ID REV
  local id=$1 rev=$2 current old try
  current=$(value_of "$REPO/$FILE") || die "this box could not open $FILE"
  make_work
  git -C "$REPO" show "$rev:$FILE" >"$work/old.yaml" 2>/dev/null || die "$rev: no $FILE at that commit on this box"
  old=$(value_of "$work/old.yaml") || die "this box could not open $FILE at $rev"
  [ "$old" != "$current" ] || die "$rev holds the value this box uses now: has the new token landed here? Nothing deleted."
  find_service_user "$current"
  read_tokens "$current"
  show_tokens
  if printf '%s' "$tokens" | jq -e --arg id "$id" 'any(.[]; .id == $id)' >/dev/null; then
    [ "$(printf '%s' "$tokens" | jq -r 'last.id')" != "$id" ] || die "$id is the newest token, the one in use. Nothing deleted."
    api "$old" GET /users
    say "the old value, before the delete: http $code"
    [ "$code" = 200 ] || die "the old value should still be accepted here: http $code, so a refusal later would prove nothing. Nothing deleted."
    api "$current" DELETE "/users/$svc/tokens/$id"
    [ "${code:0:1}" = 2 ] || die "NetBird answered http $code to the delete"
    say "deleted $id: http $code"
  else
    say "$id is not on the list: already gone"
  fi
  for try in 1 2 3 4 5; do
    api "$old" GET /users
    if refused; then break; fi
    sleep "$WAIT"
  done
  refused || die "NOT REFUSED: the old value answers http $code on $try tries"
  say "the old value, after the delete: http $code"
  api "$current" GET /users
  [ "$code" = 200 ] || die "the current value answers http $code. Make another on the dashboard (netbird/README.md)."
  say "the current value: http $code"
  read_tokens "$current"
  show_tokens
  say "OK: the old value is refused and the current one works"
}

on_box() { # SUBCOMMAND [ARG]…
  [ $# -ge 1 ] || usage
  export SOPS_AGE_KEY_FILE=$AGE_KEY
  # sudo's PATH has what the box's system holds; sops is only on manamesh-tofu's (netbird/README.md)
  PATH=$PATH:/run/current-system/sw/bin
  if ! command -v sops >/dev/null; then
    # shellcheck disable=SC2016 # the wrapper's own line holds a literal $PATH
    PATH=$(sed -n 's/^export PATH="\(.*\):\$PATH"$/\1/p' "$(readlink -f "$(command -v manamesh-tofu)")"):$PATH
  fi
  command -v sops >/dev/null || die "no sops on this box, nor on manamesh-tofu's PATH"
  case "$1" in
    list) box_list ;;
    mint)
      [ $# -eq 2 ] || usage
      box_mint "$2"
      ;;
    retire)
      [ $# -eq 3 ] || usage
      box_retire "$2" "$3"
      ;;
    *) usage ;;
  esac
}

# ------------------------------------------------------------------ the half that runs on a station

remote() { ssh -o BatchMode=yes -o ConnectTimeout=15 "$BOX" "sudo -n bash -s -- --on-box $*" <"$me"; }

station_mint() {
  local want
  git rev-parse --verify --quiet "HEAD:$FILE" >/dev/null || die "run this from the root of a manamesh checkout"
  git diff --quiet HEAD -- "$FILE" || die "$FILE already differs from HEAD: commit or discard that first. Nothing made."
  want=$(git show "HEAD:$FILE" | sha256sum | cut -d' ' -f1)
  incoming=$(mktemp "$FILE.XXXXXX")
  trap 'rm -f "$incoming"' EXIT
  chmod --reference="$FILE" "$incoming"
  remote mint "$want" >"$incoming" || die "$FILE is untouched"
  if ! grep -q '^TF_VAR_netbird_token: ENC\[' "$incoming" || ! grep -q '^sops:' "$incoming"; then
    die "what came back is not a sops file holding the token, and $FILE is untouched. Read \`list\`: a token may have been made."
  fi
  mv "$incoming" "$FILE"
  say "$FILE now holds the new value. Next: tools/sops-recipients.py, commit, land (netbird/README.md)."
}

# ------------------------------------------------------------------ every ending, once

self_test() {
  local fails=0 keys repo state bin sad rc base oldv newv oldrev ciphertext
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  keys=$tmp/keys repo=$tmp/repo state=$tmp/state bin=$tmp/bin sad=$tmp/sad
  mkdir -p "$keys" "$repo/secrets" "$state" "$bin" "$sad"
  oldv=nbp_oldoldoldoldoldoldoldoldoldoldoldold
  newv=nbp_CANARYcanaryCANARYcanaryCANARYcanary

  expect() {
    if [ "$2" != "$3" ]; then
      fails=$((fails + 1))
      printf 'FAIL  %s\n      got:  %s\n      want: %s\n' "$1" "$2" "$3"
    fi
  }
  has() { if grep -qF -- "$2" "$1"; then echo yes; else echo no; fi; }
  count() { jq length "$state/tokens.json"; }
  posts() { grep -c -- '-X POST' "$state/argv.log" || true; }
  mode() { printf '%s' "$1" >"$state/mode"; }
  box() { # the box's half, against the stand-in: stdout to out, stderr to err, exit to $rc
    rc=0
    NETBIRD_TOKEN_API=http://stand-in/api NETBIRD_TOKEN_REPO=$repo NETBIRD_TOKEN_AGE_KEY=$keys/box.key \
      NETBIRD_TOKEN_TMP=$tmp NETBIRD_TOKEN_WAIT=0 PATH=${EXTRA_PATH:-}$bin:$PATH \
      bash "$me" --on-box "$@" >"$tmp/out" 2>"$tmp/err" || rc=$?
  }

  age-keygen -o "$keys/box.key" 2>/dev/null
  age-keygen -o "$keys/human.key" 2>/dev/null
  printf 'TF_VAR_netbird_token: %s\n' "$oldv" >"$tmp/plain.yaml"
  (cd "$tmp" && SOPS_AGE_KEY_FILE=/dev/null sops encrypt \
    --age "$(age-keygen -y "$keys/box.key"),$(age-keygen -y "$keys/human.key")" plain.yaml >"$repo/$FILE")
  rm "$tmp/plain.yaml"
  git -C "$repo" init -q
  git -C "$repo" add .
  git -C "$repo" -c user.name=t -c user.email=t@t commit -qm old
  oldrev=$(git -C "$repo" rev-parse HEAD)
  base=$(sha256sum "$repo/$FILE" | cut -d' ' -f1)

  # The stand-in API: its state is one JSON file, and it logs every argument it is given. The
  # logging jq and sops below do the same, so "no value in a process's arguments" is read back.
  printf '[{"id":"old1","name":"first","created_at":"2026-06-06T00:00:00Z","expiration_date":"2027-06-06T00:00:00Z","last_used":"2026-10-30T00:00:00Z","value":"%s"}]\n' "$oldv" >"$state/tokens.json"
  cat >"$bin/curl" <<'FAKE'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$FAKE_STATE/argv.log"
method=GET token='' url='' data=''
while [ $# -gt 0 ]; do
  case "$1" in
    -X) method=$2; shift 2 ;;
    -H) case "$2" in @*) token=$(sed -n 's/^Authorization: Token //p' "${2#@}") ;; esac; shift 2 ;;
    --data-binary) data=$2; shift 2 ;;
    -w | --max-time) shift 2 ;;
    -*) shift ;;
    *) url=$1; shift ;;
  esac
done
mode=$(cat "$FAKE_STATE/mode")
[ "$mode" != down ] || exit 7
db=$FAKE_STATE/tokens.json
reply() { printf '%s\n%s' "$2" "$1"; exit 0; }
if ! "$FAKE_JQ" -e --arg v "$token" 'any(.[]; .value == $v and (.dead | not))' "$db" >/dev/null; then
  case "$mode" in
    plain_404) reply 404 '{"code":404,"message":"no such path"}' ;;
    refused_401) reply 401 '{"code":401,"message":"token invalid"}' ;;
    *) reply 404 '{"code":404,"message":"invalid token: pat: its-hash not found"}' ;;
  esac
fi
path=${url#*/api}
case "$method$path" in
  GET/users) [ "$mode" != garbled_users ] || reply 200 'not json'; reply 200 '[{"id":"svc","is_current":true,"is_service_user":true},{"id":"human","is_current":false,"is_service_user":false}]' ;;
  GET/users/svc/tokens) reply 200 "$("$FAKE_JQ" -c 'map(del(.value, .dead))' "$db")" ;;
  POST/users/svc/tokens)
    [ "$mode" != refuse_post ] || reply 403 '{"code":403}'
    [ "$mode" != garbled_post ] || reply 200 'not json'
    value=$FAKE_NEW dead=false
    [ "$mode" != bad_shape ] || value=short
    [ "$mode" != new_refused ] || dead=true
    "$FAKE_JQ" --arg v "$value" --argjson d "$dead" '. + [{id: "new1", name: "made", created_at: "2026-10-30T00:00:00Z", expiration_date: "2027-10-30T00:00:00Z", last_used: null, value: $v, dead: $d}]' "$db" >"$db.next"
    mv "$db.next" "$db"
    reply 200 "$("$FAKE_JQ" -nc --arg v "$value" '{plain_token: $v, personal_access_token: {id: "new1", expiration_date: "2027-10-30T00:00:00Z"}}')" ;;
  DELETE/users/svc/tokens/*)
    [ "$mode" = no_delete ] && reply 200 '{}'
    "$FAKE_JQ" --arg id "${path##*/}" 'map(select(.id != $id))' "$db" >"$db.next"
    mv "$db.next" "$db"
    reply 200 '{}' ;;
  *) reply 404 '{"code":404}' ;;
esac
FAKE
  local real
  for real in jq sops; do
    # shellcheck disable=SC2016 # written out for the stand-in to expand
    printf '#!/usr/bin/env bash\nprintf "%%s\\n" "$*" >>"$FAKE_STATE/argv.log"\nexec %s "$@"\n' "$(command -v "$real")" >"$bin/$real"
  done
  chmod +x "$bin"/*
  export FAKE_STATE=$state FAKE_NEW=$newv FAKE_JQ
  FAKE_JQ=$(command -v jq)
  : >"$state/argv.log"

  rc=0
  bash "$me" nonsense >/dev/null 2>&1 || rc=$?
  expect "an unknown subcommand is refused with usage" "$rc" 2
  rc=0
  bash "$me" retire 'a b' deadbeef >/dev/null 2>&1 || rc=$?
  expect "a token id that is not one is refused with usage" "$rc" 2
  rc=0
  bash "$me" retire old1 'main; true' >/dev/null 2>&1 || rc=$?
  expect "a revision that is not hex is refused with usage" "$rc" 2

  mode normal
  box list
  expect "list exits 0" "$rc" 0
  expect "list names the token" "$(has "$tmp/err" old1)" yes
  expect "list shows no value" "$(has "$tmp/err" "$oldv")" no

  mode down
  box list
  expect "an unreachable API is a failure" "$rc" 1
  expect "an unreachable API says so" "$(has "$tmp/err" 'http 000')" yes

  mode normal
  box mint 0000
  expect "a different base file refuses the mint" "$rc" 1
  expect "and nothing was made" "$(posts)" 0
  expect "and nothing came out" "$(wc -c <"$tmp/out")" 0

  mode refuse_post
  box mint "$base"
  expect "a refused mint fails" "$rc" 1
  expect "and points at the other way" "$(has "$tmp/err" dashboard)" yes
  expect "and leaves one token" "$(count)" 1
  expect "and nothing came out" "$(wc -c <"$tmp/out")" 0

  mode garbled_users
  box list
  expect "an answer to /users that is not JSON is a named failure" "$rc" 1
  expect "and names it" "$(has "$tmp/err" 'not the list this tool reads')" yes

  mode garbled_post
  box mint "$base"
  expect "a mint answered with something unreadable fails" "$rc" 1
  expect "and says to read the list, a token may exist" "$(has "$tmp/err" 'named no token id')" yes
  expect "and nothing came out" "$(wc -c <"$tmp/out")" 0

  mode new_refused
  box mint "$base"
  expect "a new token NetBird refuses fails the mint" "$rc" 1
  expect "and is deleted again" "$(count)" 1
  expect "and says so" "$(has "$tmp/err" 'deleted again')" yes
  expect "and nothing came out" "$(wc -c <"$tmp/out")" 0

  mode bad_shape
  box mint "$base"
  expect "a new token of the wrong shape fails the mint" "$rc" 1
  expect "and is deleted again" "$(count)" 1

  # A write that does nothing: the rehearsal cannot tell, the real value's read-back can.
  # shellcheck disable=SC2016
  printf '#!/usr/bin/env bash\ncase "$1" in set) cat >/dev/null; exit 0 ;; esac\nexec "%s" "$@"\n' "$bin/sops" >"$sad/sops"
  chmod +x "$sad/sops"
  mode normal
  EXTRA_PATH=$sad: box mint "$base"
  expect "a write that did not take fails the mint" "$rc" 1
  expect "and the read-back names it" "$(has "$tmp/err" 'did not read back')" yes
  expect "and the token is deleted again" "$(count)" 1
  expect "and nothing came out" "$(wc -c <"$tmp/out")" 0

  # A write that changes who can open the file is caught in the rehearsal, before the mint.
  # shellcheck disable=SC2016
  printf '#!/usr/bin/env bash\n"%s" "$@" || exit\ncase "$1" in set) sed -i "s/recipient: age1/recipient: age2/" "$3" ;; esac\n' "$bin/sops" >"$sad/sops"
  : >"$state/argv.log"
  EXTRA_PATH=$sad: box mint "$base"
  expect "a write that changes the recipients fails before anything is made" "$rc" 1
  expect "and nothing was made" "$(posts)" 0
  rm "$sad/sops"

  : >"$state/argv.log"
  box mint "$base"
  expect "the mint exits 0" "$rc" 0
  ciphertext=$tmp/minted.yaml
  cp "$tmp/out" "$ciphertext"
  expect "its stdout opens with the box's key, to the new value" "$(SOPS_AGE_KEY_FILE=$keys/box.key sops decrypt --extract "$NAME" "$ciphertext")" "$newv"
  expect "and with the other recipient's" "$(SOPS_AGE_KEY_FILE=$keys/human.key sops decrypt --extract "$NAME" "$ciphertext")" "$newv"
  expect "the recipients and data key are the base file's" "$(stanzas "$ciphertext")" "$(stanzas "$repo/$FILE")"
  expect "no value on stderr" "$(has "$tmp/err" "$newv")" no
  expect "no value in stdout's plain text" "$(has "$tmp/out" "$newv")" no
  expect "the new value in no process's arguments" "$(has "$state/argv.log" "$newv")" no
  expect "the old value in no process's arguments" "$(has "$state/argv.log" "$oldv")" no
  expect "the box's checkout is left alone" "$(git -C "$repo" status --porcelain)" ""
  expect "two tokens now" "$(count)" 2
  expect "no work directory is left behind" "$(find "$tmp" -maxdepth 1 -name 'netbird-token.*' | wc -l)" 0

  box mint "$base"
  expect "a second mint is refused while two tokens exist" "$rc" 1
  expect "and two tokens stay" "$(count)" 2

  # The landing, as the box sees it.
  cp "$ciphertext" "$repo/$FILE"
  git -C "$repo" add .
  git -C "$repo" -c user.name=t -c user.email=t@t commit -qm new

  box retire new1 "$oldrev"
  expect "the newest token cannot be retired" "$rc" 1
  expect "and two tokens stay" "$(count)" 2
  box retire old1 "$(git -C "$repo" rev-parse HEAD)"
  expect "a revision holding the current value is refused" "$rc" 1
  expect "and two tokens stay" "$(count)" 2
  box retire old1 0000000
  expect "a revision the box lacks is refused" "$rc" 1
  mode down
  box retire old1 "$oldrev"
  expect "an unreachable API deletes nothing" "$rc" 1
  mode no_delete
  box retire old1 "$oldrev"
  expect "a delete that did not take is a failure" "$rc" 1
  expect "and says the old value is not refused" "$(has "$tmp/err" 'NOT REFUSED')" yes

  mode normal
  : >"$state/argv.log"
  box retire old1 "$oldrev"
  expect "the retire exits 0" "$rc" 0
  expect "one token is left" "$(count)" 1
  expect "the old value is read back refused" "$(has "$tmp/err" 'after the delete: http 404')" yes
  expect "the probe had seen it accepted" "$(has "$tmp/err" 'before the delete: http 200')" yes
  expect "no value on stderr" "$(has "$tmp/err" "$newv")" no
  expect "no value in any process's arguments" "$(has "$state/argv.log" "$newv")$(has "$state/argv.log" "$oldv")" nono

  box retire old1 "$oldrev"
  expect "a second retire finds it gone, and still reads the refusal" "$rc" 0
  expect "and says so" "$(has "$tmp/err" 'already gone')" yes

  mode refused_401
  box retire old1 "$oldrev"
  expect "a 401 is a refusal too" "$rc" 0
  mode plain_404
  box retire old1 "$oldrev"
  expect "a 404 that does not name the token is no refusal" "$rc" 1
  expect "and says so" "$(has "$tmp/err" 'NOT REFUSED')" yes
  mode normal

  # The station's half: a failed or foreign answer never reaches the file.
  local st=$tmp/station fake=$tmp/fake
  mkdir -p "$st/secrets" "$fake"
  git -C "$repo" show "$oldrev:$FILE" >"$st/$FILE"
  git -C "$st" init -q
  git -C "$st" add .
  git -C "$st" -c user.name=t -c user.email=t@t commit -qm base
  station() {
    rc=0
    (cd "$st" && PATH=$fake:$PATH bash "$me" mint) >"$tmp/out" 2>"$tmp/err" || rc=$?
  }
  printf '#!/bin/sh\ncat >/dev/null\nexit 1\n' >"$fake/ssh"
  chmod +x "$fake/ssh"
  station
  expect "a box that fails leaves the file alone" "$rc$(git -C "$st" status --porcelain)" 1
  printf '#!/bin/sh\ncat >/dev/null\necho nonsense\n' >"$fake/ssh"
  station
  expect "an answer that is not the file leaves the file alone" "$rc$(git -C "$st" status --porcelain)" 1
  printf '#!/bin/sh\ncat >/dev/null\ncat "%s"\n' "$ciphertext" >"$fake/ssh"
  station
  expect "a good answer is written" "$rc$(cmp -s "$ciphertext" "$st/$FILE" && echo same)" 0same
  station
  expect "a second mint is refused while the file differs from HEAD" "$rc" 1
  expect "no temporary file is left" "$(find "$st/secrets" -type f | wc -l)" 1

  if [ "$fails" -gt 0 ]; then
    echo "netbird-token self-test: FAILED $fails"
    exit 1
  fi
  echo "netbird-token self-test: OK — the mint, the retire and each refusal fired once against a stand-in API, and no value reached an argument or an output"
}

# ------------------------------------------------------------------ arguments, before anything is read

me=$(cd "$(dirname "${BASH_SOURCE[0]:-.}")" 2>/dev/null && pwd)/$(basename "${BASH_SOURCE[0]:-netbird-token.sh}")
is_id() { [[ ${1-} =~ ^[A-Za-z0-9]+$ ]]; }
is_rev() { [[ ${1-} =~ ^[0-9a-f]{7,40}$ ]]; }

main() {
  [ $# -ge 1 ] || usage
  case "$1" in
    --on-box)
      shift
      on_box "$@"
      ;;
    --self-test)
      [ $# -eq 1 ] || usage
      self_test
      ;;
    list)
      [ $# -eq 1 ] || usage
      remote list
      ;;
    mint)
      [ $# -eq 1 ] || usage
      station_mint
      ;;
    retire)
      if [ $# -ne 3 ] || ! is_id "$2" || ! is_rev "$3"; then usage; fi
      remote retire "$2" "$3"
      ;;
    *) usage ;;
  esac
}

main "$@"
exit
