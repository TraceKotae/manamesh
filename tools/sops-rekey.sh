#!/usr/bin/env bash
# tools/sops-rekey.sh — a key leaves: every sops file that lists it gets a new data key.
#
# A sops file's values are encrypted with one data key, and that data key is stored in the
# file once per recipient. `sops updatekeys` only changes who holds a copy of the SAME data
# key — so a key that leaves (lost, exposed, retired) still opens every value through any
# older version of the file, and through the new one too if its holder kept the data key.
# `sops rotate` makes a new data key and re-encrypts every value (measured 2026-10-01 on
# sops 3.13.3: after updatekeys the data key and all ciphertext were unchanged). This runs
# that rotate over every tracked sops file that lists a leaving key, one decrypt each —
# one YubiKey touch — and refuses any result that is not exactly what was asked for.
#
#   --replace OLD=NEW   OLD leaves and NEW takes its place, in every file that lists OLD
#   --rm KEY            KEY leaves, in every file that lists it
#   --list              say what would be done, decrypt nothing
#   --self-test         the whole pass on a seeded repo with throwaway keys
#
# Run it from inside the repo whose files are re-keyed, with that repo's `.sops.yaml`
# already saying the new recipients — the rotate itself never reads `.sops.yaml`, so the
# recipient check afterwards is what compares the two (tools/sops-recipients.py here).
#
# What it will not do: write over a file before the new version has been checked (the
# recipients are exactly the old ones minus what leaves plus what replaces it, no value
# kept its old ciphertext, no value appeared or vanished); re-key a file twice (a second
# rotate with the same flags lists the new key twice, and the recipient check, which
# compares sets, does not see it); or call a repo finished while a file it cannot read
# still lists a leaving key. A rotate protects what is written from now on — an exposed
# key still opens every earlier version in the history, so exposed values get new values.
set -euo pipefail

self=${0##*/}
pairs=()
drops=()
adds=()
rms=()
pending=()
unreadable=()
SELFTEST_TMP=""

usage() {
  cat >&2 <<EOF
usage: $self [--list] [--replace OLD=NEW]… [--rm KEY]…     (at least one --replace or --rm)
       $self --self-test
OLD, NEW and KEY are age recipients (age1…), as .sops.yaml spells them.
EOF
  exit 2
}

is_recipient() {
  [[ $1 =~ ^age1[a-z0-9]+$ ]]
}

# The age recipients a sops YAML file lists, one per line, in file order.
recipients_of() {
  sed -n 's/^[[:space:]]*\(- \)\{0,1\}recipient:[[:space:]]*\(age1[a-z0-9]*\)[[:space:]]*$/\2/p' "$1"
}

enc_strings() {
  grep -o 'ENC\[[^]]*\]' "$1" | sort -u
}

is_sops_yaml() {
  grep -q '^sops:' "$1" && grep -q 'ENC\[AES256_GCM' "$1"
}

lists_leaving_key() {
  local pair key
  for pair in ${pairs[@]+"${pairs[@]}"}; do
    grep -q -F "${pair%%=*}" "$1" && return 0
  done
  for key in ${drops[@]+"${drops[@]}"}; do
    grep -q -F "$key" "$1" && return 0
  done
  return 1
}

# What this file needs: fills `adds` and `rms`, and succeeds when a key has to leave it.
plan_for() {
  local have pair old new key
  have=$(recipients_of "$1")
  adds=()
  rms=()
  for pair in ${pairs[@]+"${pairs[@]}"}; do
    old=${pair%%=*}
    new=${pair#*=}
    if grep -q -x -F "$old" <<<"$have"; then
      rms+=("$old")
      grep -q -x -F "$new" <<<"$have" || adds+=("$new")
    fi
  done
  for key in ${drops[@]+"${drops[@]}"}; do
    if grep -q -x -F "$key" <<<"$have"; then rms+=("$key"); fi
  done
  [ ${#rms[@]} -gt 0 ]
}

# Every tracked file, read as it is NOW: `pending` lists a leaving key and can be re-keyed;
# `unreadable` is ciphertext that names a leaving key but is not sops YAML — a verdict of
# its own, never a pass.
scan() {
  local f
  pending=()
  unreadable=()
  while IFS= read -r -d '' f; do
    if [ ! -f "$f" ] || [ -L "$f" ]; then continue; fi
    if is_sops_yaml "$f"; then
      if plan_for "$f"; then pending+=("$f"); fi
    elif grep -q 'ENC\[AES256_GCM' "$f" && lists_leaving_key "$f"; then
      unreadable+=("$f")
    fi
  done < <(git ls-files -z)
}

short() {
  printf '%s…%s' "${1:0:10}" "${1: -6}"
}

rekey_one() {
  local f=$1 tmp want got args=()
  plan_for "$f" || return 0
  tmp=$(mktemp "${TMPDIR:-/tmp}/sops-rekey.XXXXXX")
  if [ ${#adds[@]} -gt 0 ]; then args+=(--add-age "$(IFS=, && echo "${adds[*]}")"); fi
  args+=(--rm-age "$(IFS=, && echo "${rms[*]}")")
  if ! sops rotate "${args[@]}" "$f" >"$tmp"; then
    rm -f "$tmp"
    echo "      sops could not re-key it; the file is untouched. (A missed touch reads as \"no key could decrypt\".)"
    return 1
  fi
  want=$({
    recipients_of "$f" | grep -v -x -F -f <(printf '%s\n' "${rms[@]}") || true
    printf '%s\n' ${adds[@]+"${adds[@]}"}
  } | grep . | sort || true)
  got=$(recipients_of "$tmp" | sort) || got=""
  if [ -z "$got" ] || [ "$want" != "$got" ]; then
    rm -f "$tmp"
    echo "      REFUSED: the result does not list exactly the expected recipients; the file is untouched."
    return 1
  fi
  if [ -n "$(comm -12 <(enc_strings "$f") <(enc_strings "$tmp"))" ]; then
    rm -f "$tmp"
    echo "      REFUSED: a value kept its old ciphertext, so the data key is not new; the file is untouched."
    return 1
  fi
  if [ "$(enc_strings "$f" | wc -l)" != "$(enc_strings "$tmp" | wc -l)" ]; then
    rm -f "$tmp"
    echo "      REFUSED: the number of encrypted values changed; the file is untouched."
    return 1
  fi
  install -m "$(stat -c %a "$f")" "$tmp" "$f.rekey-new"
  mv -f "$f.rekey-new" "$f"
  rm -f "$tmp"
  echo "      re-keyed"
}

run_pass() {
  local list_only=$1 f i=0 total done_n=0 stop=0 answer pair key
  cd "$(git rev-parse --show-toplevel)"

  for pair in ${pairs[@]+"${pairs[@]}"}; do
    if command -v age >/dev/null 2>&1 && ! printf 'x' | age -r "${pair#*=}" >/dev/null 2>&1; then
      echo "$self: age does not accept ${pair#*=} as a recipient — check it character by character" >&2
      exit 1
    fi
  done

  scan
  if [ ${#unreadable[@]} -gt 0 ]; then
    echo "$self: ciphertext that names a leaving key but is not sops YAML — this cannot re-key it:" >&2
    printf '  %s\n' "${unreadable[@]}" >&2
    echo "Re-key those by hand first; nothing was touched." >&2
    exit 1
  fi
  total=${#pending[@]}

  if [ "$list_only" = 1 ]; then
    for f in ${pending[@]+"${pending[@]}"}; do
      plan_for "$f" || true
      printf '%s\n' "$f"
      for key in ${rms[@]+"${rms[@]}"}; do printf '    leaves:  %s\n' "$(short "$key")"; done
      for key in ${adds[@]+"${adds[@]}"}; do printf '    arrives: %s\n' "$(short "$key")"; done
    done
    echo "$total file(s) list a key that leaves. Nothing was decrypted."
    return 0
  fi

  echo "$total file(s) list a key that leaves. Each costs one decrypt: one YubiKey touch."
  for f in ${pending[@]+"${pending[@]}"}; do
    i=$((i + 1))
    while :; do
      printf '[%d/%d] %s — touch the YubiKey when it blinks\n' "$i" "$total" "$f"
      if rekey_one "$f"; then
        done_n=$((done_n + 1))
        break
      fi
      if [ ! -t 0 ]; then
        stop=1
        break
      fi
      read -r -p "      [Enter] try again    [s] skip this file    [q] stop here: " answer
      case "$answer" in
        s | S) break ;;
        q | Q)
          stop=1
          break
          ;;
      esac
    done
    [ "$stop" = 0 ] || break
  done

  # The verdict is what the files say now, not what the loop believes it did.
  scan
  echo "Re-keyed $done_n file(s); ${#pending[@]} still list a key that leaves."
  if [ ${#pending[@]} -gt 0 ]; then
    printf '  %s\n' "${pending[@]}"
    echo "Run the same command again: finished files are skipped."
    exit 1
  fi
  echo "No tracked sops file lists a key that leaves."
  if [ -f tools/sops-recipients.py ]; then
    echo "Now compare every file with .sops.yaml:"
    echo "  nix shell --inputs-from . nixpkgs#python3 nixpkgs#yq-go --command python3 tools/sops-recipients.py"
  else
    echo "Now read each file's recipients against this repo's .sops.yaml (docs/runbook-sops.md in manamesh)."
  fi
}

# ---- the self-test ----------------------------------------------------------------------------
# A seeded repo and throwaway keys. The secret halves stay in files under a temp directory
# that is removed on exit, and are never printed.

self_test() {
  local fails=0 me repo keys out rc host station yubi oldbg newbg
  me=$(cd "$(dirname "$0")" && pwd)/${0##*/}
  SELFTEST_TMP=$(mktemp -d)
  trap 'rm -rf "$SELFTEST_TMP"' EXIT
  repo=$SELFTEST_TMP/repo
  keys=$SELFTEST_TMP/keys
  mkdir -p "$repo/app/demo" "$repo/secrets" "$repo/docs" "$keys"

  expect() {
    if [ "$2" != "$3" ]; then
      fails=$((fails + 1))
      printf 'FAIL  %s\n      got:  %s\n      want: %s\n' "$1" "$2" "$3"
    fi
  }
  mkkey() {
    age-keygen -o "$keys/$1.key" 2>/dev/null
    age-keygen -y "$keys/$1.key"
  }
  names() { # a file's recipients, by the names they have in this test, in file order
    local r out=""
    for r in $(recipients_of "$1"); do
      case "$r" in
        "$host") out+=" host" ;;
        "$station") out+=" station" ;;
        "$yubi") out+=" yubikey" ;;
        "$oldbg") out+=" OLD" ;;
        "$newbg") out+=" NEW" ;;
        *) out+=" ?" ;;
      esac
    done
    printf '%s' "${out# }"
  }
  opens() { # does this key open that file? yes/no
    if SOPS_AGE_KEY_FILE="$keys/$1.key" sops decrypt "$2" >/dev/null 2>&1; then echo yes; else echo no; fi
  }
  data_key_mark() { # a fingerprint of the file's data key, read through the host's copy of it
    awk -v want="$host" '
      /- enc: \|/ { buf = ""; grab = 1; next }
      grab && /recipient:/ { if ($2 == want) printf "%s", buf; grab = 0; next }
      grab { sub(/^ +/, ""); buf = buf $0 "\n" }' "$1" |
      age -d -i "$keys/host.key" 2>/dev/null | sha256sum | cut -c1-16
  }
  seal() { # path, recipients…
    local path=$1
    shift
    (cd "$SELFTEST_TMP" && SOPS_AGE_KEY_FILE=/dev/null sops encrypt --age "$(IFS=, && echo "$*")" plain.yaml) >"$repo/$path"
  }

  host=$(mkkey host)
  station=$(mkkey station)
  yubi=$(mkkey yubi)
  oldbg=$(mkkey oldbg)
  newbg=$(mkkey newbg)
  mkkey stranger >/dev/null
  printf '# a comment\npassword: not-a-real-secret\nnested:\n    token: also-not-real\n' >"$SELFTEST_TMP/plain.yaml"
  seal app/demo/secrets.yaml "$host" "$station" "$yubi" "$oldbg"
  seal secrets/store.yaml "$yubi" "$oldbg"
  seal secrets/other.yaml "$host" "$yubi"
  printf 'prose that names %s, and is no secret\n' "$oldbg" >"$repo/docs/note.md"
  git -C "$repo" init -q
  git -C "$repo" add -A
  cp -r "$repo" "$SELFTEST_TMP/before"

  out=$(cd "$repo" && "$me" --list --replace "$oldbg=$newbg" --rm "$station") && rc=0 || rc=$?
  expect "--list names the two files that list a leaving key, and decrypts nothing" \
    "$rc:$(printf '%s\n' "$out" | grep -c '^[a-z].*\.yaml$'):$(cd "$repo" && git status --porcelain | grep -c -v '^A ')" "0:2:0"

  # the sad path first, on the untouched files: an identity that opens nothing
  out=$(cd "$repo" && SOPS_AGE_KEY_FILE="$keys/stranger.key" "$me" --replace "$oldbg=$newbg" --rm "$station" </dev/null 2>&1) && rc=0 || rc=$?
  expect "a decrypt that fails stops the pass, exits 1" "$rc" 1
  expect "…and leaves every file byte for byte as it was" \
    "$(diff -r "$repo/app" "$SELFTEST_TMP/before/app" >/dev/null && diff -r "$repo/secrets" "$SELFTEST_TMP/before/secrets" >/dev/null && echo identical || echo changed)" identical

  # seeded faults in sops itself: a result that is not what was asked for is never written.
  # The first stand-in hands the file back unchanged; the second renames the recipients in
  # place and keeps every value's ciphertext — the shape an updatekeys leaves behind.
  mkdir -p "$SELFTEST_TMP/unchanged" "$SELFTEST_TMP/renamed"
  # shellcheck disable=SC2016 # $a and $f belong to the stand-in's own shell
  printf '#!/bin/sh\nfor a; do f=$a; done\ncat "$f"\n' >"$SELFTEST_TMP/unchanged/sops"
  # shellcheck disable=SC2016
  printf '#!/bin/sh\nfor a; do f=$a; done\nsed -e "s/%s/%s/" -e "/recipient: %s/d" "$f"\n' \
    "$oldbg" "$newbg" "$station" >"$SELFTEST_TMP/renamed/sops"
  chmod +x "$SELFTEST_TMP/unchanged/sops" "$SELFTEST_TMP/renamed/sops"
  out=$(cd "$repo" && PATH="$SELFTEST_TMP/unchanged:$PATH" "$me" --replace "$oldbg=$newbg" --rm "$station" </dev/null 2>&1) && rc=0 || rc=$?
  expect "a result with the old recipients is refused" \
    "$rc:$(printf '%s\n' "$out" | grep -c 'REFUSED: the result does not list exactly the expected recipients')" "1:1"
  out=$(cd "$repo" && PATH="$SELFTEST_TMP/renamed:$PATH" "$me" --replace "$oldbg=$newbg" --rm "$station" </dev/null 2>&1) && rc=0 || rc=$?
  expect "a result with the right recipients and the old ciphertext is refused" \
    "$rc:$(printf '%s\n' "$out" | grep -c 'REFUSED: a value kept its old ciphertext')" "1:1"
  expect "…and neither refusal wrote anything" \
    "$(diff -r "$repo/app" "$SELFTEST_TMP/before/app" >/dev/null && diff -r "$repo/secrets" "$SELFTEST_TMP/before/secrets" >/dev/null && echo identical || echo changed)" identical

  out=$(cd "$repo" && SOPS_AGE_KEY_FILE="$keys/yubi.key" "$me" --replace "$oldbg=$newbg" --rm "$station" </dev/null 2>&1) && rc=0 || rc=$?
  expect "the pass succeeds with an identity that opens the files" "$rc" 0
  expect "a file with both leaving keys lists exactly the rest and the new one" "$(names "$repo/app/demo/secrets.yaml")" "host yubikey NEW"
  expect "a file with one of them loses that one" "$(names "$repo/secrets/store.yaml")" "yubikey NEW"
  expect "a file with neither is byte for byte untouched" \
    "$(cmp -s "$repo/secrets/other.yaml" "$SELFTEST_TMP/before/secrets/other.yaml" && echo identical || echo changed)" identical
  expect "prose that names the key is untouched" \
    "$(cmp -s "$repo/docs/note.md" "$SELFTEST_TMP/before/docs/note.md" && echo identical || echo changed)" identical
  expect "the new key opens the file, the old one and the station's no longer do" \
    "$(opens newbg "$repo/app/demo/secrets.yaml") $(opens oldbg "$repo/app/demo/secrets.yaml") $(opens station "$repo/app/demo/secrets.yaml") $(opens host "$repo/app/demo/secrets.yaml")" "yes no no yes"
  expect "the values are what they were" \
    "$(cmp -s <(SOPS_AGE_KEY_FILE="$keys/host.key" sops decrypt "$repo/app/demo/secrets.yaml") <(SOPS_AGE_KEY_FILE="$keys/host.key" sops decrypt "$SELFTEST_TMP/before/app/demo/secrets.yaml") && echo same || echo different)" same
  expect "the data key is new (and was read: an unread mark is the empty file's)" \
    "$([ "$(data_key_mark "$repo/app/demo/secrets.yaml")" != "$(data_key_mark "$SELFTEST_TMP/before/app/demo/secrets.yaml")" ] && [ "$(data_key_mark "$repo/app/demo/secrets.yaml")" != "$(printf '' | sha256sum | cut -c1-16)" ] && echo new || echo not-proven)" new

  cp -r "$repo" "$SELFTEST_TMP/after"
  out=$(cd "$repo" && SOPS_AGE_KEY_FILE="$keys/yubi.key" "$me" --replace "$oldbg=$newbg" --rm "$station" </dev/null 2>&1) && rc=0 || rc=$?
  expect "a second run finds nothing to do" "$rc:$(printf '%s\n' "$out" | grep -c '^0 file(s) list a key that leaves')" "0:1"
  expect "…and re-keys nothing twice" \
    "$(diff -r "$repo/app" "$SELFTEST_TMP/after/app" >/dev/null && diff -r "$repo/secrets" "$SELFTEST_TMP/after/secrets" >/dev/null && echo identical || echo changed)" identical

  # the contrast this tool exists for: updatekeys keeps the data key
  mkdir -p "$SELFTEST_TMP/uk/app/demo"
  cp "$SELFTEST_TMP/before/app/demo/secrets.yaml" "$SELFTEST_TMP/uk/app/demo/secrets.yaml"
  printf 'creation_rules:\n  - path_regex: app/.*/secrets\\.yaml$\n    age: "%s,%s,%s"\n' "$host" "$yubi" "$newbg" >"$SELFTEST_TMP/uk/.sops.yaml"
  (cd "$SELFTEST_TMP/uk" && SOPS_AGE_KEY_FILE="$keys/yubi.key" sops updatekeys -y app/demo/secrets.yaml >/dev/null 2>&1)
  expect "updatekeys alone changes the recipients and keeps the data key" \
    "$(names "$SELFTEST_TMP/uk/app/demo/secrets.yaml"):$([ "$(data_key_mark "$SELFTEST_TMP/uk/app/demo/secrets.yaml")" = "$(data_key_mark "$SELFTEST_TMP/before/app/demo/secrets.yaml")" ] && echo same-data-key || echo new-data-key)" \
    "host yubikey NEW:same-data-key"

  # ciphertext that names a leaving key in a shape this cannot read refuses the whole run
  (cd "$SELFTEST_TMP" && SOPS_AGE_KEY_FILE=/dev/null sops encrypt --age "$yubi,$oldbg" --output-type json plain.yaml) >"$repo/secrets/shape.json"
  git -C "$repo" add -A
  out=$(cd "$repo" && SOPS_AGE_KEY_FILE="$keys/yubi.key" "$me" --rm "$oldbg" </dev/null 2>&1) && rc=0 || rc=$?
  expect "a sops file that is not YAML and names a leaving key refuses the run by name" \
    "$rc:$(printf '%s\n' "$out" | grep -c 'secrets/shape.json')" "1:1"

  for args in "" "bogus" "--list" "--replace" "--replace notapair" "--replace age1x=notakey" "--rm" "--rm notakey" "--self-test extra"; do
    # shellcheck disable=SC2086 # the word-splitting is the point: each string is an argument list
    out=$(cd "$repo" && "$me" $args </dev/null 2>&1) && rc=0 || rc=$?
    expect "'$args' prints the usage and exits 2" "$rc:$(printf '%s' "$out" | grep -c '^usage:')" "2:1"
  done

  if [ "$fails" -gt 0 ]; then
    echo "sops-rekey self-test: FAILED $fails"
    exit 1
  fi
  echo "sops-rekey self-test: OK — the pass, its refusals and the updatekeys contrast each fired once on throwaway keys"
}

# ---- arguments --------------------------------------------------------------------------------

[ $# -gt 0 ] || usage
if [ "$1" = --self-test ]; then
  [ $# -eq 1 ] || usage
  self_test
  exit 0
fi

list_only=0
while [ $# -gt 0 ]; do
  case "$1" in
    --list)
      list_only=1
      shift
      ;;
    --replace)
      [ $# -ge 2 ] || usage
      old=${2%%=*}
      new=${2#*=}
      if [ "$2" = "$old" ] || ! is_recipient "$old" || ! is_recipient "$new" || [ "$old" = "$new" ]; then usage; fi
      pairs+=("$2")
      shift 2
      ;;
    --rm)
      [ $# -ge 2 ] || usage
      is_recipient "$2" || usage
      drops+=("$2")
      shift 2
      ;;
    *) usage ;;
  esac
done
[ $((${#pairs[@]} + ${#drops[@]})) -gt 0 ] || usage

run_pass "$list_only"
