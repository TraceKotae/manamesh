#!/usr/bin/env bash
# app/exit/entrypoint.sh — Mullvad egress for the NetBird exit node (ADR-0037).
#
# Runs in the pod's SHARED network namespace (compose network_mode: service:sidecar), so it sees
# the sidecar's wt0 (NetBird) and programs routing for the whole pod. It brings Mullvad up as a raw
# WireGuard interface (mlv0) and chains the device traffic the sidecar forwards:
#
#     phone --mesh--> wt0 --[forward + SNAT]--> mlv0 --> Mullvad --> internet
#
# Only FORWARDED traffic (iif wt0) is steered into Mullvad (a dedicated routing table); the
# sidecar's own NetBird underlay and Mullvad's handshake keep the netns default route (docker eth0
# -> msa2 WAN), so devices still hole-punch Direct to the exit. A kill-switch DROPS forwarded
# traffic whenever it would leave by anything other than mlv0, so a dead tunnel fails CLOSED —
# nothing ever leaks out msa2's WAN.
set -euo pipefail

: "${MULLVAD_PRIVATE_KEY:?missing}"
: "${MULLVAD_ADDRESS:?missing}"
: "${MULLVAD_PEER_PUBLIC_KEY:?missing}"
: "${MULLVAD_ENDPOINT:?missing}"

IF=mlv0
TABLE=100 # dedicated routing table: default -> mlv0 (the main table stays eth0 -> WAN)
PREF=100  # ip-rule priority for the iif-wt0 policy route
KEEPALIVE=25

log() { echo "[exit-egress] $*"; }

setup() {
  # 1) (re)create the Mullvad WireGuard interface — idempotent across restarts.
  ip link del "$IF" 2>/dev/null || true
  ip link add "$IF" type wireguard
  wg set "$IF" \
    private-key <(printf '%s' "$MULLVAD_PRIVATE_KEY") \
    peer "$MULLVAD_PEER_PUBLIC_KEY" \
    endpoint "$MULLVAD_ENDPOINT" \
    allowed-ips 0.0.0.0/0,::/0 \
    persistent-keepalive "$KEEPALIVE"
  local a
  IFS=',' read -ra addrs <<<"$MULLVAD_ADDRESS"
  for a in "${addrs[@]}"; do ip address add "$a" dev "$IF"; done
  ip link set "$IF" up

  # 2) forwarding (IPv4 also set on the sidecar via compose sysctls; IPv6 is best-effort — if the
  #    netns has no IPv6, v6 simply fails CLOSED via the kill-switch below, it never leaks).
  echo 1 >/proc/sys/net/ipv4/ip_forward 2>/dev/null || true
  echo 1 >/proc/sys/net/ipv6/conf/all/forwarding 2>/dev/null ||
    log "IPv6 forwarding unavailable — v6 fails closed (no leak)"

  # 3) mlv0 is the default route ONLY inside the dedicated table.
  ip route flush table "$TABLE" 2>/dev/null || true
  ip route replace default dev "$IF" table "$TABLE"
  ip -6 route replace default dev "$IF" table "$TABLE" 2>/dev/null || true

  # 4) steer ONLY mesh-forwarded traffic (arriving on wt0) into that table.
  ip rule del iif wt0 lookup "$TABLE" 2>/dev/null || true
  ip rule add iif wt0 lookup "$TABLE" pref "$PREF"
  ip -6 rule del iif wt0 lookup "$TABLE" 2>/dev/null || true
  ip -6 rule add iif wt0 lookup "$TABLE" pref "$PREF" 2>/dev/null || true

  # 5) SNAT forwarded traffic onto mlv0's Mullvad IP, and the KILL-SWITCH: forwarded traffic
  #    (iif wt0) may egress ONLY via mlv0; anything else is dropped (fail closed). The
  #    create/delete/recreate makes re-running set() idempotent.
  nft -f - <<'NFT'
table inet exit
delete table inet exit
table inet exit {
  chain postrouting {
    type nat hook postrouting priority srcnat; policy accept;
    oifname "mlv0" masquerade
  }
  chain forward {
    type filter hook forward priority filter; policy accept;
    iifname "wt0" oifname != "mlv0" drop
  }
}
NFT
  log "up: mlv0 -> $MULLVAD_ENDPOINT; forward wt0 -> mlv0 (table $TABLE); SNAT + kill-switch armed"
}

# The sidecar creates wt0 only after it enrolls — don't assume it is there yet (the mesh-pod
# startup-race lesson). Wait for it, then program routing.
log "waiting for wt0 (NetBird sidecar) ..."
until ip link show wt0 >/dev/null 2>&1; do sleep 2; done
log "wt0 present"
setup

# Stay alive (this PID keeps the container up) and self-heal: if the sidecar restarts, wt0 vanishes
# and the policy rule with it — re-assert once wt0 returns.
while true; do
  sleep 30
  ip link show wt0 >/dev/null 2>&1 || {
    log "wt0 gone — waiting for the sidecar"
    continue
  }
  ip rule list | grep -q "lookup $TABLE" || {
    log "iif-wt0 rule lost — re-asserting"
    setup
  }
done
