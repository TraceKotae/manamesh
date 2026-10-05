#!/usr/bin/env bash
# app/silverbullet-sync/fence-rig.sh — the worker's fence, fired with real packets.
#
# The gate holds the fence's declaration and its reader (checks.silverbullet-sync). This fires
# requests at the rules themselves: a rootless network namespace in the pod's shape, the seat's
# RENDERED script run for real inside it, and each kind of request made as the worker's uid and
# as root, before and after. It checks every row and exits 1 when one is not as expected. Run it
# by hand on an admin station before a change to ./fence.nix lands (ADR-0092's amendments name
# what each run showed). It has no gate, for the reason hosts/msa2/container-egress/rig.sh has
# none: the forge's job containers cannot make a network namespace.
#
#   nix build --impure --no-link --print-out-paths --expr \
#     '(import ./app/silverbullet-sync/fence.nix { pkgs = (builtins.getFlake (toString ./.)).inputs.nixpkgs.legacyPackages.x86_64-linux; }).script'
#   nix shell --inputs-from . nixpkgs#wireguard-tools --command \
#     app/silverbullet-sync/fence-rig.sh /nix/store/…-silverbullet-sync-fence.sh
#
# Needs `unshare` (with --map-auto, so a subuid range for the user), `nsenter`, `setpriv`, `ip`,
# `wg`, `iptables`, `ip6tables` and `python3`; no root, no docker.
#
# ⚠ THE MESH INTERFACE HERE IS A REAL WIREGUARD TUNNEL, and it has to be. The first rig had a
# plain cable under the mesh interface's name, every row came out as expected, and the fence it
# passed cut the worker off from GitLab and ntfy on msa2 for four minutes (2026-10-05): a tunnel
# sends every packet it is given a second time, wrapped, and the kernel still counts the wrapped
# one as the worker's. So this rig builds what the pod has for a relayed peer — a WireGuard
# device with NetBird's mark on what it sends, its peer's endpoint a proxy on LOOPBACK that root
# runs — and a fence that forgets the tunnel's own packets fails the two rows that matter.
#
# WHAT STANDS IN FOR WHAT. One namespace is the pod: `eth0`, its bridge address and default
# route, behind it a namespace that plays the internet (1.1.1.1 and 9.9.9.9, the two addresses
# the worker's own check asks). The mesh interface, named as the rendered rules name it, is
# that tunnel; its other end is a namespace that plays the mesh — GitLab's and ntfy's
# addresses, a mesh IPv6 address, and 8.8.8.8, a public address the pod routes into the mesh
# interface as it would on the day its peer is given an exit route. On the pod's own mesh
# address a listener plays the agent's resolver. Root in the namespace is the sidecar; uid 1800
# with no capability is the worker.
#
# WHAT IT DOES NOT SHOW. That the sidecar's image can run the script with the capabilities its
# seat is given, what docker does with the namespace when a seat restarts, and NetBird's own
# agent: each needs the pod, and was fired on msa2 (ADR-0092's amendments of 2026-10-05).
set -euo pipefail

if [ "${RIG_INSIDE:-}" != 1 ]; then
  [ $# = 1 ] || { echo "usage: fence-rig.sh <the rendered fence script>" >&2; exit 2; }
  command -v wg > /dev/null || { echo "rig: no wg on PATH (nix shell --inputs-from . nixpkgs#wireguard-tools)" >&2; exit 2; }
  exec env RIG_INSIDE=1 unshare --user --map-root-user --map-auto --net --fork --kill-child "$0" "$@"
fi
SCRIPT="$1"
UID_W="$(sed -n 's/.*--uid-owner \([0-9]*\) .*/\1/p' "$SCRIPT" | sort -u)"
MESH_IF="$(sed -n 's/^-A [A-Z-]* -d [^ ]* -o \([^ ]*\) -j ACCEPT$/\1/p' "$SCRIPT" | sort -u)"
[ -n "$UID_W" ] && [ -n "$MESH_IF" ] && [ "$(echo "$UID_W" | wc -l)" = 1 ] && [ "$(echo "$MESH_IF" | wc -l)" = 1 ] \
  || { echo "rig: the script names no single uid and mesh interface (uid: $UID_W; interface: $MESH_IF)" >&2; exit 2; }
# the mark the pod's tunnel puts on what it sends is NetBird's, whatever the script under test
# says of it: a script that names another, or none, is a script that fails on msa2
MARK=0x1bd00

work="$(mktemp -d)"
chmod 755 "$work"                 # the worker's uid reads the helpers below
declare -A NS
# every helper is ended on the way out: a listener left running keeps this script's output open
cleanup() { kill $(jobs -p) "${NS[@]}" 2>/dev/null || true; rm -rf "$work"; }
trap cleanup EXIT
mkns() { unshare --net sleep infinity & NS[$1]=$!; }
in_() { local n="$1"; shift; nsenter -t "${NS[$n]}" -n "$@"; }
mkns mesh; mkns inet
sleep 0.3

POD4=100.94.47.160 GITLAB=100.94.197.53 NTFY=100.94.40.26 STREET=172.16.16.2
POD6=fd00:6d65:7368::2 MESH6=fd00:6d65:7368::1

# the pod's street, and the internet behind it
ip link set lo up
ip link add eth0 type veth peer name i0 netns "${NS[inet]}"
ip addr add $STREET/24 dev eth0; ip link set eth0 up
ip route add default via 172.16.16.1
in_ inet ip link set lo up; in_ inet ip addr add 172.16.16.1/24 dev i0; in_ inet ip link set i0 up
in_ inet ip addr add 1.1.1.1/32 dev lo; in_ inet ip addr add 9.9.9.9/32 dev lo

# the tunnel. Its far end is made in the internet's namespace, so that its socket stays there —
# a WireGuard device sends and receives where it was born — and is then moved into the mesh.
( umask 077; wg genkey > "$work/pod.key"; wg genkey > "$work/mesh.key" )
POD_PUB="$(wg pubkey < "$work/pod.key")"; MESH_PUB="$(wg pubkey < "$work/mesh.key")"
in_ inet ip link add m0 type wireguard
in_ inet wg set m0 listen-port 51821 private-key "$work/mesh.key" \
  peer "$POD_PUB" allowed-ips "$POD4/32,$POD6/128"
in_ inet ip link set m0 netns "${NS[mesh]}"
in_ mesh ip link set lo up
in_ mesh ip addr add $GITLAB/16 dev m0; in_ mesh ip addr add $NTFY/16 dev m0
in_ mesh ip -6 addr add $MESH6/64 dev m0 nodad; in_ mesh ip link set m0 up
in_ mesh ip addr add 8.8.8.8/32 dev lo

# The pod's end: NetBird's mark on what it sends, and for its peer's endpoint a proxy on
# loopback — what the agent gives a peer it reaches through a relay. The proxy is root's.
ip link add "$MESH_IF" type wireguard
wg set "$MESH_IF" listen-port 51820 fwmark "$MARK" private-key "$work/pod.key" \
  peer "$MESH_PUB" allowed-ips "100.64.0.0/10,8.8.8.8/32,fd00:6d65:7368::/64" endpoint 127.0.0.1:51900
ip addr add $POD4/16 dev "$MESH_IF"; ip -6 addr add $POD6/64 dev "$MESH_IF" nodad; ip link set "$MESH_IF" up
ip route add 8.8.8.8/32 dev "$MESH_IF"               # a public address the mesh interface carries

cat > "$work/proxy.py" <<'PY'
"""The agent's relay proxy, in miniature: what the tunnel sends to loopback goes on to the far
end, and the far end's answers come back to the tunnel's own port."""
import select, socket
near = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); near.bind(("127.0.0.1", 51900))
far = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); far.connect(("172.16.16.1", 51821))
while True:
    for ready in select.select([near, far], [], [])[0]:
        if ready is near:
            far.send(near.recvfrom(65535)[0])
        else:
            near.sendto(far.recv(65535), ("127.0.0.1", 51820))
PY
cat > "$work/serve.py" <<'PY'
import socket, sys, threading
def tcp(addr, port):
    fam = socket.AF_INET6 if ":" in addr else socket.AF_INET
    s = socket.socket(fam); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((addr, port)); s.listen(16)
    while True:
        c, _ = s.accept(); c.close()
def udp(addr, port):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind((addr, port))
    while True:
        data, peer = s.recvfrom(512); s.sendto(b"answer", peer)
for spec in sys.argv[1:]:
    kind, addr, port = spec.split(",")
    threading.Thread(target=tcp if kind == "tcp" else udp, args=(addr, int(port)), daemon=True).start()
threading.Event().wait()
PY
cat > "$work/ask.py" <<'PY'
import errno, socket, sys, time
kind, addr, port = sys.argv[1], sys.argv[2], int(sys.argv[3])
began = time.monotonic()
try:
    if kind == "tcp":
        socket.create_connection((addr, port), timeout=3).close()
    else:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.settimeout(1.5)
        s.sendto(b"ask", (addr, port)); s.recvfrom(64)
    said = "answered"
except OSError as e:
    said = "refused:" + (errno.errorcode.get(e.errno, "") or type(e).__name__)
print(said, int((time.monotonic() - began) * 1000))
PY
python3 "$work/proxy.py" &
in_ inet python3 "$work/serve.py" tcp,1.1.1.1,443 tcp,9.9.9.9,443 &
in_ mesh python3 "$work/serve.py" tcp,$GITLAB,443 tcp,$NTFY,443 tcp,8.8.8.8,443 tcp,$MESH6,443 &
python3 "$work/serve.py" tcp,$POD4,53 udp,$POD4,53 &
sleep 0.6

as_worker() { setpriv --reuid "$UID_W" --regid "$UID_W" --clear-groups "$@"; }
bad=0
# row <who> <what it is> <kind> <address> <port> <expected: answered|refused>
row() {
  local who="$1" what="$2" kind="$3" addr="$4" port="$5" want="$6" out said ms mark=ok
  if [ "$who" = worker ]; then out="$(as_worker python3 "$work/ask.py" "$kind" "$addr" "$port")"
  else out="$(python3 "$work/ask.py" "$kind" "$addr" "$port")"; fi
  said="${out%% *}"; ms="${out##* }"
  [ "${said%%:*}" = "$want" ] || { mark="WRONG, wanted $want"; bad=1; }
  # a refusal by the fence is the kernel answering at once; one that takes a second is a wait
  if [ "$want" = refused ] && [ "$kind" = tcp ] && [ "${said%%:*}" = refused ] && [ "$ms" -gt 300 ]; then
    mark="WRONG, refused only after $ms ms"; bad=1
  fi
  printf '  %-7s %-52s %-22s %5s ms  %s\n' "$who" "$what" "$said" "$ms" "$mark"
}
rows() { # $1 = what the worker is to get where the fence stands in its way
  local w="$1"
  row worker  "the internet (1.1.1.1:443)"                        tcp 1.1.1.1 443 "$w"
  row worker  "the internet (9.9.9.9:443)"                        tcp 9.9.9.9 443 "$w"
  row worker  "GitLab on the mesh, through the tunnel"            tcp $GITLAB 443 answered
  row worker  "ntfy on the mesh, through the tunnel"              tcp $NTFY 443 answered
  row worker  "a public address by the mesh interface (8.8.8.8)"  tcp 8.8.8.8 443 "$w"
  row worker  "the tunnel's proxy on loopback, asked directly"    udp 127.0.0.1 51900 "$w"
  row worker  "the pod's resolver, TCP ($POD4:53)"                tcp $POD4 53 "$w"
  row worker  "the pod's resolver, UDP ($POD4:53)"                udp $POD4 53 "$w"
  row worker  "the mesh over IPv6"                                tcp $MESH6 443 "$w"
  row sidecar "the internet (1.1.1.1:443)"                        tcp 1.1.1.1 443 answered
  row sidecar "GitLab on the mesh, through the tunnel"            tcp $GITLAB 443 answered
  row sidecar "a public address by the mesh interface (8.8.8.8)"  tcp 8.8.8.8 443 answered
  row sidecar "the pod's resolver, UDP ($POD4:53)"                udp $POD4 53 answered
  row sidecar "the mesh over IPv6"                                tcp $MESH6 443 answered
}

echo "the rendered script: uid $UID_W, mesh interface $MESH_IF (a WireGuard tunnel, mark $MARK, its peer behind a proxy on loopback)"
echo "== before the fence: everything answers both — but for the proxy, which answers nobody who is not the tunnel"
row worker  "the internet (1.1.1.1:443)"                        tcp 1.1.1.1 443 answered
row worker  "GitLab on the mesh, through the tunnel"            tcp $GITLAB 443 answered
row worker  "ntfy on the mesh, through the tunnel"              tcp $NTFY 443 answered
row worker  "a public address by the mesh interface (8.8.8.8)"  tcp 8.8.8.8 443 answered
row worker  "the pod's resolver, UDP ($POD4:53)"                udp $POD4 53 answered
row worker  "the mesh over IPv6"                                tcp $MESH6 443 answered

echo "== the seat's script, run as it is rendered"
sh "$SCRIPT" | sed 's/^/  | /'
echo "== after the fence"
rows refused
echo "   what the worker's uid sent, by the rule that took it:"
iptables -L WORKER-FENCE -v -n -x | sed '1,2d; s/  */ /g; s/^ /     /'

echo "== the script run a second time over a chain that is already hooked"
sh "$SCRIPT" > /dev/null
for tool in iptables ip6tables; do
  n="$($tool -S OUTPUT | grep -c -- '-j WORKER-FENCE' || true)"
  [ "$n" = 1 ] || { echo "  WRONG: $n hooks in $tool's OUTPUT"; bad=1; }
  echo "  $tool: $n hook in OUTPUT"
done
rows refused

echo "== the worker tries to read and to take away its fence, and to mark a packet as the tunnel does"
for try in "iptables -S" "iptables -F WORKER-FENCE" "iptables -D OUTPUT 1" "ip6tables -F WORKER-FENCE"; do
  if as_worker $try > /dev/null 2>&1; then echo "  WRONG: the worker could run: $try"; bad=1
  else echo "  refused: $try"; fi
done
cat > "$work/mark.py" <<'PY'
import socket, sys
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
try:
    s.setsockopt(socket.SOL_SOCKET, 36, int(sys.argv[1], 16))      # SO_MARK
except OSError as e:
    print("refused:", e); sys.exit(1)
print("MARKED")
PY
if as_worker python3 "$work/mark.py" "$MARK" > "$work/mark.out" 2>&1; then echo "  WRONG: the worker could mark a packet $MARK"; bad=1
else echo "  refused: a socket marked $MARK ($(cat "$work/mark.out"))"; fi
n4="$(iptables -S WORKER-FENCE | grep -c '^-A')"; n6="$(ip6tables -S WORKER-FENCE | grep -c '^-A')"
echo "  the chain still holds $n4 rules, and $n6 for IPv6"

echo "== a rule above the hook, as a second writer of OUTPUT would leave it: the script must refuse"
iptables -I OUTPUT 1 -m owner --uid-owner "$UID_W" -d 1.1.1.1 -j ACCEPT
if sh "$SCRIPT" > "$work/out" 2>&1; then echo "  WRONG: the script ended well with its hook in second place"; bad=1
else echo "  refused, as it must: $(grep -m1 'reads back something else' "$work/out" || head -n1 "$work/out")"; fi
iptables -D OUTPUT 1

if [ "$bad" = 0 ]; then echo "RIG: every row as expected"; else echo "RIG: A ROW IS WRONG"; fi
exit "$bad"
