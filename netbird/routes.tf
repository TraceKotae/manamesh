# netbird/routes.tf — the Mullvad exit node (ADR-0037). The `exit` sidecar (a pod on msa2,
# app/exit/) is the ROUTING PEER: it advertises the default routes so devices in acc_exit can OPT IN
# (NetBird's per-device exit-node toggle) to send their internet traffic through it -> Mullvad.
#
#   * peer        = the exit sidecar (the single routing peer; not an HA peer_groups set).
#   * groups      = acc_exit — the DISTRIBUTION groups (the devices that receive/may use the route).
#                   (Verify on first apply/dashboard that this reads as distribution, not routers —
#                   the provider's `groups` doc string is mislabelled; NetBird's model is groups =
#                   clients, peer/peer_groups = routers, matching the resource example.)
#   * masquerade  = false — the egress container does its OWN SNAT onto the Mullvad interface (mlv0),
#                   which is deterministic; NetBird's masquerade would SNAT to the wrong interface.
#   * no access_control_groups — a device's internet egress is unfiltered BY DESIGN (it IS an exit
#                   node); the acc_exit -> scar_exit ICMP policy (policies.tf) is what makes the
#                   routing peer usable.
#
# The peer must be ENROLLED for this data source to resolve at APPLY — the exit pod's sidecar enrolls
# at the cycle-B deploy, BEFORE this lands (the cycle-3 DNS-record ordering of every service).
data "netbird_peer" "exit" { name = "exit" }

resource "netbird_route" "exit_v4" {
  network_id  = "exit-mullvad-4"
  description = "Mullvad exit node (IPv4 default) — ADR-0037"
  network     = "0.0.0.0/0"
  peer        = data.netbird_peer.exit.id
  groups      = [netbird_group.acc_exit.id] # distribution: the devices that may opt in
  masquerade  = false                       # the egress container SNATs onto mlv0 itself
  metric      = 9999
  enabled     = true
}

resource "netbird_route" "exit_v6" {
  network_id  = "exit-mullvad-6"
  description = "Mullvad exit node (IPv6 default) — ADR-0037"
  network     = "::/0"
  peer        = data.netbird_peer.exit.id
  groups      = [netbird_group.acc_exit.id]
  masquerade  = false
  metric      = 9999
  enabled     = true
}
