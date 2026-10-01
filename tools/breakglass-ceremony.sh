#!/usr/bin/env bash
# tools/breakglass-ceremony.sh — the break-glass key's attended moments (ADR-0009).
#
# The break-glass key is the spare for both YubiKeys: one line of text that opens every
# sops file, kept only on paper and metal. It is typed into a machine on two occasions —
# the day it is made and the day it is needed — and both go through this script, on the
# offline stick tools/breakglass-stick.nix builds, so that no step is a command typed by
# hand. That is the lesson of June 2026: the ceremony read the key at a hidden prompt, and
# then its hand-typed format checks put the whole key on a command line, where the shell
# history kept it on a plain disk for three months ([[resecure-manamesh]]).
#
#   make            make a new key, show it for the paper and metal copies, and check each
#                   copy by having it typed back; ends on the public half — the only thing
#                   that leaves the machine
#   drill FILE      open one sops file with the key typed from a copy; prints a verdict,
#                   never a value — the proof that the copy in the drawer works
#   with-key CMD…   run CMD with the typed key as its sops identity (SOPS_AGE_KEY) — the
#                   recovery itself: `with-key sops decrypt FILE` shows a value on this
#                   screen, `with-key tools/sops-rekey.sh …` re-keys a copy of a repo
#   --self-test     fire every check and refusal on a throwaway key; needs no terminal
#
# Two refusals come first in every mode that handles the key, and neither has an override:
#   * stdin and stdout must be a terminal, so the key comes from a keyboard and goes to a
#     screen — never a pipe, a file or the captured output of another program;
#   * the machine must be offline: no address beyond its own link, no default route. A
#     probe that cannot look refuses too.
# The key never reaches an argument list, a file or the shell history. It lives in this
# process's memory and in the environment of the one command `with-key` starts, on a
# machine that is powered off afterwards.
set -euo pipefail

self=${0##*/}
PREFIX="AGE-SECRET-KEY-1"
KEY=""
SELFTEST_TMP=""

usage() {
  cat >&2 <<EOF
usage: $self make
       $self drill FILE
       $self with-key COMMAND [ARG…]
       $self --self-test
EOF
  exit 2
}

die() {
  echo "$self: $*" >&2
  exit 1
}

# ---- helpers with no terminal in them: the self-test calls these directly ---------------

# What was typed -> the key as age writes it: upper case, no blanks, and the prefix put
# back when only the part after it was typed (a stamped plate may carry the prefix apart).
normalize_key() {
  local k=${1//[[:space:]]/}
  k=${k^^}
  case "$k" in
    "$PREFIX"*) ;;
    *) k="$PREFIX$k" ;;
  esac
  printf '%s' "$k"
}

# The public half of a secret key; fails when the key does not parse. The encoding carries
# a checksum, so one wrong character is a parse error, never a different key.
public_of() {
  printf '%s\n' "$1" | age-keygen -y 2>/dev/null
}

# The part after the prefix in numbered groups of five — the form a copy is made in.
show_groups() {
  local body=${1#"$PREFIX"} i n=0 line=""
  echo "      $PREFIX"
  for ((i = 0; i < ${#body}; i += 5)); do
    if ((n % 4 == 0)); then
      [ -z "$line" ] || echo "$line"
      line=$(printf '  %2d ' $((n + 1)))
    fi
    line+=" ${body:i:5}"
    n=$((n + 1))
  done
  [ -z "$line" ] || echo "$line"
}

# Which groups of five differ between two keys, so a mistake is found on the copy without
# the key going back on the screen.
differing_groups() {
  local a=${1#"$PREFIX"} b=${2#"$PREFIX"} i len out=""
  len=${#a}
  [ ${#b} -le "$len" ] || len=${#b}
  for ((i = 0; i < len; i += 5)); do
    [ "${a:i:5}" = "${b:i:5}" ] || out+=" $((i / 5 + 1))"
  done
  printf '%s' "${out# }"
}

# Online is an address beyond the machine's own link, or a way out. It is handed the two
# listings so that both verdicts can be fired on any machine.
looks_online() {
  [ -n "$1" ] || [ -n "$2" ]
}

# Does this key, and only this key, open the file? The identities a machine already has
# (keys.txt, a plugged-in YubiKey) are shut out, or a YubiKey would answer for the copy.
opens_file() {
  # sops' complaint is the output; what it decrypted is thrown away
  { SOPS_AGE_KEY="$1" SOPS_AGE_KEY_FILE=/dev/null sops decrypt "$2" >/dev/null; } 2>&1
}

# ---- the two refusals ---------------------------------------------------------------------

require_terminal() {
  if ! [ -t 0 ] || ! [ -t 1 ]; then
    die "the key comes from a keyboard and goes to a screen: stdin and stdout must be a terminal"
  fi
}

require_offline() {
  local addrs routes
  addrs=$(ip -o addr show scope global 2>/dev/null) ||
    die "cannot read this machine's addresses — refusing rather than assuming it is offline"
  routes=$({ ip -4 route show default && ip -6 route show default; } 2>/dev/null) ||
    die "cannot read this machine's routes — refusing rather than assuming it is offline"
  if looks_online "$addrs" "$routes"; then
    die "this machine is on a network. The break-glass key is only ever typed on an offline machine (ADR-0009): boot the stick tools/breakglass-stick.nix builds, with no cable in it."
  fi
}

# ---- the terminal ---------------------------------------------------------------------------

wipe_screen() {
  printf '\033[H\033[2J\033[3J'
}

# Read the key from the keyboard into KEY. The line is visible while it is typed — it is 74
# characters read off a plate — and the screen is cleared the moment it is entered.
ask_key() {
  local typed
  echo "Type the key from the copy, on one line. Blanks and letter case do not matter, and"
  echo "the $PREFIX prefix may be left out. Enter when done; the screen is cleared."
  IFS= read -r -p "> " typed
  wipe_screen
  KEY=$(normalize_key "$typed")
}

show_key() {
  show_groups "$1"
  echo
  echo "The same key on one line:"
  echo "  $1"
  echo
  # The encoding leaves out the characters that are mistaken for one another.
  echo "After the prefix a key has no letter O, no letter I, no letter B and no digit 1:"
  echo "a round shape is the digit zero, an upright stroke is the letter L, and 8 is a digit."
}

cmd_make() {
  local out secret pub typed_pub answer diff probe good="" copies=0
  out=$(age-keygen 2>/dev/null) || die "age-keygen failed — nothing was made"
  secret=$(printf '%s\n' "$out" | grep "^$PREFIX") || die "age-keygen printed no key — nothing was made"
  pub=$(public_of "$secret") || die "the new key does not parse — nothing was made"

  wipe_screen
  echo "THE NEW BREAK-GLASS KEY. Copy it to paper and to metal now."
  echo "It exists only in this machine's memory and is gone at power-off."
  echo
  show_key "$secret"
  echo
  echo "Its public half — write it on the paper too. It names the key and is not secret:"
  echo "  $pub"
  echo
  read -r -p "When every copy is written, press Enter. The key leaves the screen. " answer
  wipe_screen

  while :; do
    echo "CHECK A COPY. Read it from the paper or the metal, never from memory."
    ask_key
    if ! typed_pub=$(public_of "$KEY"); then
      diff=$(differing_groups "$secret" "$KEY")
      echo "That does not parse as a key: ${#KEY} characters were typed, a key has ${#secret}."
      echo "Groups that differ from the key made here: ${diff:-none}"
      echo "If Y and Z came out swapped, the layout is not this keyboard's:"
      echo "  sudo loadkeys us     or     sudo loadkeys de"
    elif [ "$typed_pub" != "$pub" ]; then
      echo "That is a valid key, but not the one made here. This copy is of another key."
    else
      good=$KEY
      copies=$((copies + 1))
      echo "CORRECT. That copy is the key made here. Copies checked: $copies"
    fi
    echo
    echo "  [c] check a copy — this one again, or the next    [s] show the key again    [d] done"
    read -r -p "> " answer
    case "$answer" in
      s | S)
        wipe_screen
        show_key "$secret"
        echo
        read -r -p "Enter clears the screen. " answer
        wipe_screen
        ;;
      d | D)
        [ "$copies" -eq 0 ] || break
        echo "No copy has been checked. A key whose copy was never typed back is not a break-glass key."
        read -r -p "To leave anyway and throw this key away, type DISCARD: " answer
        if [ "$answer" = DISCARD ]; then
          wipe_screen
          die "discarded. No key was made, and nothing is to be re-keyed to it."
        fi
        wipe_screen
        ;;
      *) wipe_screen ;;
    esac
  done

  # Fire the decrypt path once with what was typed from the copy, not with the variable the
  # key was made in: a message sealed to the public half has to open with the copy.
  probe=$(printf 'break-glass round trip\n' | age -r "$pub" -a 2>/dev/null) ||
    die "age could not seal a message to $pub — do not use this key"
  if [ "$(printf '%s\n' "$probe" | age -d -i <(printf '%s\n' "$good") 2>/dev/null)" != "break-glass round trip" ]; then
    die "the copy did not open a message sealed to its own public half — do not use this key"
  fi

  wipe_screen
  echo "DONE. Copies checked: $copies. A message sealed to the public half opened with the copy."
  echo
  echo "This is the public half, the only thing that leaves this machine:"
  echo
  echo "  $pub"
  echo
  echo "  in groups of six:  $(printf '%s' "$pub" | sed 's/.\{6\}/& /g')"
  echo
  # Typed by hand on another machine, this is where the look-alikes bite: on 2026-10-01 it
  # arrived with four of them wrong, and only its checksum caught that.
  echo "After age1 it has no letter o, no letter i, no letter b and no digit 1: an upright"
  echo "stroke is the letter l, a round shape is the digit zero. It carries a checksum, so"
  echo "a mistyped one is refused, never taken for another key."
  echo
  echo "Hand it to the session that re-keys the estate, then power this machine off:  sudo poweroff"
  unset secret good KEY out probe
}

cmd_drill() {
  local file=$1 pub err
  [ -r "$file" ] || die "cannot read $file"
  grep -q '^sops:' "$file" || die "$file is not a sops file"
  ask_key
  pub=$(public_of "$KEY") ||
    die "that does not parse as a key: ${#KEY} characters were typed, a key has 74. Nothing was tried."
  echo "The key typed is the secret half of:"
  echo "  $pub"
  if ! grep -q -F "recipient: $pub" "$file"; then
    echo "FAILED. $file does not list that key. It lists:"
    grep -E '^[[:space:]]+recipient:' "$file" | sed 's/^ *recipient: /    /'
    exit 1
  fi
  if err=$(opens_file "$KEY" "$file"); then
    echo "OK. The copy opens $file."
    return 0
  fi
  echo "FAILED. The file lists the key, but sops could not open it with the copy:"
  printf '%s\n' "$err" | head -5
  exit 1
}

cmd_with_key() {
  local pub
  ask_key
  pub=$(public_of "$KEY") ||
    die "that does not parse as a key: ${#KEY} characters were typed, a key has 74. Nothing was run."
  echo "Running with the secret half of $pub as the sops identity:"
  echo "  $*"
  SOPS_AGE_KEY="$KEY" "$@"
}

# ---- the self-test ----------------------------------------------------------------------------
# Throwaway keys, held in variables and never printed: a comparison that involves one reports
# same/different, so a failing line cannot put a key on the screen either.

self_test() {
  local fails=0 secret pub other body spaced wrong moved out rc
  SELFTEST_TMP=$(mktemp -d)
  trap 'rm -rf "$SELFTEST_TMP"' EXIT

  expect() {
    if [ "$2" != "$3" ]; then
      fails=$((fails + 1))
      printf 'FAIL  %s\n      got:  %s\n      want: %s\n' "$1" "$2" "$3"
    fi
  }
  flip() { # one character of the key's own alphabet, changed
    case "$1" in Q) printf P ;; *) printf Q ;; esac
  }

  secret=$(age-keygen 2>/dev/null | grep "^$PREFIX")
  pub=$(public_of "$secret")
  other=$(age-keygen 2>/dev/null | grep "^$PREFIX")
  body=${secret#"$PREFIX"}

  expect "a key's public half is derived" "$(case "$pub" in age1*) echo yes ;; *) echo no ;; esac)" yes
  spaced=$(printf '%s' "${body,,}" | sed 's/.\{5\}/& /g')
  expect "a copy typed in lower case, in groups and without the prefix is the same key" \
    "$([ "$(normalize_key "  $spaced ")" = "$secret" ] && echo same || echo different)" same
  expect "a copy typed whole is the same key" \
    "$([ "$(normalize_key "$secret")" = "$secret" ] && echo same || echo different)" same

  wrong="${secret%?}$(flip "${secret: -1}")"
  expect "one wrong character is a parse error, never another key" \
    "$(public_of "$wrong" >/dev/null && echo parses || echo refused)" refused

  expect "identical keys differ in no group" "$(differing_groups "$secret" "$secret")" ""
  moved="${body:0:32}$(flip "${body:32:1}")${body:33}"
  expect "a wrong character is located by its group" "$(differing_groups "$secret" "$PREFIX$moved")" 7
  expect "a dropped last character is located too" "$(differing_groups "$secret" "${secret%?}")" 12

  expect "no address and no route is offline" "$(looks_online "" "" && echo online || echo offline)" offline
  expect "a global address is online" "$(looks_online "2: eth0 inet 192.0.2.7/24" "" && echo online || echo offline)" online
  expect "a default route is online" "$(looks_online "" "default via 192.0.2.1 dev eth0" && echo online || echo offline)" online
  # shellcheck disable=SC2123 # emptying PATH is the fault being seeded: `ip` cannot be found
  out=$( (PATH=/nonexistent && require_offline) 2>&1) && rc=0 || rc=$?
  expect "a machine whose addresses cannot be read is refused, not passed" \
    "$rc:$(printf '%s' "$out" | grep -c 'refusing rather than assuming')" "1:1"

  printf 'probe: value\n' >"$SELFTEST_TMP/plain.yaml"
  (cd "$SELFTEST_TMP" && SOPS_AGE_KEY_FILE=/dev/null sops encrypt --age "$pub" plain.yaml >secrets.yaml)
  expect "the listed key opens the file" \
    "$(opens_file "$secret" "$SELFTEST_TMP/secrets.yaml" >/dev/null && echo opens || echo refused)" opens
  expect "another key does not" \
    "$(opens_file "$other" "$SELFTEST_TMP/secrets.yaml" >/dev/null && echo opens || echo refused)" refused

  out=$("$0" make </dev/null 2>&1) && rc=0 || rc=$?
  expect "make refuses without a terminal" "$rc:$(printf '%s' "$out" | grep -c 'must be a terminal')" "1:1"
  out=$("$0" drill "$SELFTEST_TMP/secrets.yaml" </dev/null 2>&1) && rc=0 || rc=$?
  expect "drill refuses without a terminal" "$rc:$(printf '%s' "$out" | grep -c 'must be a terminal')" "1:1"
  out=$("$0" with-key true </dev/null 2>&1) && rc=0 || rc=$?
  expect "with-key refuses without a terminal" "$rc:$(printf '%s' "$out" | grep -c 'must be a terminal')" "1:1"
  for args in "" "bogus" "make extra" "drill" "with-key" "--self-test extra"; do
    # shellcheck disable=SC2086 # the word-splitting is the point: each string is an argument list
    out=$("$0" $args </dev/null 2>&1) && rc=0 || rc=$?
    expect "'$args' prints the usage and exits 2" "$rc:$(printf '%s' "$out" | grep -c '^usage:')" "2:1"
  done

  if [ "$fails" -gt 0 ]; then
    echo "breakglass-ceremony self-test: FAILED $fails"
    exit 1
  fi
  echo "breakglass-ceremony self-test: OK — every check and refusal fired once on a throwaway key"
}

case "${1:-}" in
  make)
    [ $# -eq 1 ] || usage
    require_terminal
    require_offline
    cmd_make
    ;;
  drill)
    [ $# -eq 2 ] || usage
    require_terminal
    require_offline
    cmd_drill "$2"
    ;;
  with-key)
    [ $# -ge 2 ] || usage
    shift
    require_terminal
    require_offline
    cmd_with_key "$@"
    ;;
  --self-test)
    [ $# -eq 1 ] || usage
    self_test
    ;;
  *) usage ;;
esac
