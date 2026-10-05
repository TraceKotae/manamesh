# The worker's fence, defined once (ADR-0092 decision 8, amended 2026-10-05): the worker's seat
# reaches the mesh and nothing else.
#
# WHY A FENCE INSIDE THE POD. The worker shares its network namespace with the NetBird sidecar,
# and the sidecar needs the internet — so no address, route or policy can tell the two apart.
# Their uids can: the sidecar runs as root, the worker as uid 1800 with no capability. A rule in
# the namespace's own OUTPUT chain that matches the sender's uid keeps the worker's packets in
# and leaves the agent's alone, and the worker cannot remove it (it may not even list it).
#
# THE RULES, for what uid 1800 sends:
#   * to the mesh's address space, out of the pod's mesh interface — accepted. Both keys, as
#     msa2's own fence has them (Daniel, 2026-10-05, for that one: "3. both"): the interface
#     alone would pass the internet too on the day this peer is given an exit route.
#   * what WireGuard makes of such a packet — accepted too: UDP that carries the agent's mark.
#     The mesh interface is a tunnel. A packet the rule above let into it comes out again as an
#     encrypted UDP packet for the peer's endpoint — for a relayed peer, the agent's own proxy on
#     loopback — and the kernel still counts that outer packet as sent by the worker's socket.
#     Without this rule the fence refused it, and the worker reached NOTHING: the first landing
#     of this fence did exactly that for four minutes (2026-10-05, 22:52Z; measured on the live
#     pod with counting rules: four packets into the interface, four marked UDP packets out by
#     loopback, four refusals). The mark is NetBird's, set by the tunnel on what it sends and on
#     nothing else, and the worker cannot put it on a packet of its own — setting a mark needs a
#     capability and it has none. So what this rule lets out is what the first rule let in,
#     wrapped, on its way to the peer it was addressed to.
#   * everything else — refused. That is the internet, docker's bridge, and LOOPBACK: the pod's
#     resolver is the agent's, listening on the pod's own mesh address, and it answers public
#     names as well (measured from inside the seat, 2026-10-05) — a worker that was taken over
#     could have sent its token out as the names it asked for. So the seat has no resolver at
#     all: GitLab's and ntfy's addresses are pinned in the pod (compose.yaml, `extra_hosts`),
#     and the worker's image resolves from that file alone (image.nix, nsswitch.conf).
#   * IPv6 — refused, but for what the tunnel wraps: the pod has a mesh address there too, and
#     the worker needs none of it.
#
# REFUSED, NOT DROPPED. msa2's fence drops, because a refusal there would be msa2 answering a
# container. Here the refusal never leaves the namespace: it is the kernel telling the worker's
# own socket at once, where a drop would be a silent wait of minutes inside git. TCP gets a
# reset, which ends a connection attempt in the same millisecond; the rest an ICMP refusal.
#
# ONE SPELLING. Each rule below is written the way `iptables -S` prints it back, so the text
# the seat installs, the text it reads back before it lets the worker start, and the text msa2's
# reporter holds the live namespace to every five minutes are the same lines (`expected`).
#
# WHO INSTALLS THEM: the pod's `fence` seat, the sidecar's own image run once before the worker
# (compose.yaml). It runs when the pod is brought up and at no other time — and docker makes the
# namespace anew whenever the sidecar restarts alone. That gap is closed from the other side: the
# worker asks a public address before every pass and syncs nothing while one answers
# (src/sbsync/fence.py), and the reporter reads these rules in the namespace the worker is in.
{ pkgs
, lib ? pkgs.lib
  # the worker seat's uid — compose.yaml's `user:`; checks.silverbullet-sync holds the two together
, uid ? 1800
  # the interface the pod's agent makes: NetBird's own name for it, which no sidecar on the estate
  # is told to change (livekit's seat waits for the same name). Were it ever another, the worker
  # would be refused GitLab and ntfy too — closed, and red on its row within twenty minutes
, meshIf ? "wt0"
  # the address space the mesh hands out; msa2 passes manamesh.containerEgress.meshSpaces, so
  # this fence and the host's read one option
, meshSpaces ? [ "100.64.0.0/10" ]
  # the mark NetBird's tunnel puts on the packets it sends (its constant, in every release so
  # far; the pod's own routing rule names the same value). Were it ever another, the worker would
  # reach nothing — closed, and red within twenty minutes — as it did the day this was missing
, tunnelMark ? "0x1bd00"
}:
let
  chain = "WORKER-FENCE";
  hook = "-A OUTPUT -m owner --uid-owner ${toString uid} -j ${chain}";
  hookSpec = "OUTPUT -m owner --uid-owner ${toString uid} -j ${chain}";

  wrapped = "-A ${chain} -p udp -m mark --mark ${tunnelMark} -j ACCEPT";
  rules4 = map (space: "-A ${chain} -d ${space} -o ${meshIf} -j ACCEPT") meshSpaces ++ [
    wrapped
    "-A ${chain} -p tcp -j REJECT --reject-with tcp-reset"
    "-A ${chain} -j REJECT --reject-with icmp-admin-prohibited"
  ];
  rules6 = [
    wrapped
    "-A ${chain} -p tcp -j REJECT --reject-with tcp-reset"
    "-A ${chain} -j REJECT --reject-with icmp6-adm-prohibited"
  ];

  lines = lib.concatStringsSep "\n";

  # One family: build the chain whole and swap it in (a restore is one transaction, so a run
  # over a chain that is already hooked never leaves it empty), hang it first in OUTPUT unless
  # it hangs there already, and read both back.
  family = tool: rules: ''
    ${tool}-restore --noflush --wait 5 <<'RULES' || fail "${tool}-restore refused the chain"
    *filter
    :${chain} - [0:0]
    ${lines rules}
    COMMIT
    RULES
    ${tool} --wait 5 -C ${hookSpec} 2>/dev/null \
      || ${tool} --wait 5 -I ${lib.replaceStrings [ "OUTPUT " ] [ "OUTPUT 1 " ] hookSpec} \
      || fail "${tool} would not hang the chain in OUTPUT"
    want='${lines ([ hook ] ++ rules)}'
    got="$(${tool} --wait 5 -S OUTPUT | sed -n 2p; ${tool} --wait 5 -S ${chain} | sed 1d)" \
      || fail "${tool} would not list what was installed"
    [ "$got" = "$want" ] || {
      echo "fence: ${tool} reads back something else than was installed. Wanted:" >&2
      echo "$want" >&2
      echo "fence: and got:" >&2
      echo "$got" >&2
      exit 1
    }
    echo "fence: ${tool}, read back as installed:"
    echo "$got"
  '';
in
rec {
  inherit chain uid meshIf meshSpaces tunnelMark;

  # What the seat runs: the sidecar image's own sh, iptables and ip6tables. It exits 0 only when
  # both families read back exactly as written, and the worker waits for that exit.
  script = pkgs.writeText "silverbullet-sync-fence.sh" ''
    #!/bin/sh
    # Rendered by app/silverbullet-sync/fence.nix — the header there says what and why.
    set -eu
    fail() { echo "fence: $*" >&2; exit 1; }
    [ "$(id -u)" = 0 ] || fail "run as root in the pod's namespace, with NET_ADMIN"
    ${family "iptables" rules4}
    ${family "ip6tables" rules6}
    echo "fence: uid ${toString uid} may send to ${lib.concatStringsSep ", " meshSpaces} out of ${meshIf}, and nowhere else (the tunnel's own packets carry mark ${tunnelMark})"
  '';

  # The same rules as data: what `iptables -S` and `ip6tables -S` must show in the namespace the
  # worker is in — OUTPUT's first rule, then the chain. msa2's reporter hands this file and the
  # two listings to `silverbullet-sync fence-verdict` (src/sbsync/fence.py).
  expected = pkgs.writeText "silverbullet-sync-fence-expected.json" (builtins.toJSON {
    inherit chain uid;
    mesh_if = meshIf;
    mesh_spaces = meshSpaces;
    tunnel_mark = tunnelMark;
    v4 = [ hook ] ++ rules4;
    v6 = [ hook ] ++ rules6;
  });
}
