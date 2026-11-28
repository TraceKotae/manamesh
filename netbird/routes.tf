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
#   * skip_auto_apply = true — the exit is OFFERED, never switched on: a device in acc_exit sees it
#                   and picks it in its NetBird app. Left unset, provider 0.0.10 sends nothing and
#                   NetBird stores false, and a client then selects that exit by itself
#                   (client/internal/routemanager, updateRouteSelectorFromManagement) — both routes
#                   read false on 2026-11-28, so ADR-0037's opt-in had never held and Daniel's phone
#                   was sent through Mullvad unasked. A pick a device saved itself outranks the flag
#                   either way ([[robin-media-exit-optin]]). Set on BOTH routes, so the v6 half
#                   never comes on alone.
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
  # Offered, never switched on (the header).
  skip_auto_apply = true
}

# NAMING IS LB-SIGNIFICANT, DO NOT "TIDY" THIS TO exit-mullvad-6.
# From netbird 0.74.2 (PR #6640, SetExclusiveExitNode), the client treats a ::/0 route as an
# INDEPENDENT exit node and enforces one-exit-at-a-time — UNLESS the network_id ends in the literal
# suffix "-v6" (client/internal/routemanager: V6ExitSuffix = "-v6"). The v6 partner is resolved by
# string concat, NetID(v4id + "-v6"), so the only name that pairs with "exit-mullvad-4" is
# "exit-mullvad-4-v6". The old "exit-mullvad-6" ended in "-6", missed the exemption, was counted as a
# second competing exit node, and lost pickPreferredExitNode's lexicographic tie-break
# ("exit-mullvad-4" < "exit-mullvad-6") — deselecting the v6 route. Failure mode was SILENT and worse
# than "IPv6 stops working": v4 still egressed via Mullvad while v6 fell back to the ISP, i.e. an IPv6
# leak AROUND the exit. Paired, SyncPairedSelection keeps v6 riding the v4 selection instead.
# Reaches acc_exit via the devices' own updates (phone = Play Store, nixsurfer = zaneyos), not via
# this repo — hosts built here (msa2/nas/kopia) are deliberately NOT in acc_exit, so they never
# exercise this path. network_id has no RequiresReplace in provider 0.0.9 → in-place, no egress gap.
resource "netbird_route" "exit_v6" {
  network_id  = "exit-mullvad-4-v6"
  description = "Mullvad exit node (IPv6 default, paired to exit-mullvad-4) — ADR-0037"
  network     = "::/0"
  peer        = data.netbird_peer.exit.id
  groups      = [netbird_group.acc_exit.id]
  masquerade  = false
  metric      = 9999
  enabled     = true
  # Offered, never switched on (the header).
  skip_auto_apply = true
}
