#!/usr/bin/env bash
# hosts/msa2/container-egress/rig.sh — msa2's forwarding path in miniature, for real packets.
#
# The policy check beside this file walks the fence's rules on paper. This fires packets at
# them: a rootless network namespace in msa2's shape, the unit's RENDERED scripts run for
# real inside it, and each kind of container asking each kind of address before and after.
# It is run by hand on an admin station before a change to the forwarding chains lands
# (ADR-0068's amendments name what each run showed). It has no gate: the forge's job
# containers cannot make a network namespace, so nothing reds when this stops working — the
# day it is needed is the day that shows.
#
#   nix eval --raw .#nixosConfigurations.msa2.config.systemd.services.manamesh-container-egress.script  > start.sh
#   nix eval --raw .#nixosConfigurations.msa2.config.systemd.services.manamesh-container-egress.preStop > stop.sh
#   hosts/msa2/container-egress/rig.sh start.sh stop.sh
#
# Needs `unshare`, `nsenter`, `ip`, `iptables` and `python3`; no root, no docker.
#
# WHAT STANDS IN FOR WHAT. One namespace is msa2: a street `br-rig0` with a pod, `docker0`
# with a container, a street named `foo0` that nobody expected (in the pool by address
# alone), a lane-1 cable `ve-rig`, an uplink, and an interface NAMED as msa2's mesh
# interface is in the rendered rules, leading to a namespace that plays the mesh: Gatus's
# address, and one address outside the mesh's space that msa2 routes there. Docker's
# masquerade rules are as on msa2 (each street out of any interface but its own bridge; the
# cable out of the uplink only), and FORWARD has NetBird's two rules above DOCKER-USER, as
# read on msa2 on 2026-10-05.
#
# ⚠ THE RIG'S MESH IS MORE WILLING THAN THE REAL ONE, on purpose. A real peer's WireGuard
# drops a packet whose source is not msa2's mesh address, and msa2 has no route back to a
# source a container made up; here the mesh answers a cable's and a forged source too, and
# msa2 routes the answer back, so that "answered before, unanswered after" is the fence's
# doing in every row, never the far side's.
set -euo pipefail

if [ "${RIG_INSIDE:-}" != 1 ]; then
  [ $# = 2 ] || { echo "usage: rig.sh <rendered start script> <rendered preStop script>" >&2; exit 2; }
  exec env RIG_INSIDE=1 unshare --user --map-root-user --net --fork --kill-child "$0" "$@"
fi
START="$1"; STOP="$2"
MESH_IF="$(sed -n 's/.* -o \([^ ]*\) .*/\1/p' "$START" | grep -v -e '^ve-' -e '^br-' | sort -u | sed -n 1p)" || MESH_IF=""
[ -n "$MESH_IF" ] || { echo "rig: the start script names no mesh interface (no '-o <if>' rule)" >&2; exit 2; }

work="$(mktemp -d)"
declare -A NS
# Every helper is ended on the way out: a listener left running would keep this script's
# output open, and a caller that reads it through a pipe would wait for ever.
cleanup() { kill $(jobs -p) "${NS[@]}" 2>/dev/null || true; rm -rf "$work"; }
trap cleanup EXIT
mkns() { unshare --net sleep infinity & NS[$1]=$!; }
in_() { local n="$1"; shift; nsenter -t "${NS[$n]}" -n "$@"; }
for n in pod d0 foo cable mesh inet; do mkns "$n"; done
sleep 0.3

cat > "$work/listen.py" <<'PY'
import socket, sys, threading
def serve(addr):
    s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((addr, 8080)); s.listen(16)
    while True:
        c, _ = s.accept()
        def talk(c=c):
            try:
                while True:
                    d = c.recv(64)
                    if not d: break
                    c.sendall(b"ok\n")
            except OSError: pass
            finally: c.close()
        threading.Thread(target=talk, daemon=True).start()
for a in sys.argv[1:]:
    threading.Thread(target=serve, args=(a,), daemon=True).start()
threading.Event().wait()
PY
cat > "$work/ask.py" <<'PY'
import socket, sys
dst, src = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")
try:
    s = socket.create_connection((dst, 8080), timeout=2, source_address=(src, 0) if src else None)
    s.sendall(b"hi\n"); s.settimeout(2)
    print("answered" if s.recv(16) else "closed")
except socket.timeout: print("no answer")
except ConnectionRefusedError: print("refused")
except OSError as e: print("error-%s" % e.errno)
PY
cat > "$work/hold.py" <<'PY'
import os, socket, sys, time
s = socket.create_connection((sys.argv[1], 8080), timeout=2)
s.sendall(b"hi\n"); s.recv(16)
open(sys.argv[2] + ".open", "w").close()
while not os.path.exists(sys.argv[2] + ".go"): time.sleep(0.1)
try:
    s.settimeout(2); s.sendall(b"again\n")
    out = "answered" if s.recv(16) else "closed"
except socket.timeout: out = "no answer"
except OSError as e: out = "error-%s" % e.errno
open(sys.argv[2] + ".result", "w").write(out)
PY

# --- msa2 ---------------------------------------------------------------------------------
ip link set lo up
echo 1 > /proc/sys/net/ipv4/ip_forward
street() {  # bridge, its address/len, the namespace, the container's address/len, its gateway
  ip link add "$1" type bridge; ip addr add "$2" dev "$1"; ip link set "$1" up
  ip link add "v-$3" type veth peer name eth0 netns "${NS[$3]}"
  ip link set "v-$3" master "$1" up
  in_ "$3" ip link set lo up; in_ "$3" ip addr add "$4" dev eth0; in_ "$3" ip link set eth0 up
  in_ "$3" ip route add default via "$5"
}
street br-rig0 172.16.18.1/24 pod 172.16.18.2/24 172.16.18.1
street docker0 172.17.0.1/16 d0 172.17.0.2/16 172.17.0.1
street foo0 172.20.0.1/24 foo 172.20.0.2/24 172.20.0.1
in_ pod ip addr add 198.51.100.7/32 dev eth0          # a source the pool does not hold...
ip route add 198.51.100.7/32 dev br-rig0              # ...and, here only, a way back for its answer

ip link add ve-rig type veth peer name eth0 netns "${NS[cable]}"
ip addr add 172.31.246.1/32 dev ve-rig; ip link set ve-rig up; ip route add 172.31.246.2/32 dev ve-rig
in_ cable ip link set lo up; in_ cable ip addr add 172.31.246.2/32 dev eth0; in_ cable ip link set eth0 up
in_ cable ip route add 172.31.246.1/32 dev eth0; in_ cable ip route add default via 172.31.246.1 dev eth0

ip link add "$MESH_IF" type veth peer name m0 netns "${NS[mesh]}"
ip addr add 100.94.12.253/16 dev "$MESH_IF"; ip link set "$MESH_IF" up
ip route add 203.0.113.0/24 dev "$MESH_IF"              # a network the mesh routes one day
in_ mesh ip link set lo up; in_ mesh ip addr add 100.94.182.150/16 dev m0
in_ mesh ip addr add 203.0.113.9/24 dev m0; in_ mesh ip link set m0 up
in_ mesh ip route add 172.16.0.0/12 via 100.94.12.253   # the willing mesh (header)
in_ mesh ip route add 198.51.100.0/24 via 100.94.12.253

ip link add enp-rig type veth peer name i0 netns "${NS[inet]}"
ip addr add 192.0.2.2/24 dev enp-rig; ip link set enp-rig up; ip route add default via 192.0.2.1
in_ inet ip link set lo up; in_ inet ip addr add 192.0.2.1/24 dev i0; in_ inet ip link set i0 up
in_ inet ip addr add 1.1.1.1/32 dev lo; in_ inet ip addr add 100.100.100.200/32 dev lo
in_ inet ip route add 172.16.0.0/12 via 192.0.2.2; in_ inet ip route add 198.51.100.0/24 via 192.0.2.2

iptables -t nat -A POSTROUTING -s 172.16.18.0/24 ! -o br-rig0 -j MASQUERADE
iptables -t nat -A POSTROUTING -s 172.17.0.0/16 ! -o docker0 -j MASQUERADE
iptables -t nat -A POSTROUTING -s 172.20.0.0/24 ! -o foo0 -j MASQUERADE
iptables -t nat -A POSTROUTING -s 172.31.246.0/24 -o enp-rig -j MASQUERADE
iptables -P FORWARD ACCEPT
iptables -A FORWARD -o "$MESH_IF" -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
iptables -A FORWARD -i "$MESH_IF" -j ACCEPT
iptables -N DOCKER-USER; iptables -A FORWARD -j DOCKER-USER

in_ mesh python3 "$work/listen.py" 100.94.182.150 203.0.113.9 &
in_ inet python3 "$work/listen.py" 1.1.1.1 100.100.100.200 &
sleep 0.5

ask() { in_ "$1" python3 "$work/ask.py" "$2" "${3:-}"; }
round() {
  printf '  %-66s %s\n' "a street's pod -> Gatus's mesh address (out of $MESH_IF, as msa2)"   "$(ask pod 100.94.182.150)"
  printf '  %-66s %s\n' "docker0's container -> the same"                                    "$(ask d0 100.94.182.150)"
  printf '  %-66s %s\n' "a street named foo0 -> the same"                                    "$(ask foo 100.94.182.150)"
  printf '  %-66s %s\n' "a lane-1 cable -> the same"                                         "$(ask cable 100.94.182.150)"
  printf '  %-66s %s\n' "a pod claiming a source outside the pool -> the same"               "$(ask pod 100.94.182.150 198.51.100.7)"
  printf '  %-66s %s\n' "a pod -> an address outside the mesh's space, out of $MESH_IF"      "$(ask pod 203.0.113.9)"
  printf '  %-66s %s\n' "a pod -> an address in the mesh's space, out of the uplink"         "$(ask pod 100.100.100.200)"
  printf '  %-66s %s\n' "a pod -> the internet"                                              "$(ask pod 1.1.1.1)"
  printf '  %-66s %s\n' "a lane-1 cable -> the internet"                                     "$(ask cable 1.1.1.1)"
  printf '  %-66s %s\n' "msa2 itself -> Gatus's mesh address"                                "$(python3 "$work/ask.py" 100.94.182.150)"
}

echo "== before the unit runs"
round
in_ pod python3 "$work/hold.py" 100.94.182.150 "$work/held" &
for _ in $(seq 1 50); do [ -e "$work/held.open" ] && break; sleep 0.1; done
[ -e "$work/held.open" ] || { echo "rig: the held connection never opened" >&2; exit 1; }

echo "== the unit's start script, run for real"
bash "$START"; echo "  exit $?"
round
touch "$work/held.go"
for _ in $(seq 1 60); do [ -e "$work/held.result" ] && break; sleep 0.1; done
printf '  %-66s %s\n' "a connection opened BEFORE the unit ran, one more exchange" "$(cat "$work/held.result" 2>/dev/null || echo unread)"

echo "== which rules took packets"
for c in $(iptables -S DOCKER-USER | sed -n 's/^-A DOCKER-USER -j //p'); do
  iptables -nvxL "$c" | awk -v c="$c" 'NR > 2 && $1 > 0 { $2 = ""; print "  " c ": " $0 }' | sed 's/  */ /g; s/^/ /' | cut -c1-150
done

echo "== the start script a second time"
bash "$START"; echo "  exit $?"
for c in $(iptables -S | sed -n 's/^-N \(MANAMESH-[A-Z-]*\)$/\1/p'); do
  echo "  $c hooked $(iptables -S DOCKER-USER | grep -c -- "-j $c\$") time(s) in DOCKER-USER"
done

echo "== the unit's preStop, run for real"
bash "$STOP"; echo "  exit $?"
echo "  chains left: $(iptables -S | grep -c '^-N MANAMESH-' || true); jumps left in DOCKER-USER: $(iptables -S DOCKER-USER | grep -c -- '-j MANAMESH-' || true)"
printf '  %-66s %s\n' "a street's pod -> Gatus's mesh address, the fence gone" "$(ask pod 100.94.182.150)"
