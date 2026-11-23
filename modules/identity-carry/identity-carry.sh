#!/usr/bin/env bash
# modules/identity-carry/identity-carry.sh — a lane-1 container's NetBird identity, carried into its
# pod's state volume before the pod's first start ([[docker-lane-migration]]; the reverse of the seeds
# of August). Written for Jellyfin's move ([[jellyfin-docker]], 2026-11-22) and shared since ntfy's
# ([[ntfy-docker]]): `<pod>-identity-carry`, which modules/identity-carry.nix declares for each pod in
# `manamesh.identityCarry`, runs it before every start of manamesh-pod-<pod>; after the first, it finds
# the identity in place and does nothing.
#
#   identity-carry.sh <identity file> <volume> <compose project> <volume key> <container unit>
#
# Without it the sidecar would start on an empty volume with the placeholder setup key and be nobody:
# no peer, no address, its grants and an A-record pointing at a peer that is gone. One identity file,
# NetBird 0.82.0 on both sides: the container's `config.json` is the sidecar's `default.json` (wallbee's
# carry of 2026-11-12, [[watchtower-on-beelink]]). The source is copied, never moved, so a revert to the
# container finds it where it was.
#
# A volume left from a pod era before the container holds an identity already, so this would leave it
# be and the sidecar would start on that older file: such a volume goes before the move (ntfy's, of
# 2026-06-14, deleted at Daniel's go on 2026-11-23 after its key was read equal to the container's).
#
# Three ways out, each printed: the volume holds an identity (nothing to do); the identity is carried
# and read back equal; or a refusal — the container is not certainly stopped (the identity cannot run
# twice), or there is nothing to carry. A refusal fails the unit, and the pod, which requires it,
# does not start.
#
# The volume is made with compose's own two labels, so compose 5.6.1 takes it as the project's volume
# for that key and leaves it as it is (its observed-state read keys a volume by those labels, and one
# without a config hash is never offered for re-creation — pkg/compose/observed_state.go, reconcile.go).
set -euo pipefail

if [ "$#" -ne 5 ]; then
  echo "identity-carry: want 5 arguments, got $# — refusing" >&2
  exit 2
fi
src=$1 vol=$2 project=$3 key=$4 unit=$5

# The daemon's list, read once: a docker that cannot answer fails here, never reads as "no volume".
vols=$(docker volume ls -q)
if grep -qxF -- "$vol" <<<"$vols"; then
  mp=$(docker volume inspect -f '{{.Mountpoint}}' "$vol") || { echo "identity-carry: $vol is listed but cannot be inspected; refusing" >&2; exit 1; }
  if [ -s "$mp/default.json" ]; then
    echo "identity-carry: $vol already holds an identity — nothing to carry"
    exit 0
  fi
fi

# Only a stopped container may give its identity away. `is-active` prints the state and exits
# non-zero for every state but active, so the state is read as text; anything not known to be
# stopped is a refusal, an answer it could not read included.
state=unread
if out=$(systemctl is-active "$unit"); then state=$out; else state=${out:-unread}; fi
case "$state" in
  inactive | failed) ;;
  *)
    echo "identity-carry: $unit is '$state', not stopped — one identity cannot run twice; refusing" >&2
    exit 1
    ;;
esac

if [ ! -s "$src" ]; then
  echo "identity-carry: nothing to carry — $src is missing or empty and $vol holds no identity; refusing, so the sidecar is never nobody" >&2
  exit 1
fi

docker volume create --label "com.docker.compose.project=$project" \
  --label "com.docker.compose.volume=$key" "$vol" >/dev/null
mp=$(docker volume inspect -f '{{.Mountpoint}}' "$vol") || { echo "identity-carry: $vol was made but cannot be inspected; refusing" >&2; exit 1; }
install -m 0600 "$src" "$mp/default.json"
if ! cmp -s "$src" "$mp/default.json"; then
  echo "identity-carry: the copy in $vol does not read back equal to $src; refusing" >&2
  exit 1
fi
echo "identity-carry: carried $src into $vol as default.json ($(stat -c %s "$mp/default.json") bytes, read back equal)"
