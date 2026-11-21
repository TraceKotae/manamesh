# netbird/networks.tf — the estate's NetBird Networks: the printers' here, the plugs' and the Hue's below.
#
# The printers' network (ADR-0093's amendment of 2026-10-17, [[probepi-printing]]):
# the printers on the smart-home Wi-Fi (VLAN 31), reached from Daniel's seats through probepi, the one
# estate box there. A NetBird Network: each printer one host resource at its DHCP reservation
# (control/lan, "The printers"), probepi its one router, and who reaches which port is the
# acc_printers_* policies (policies.tf) — a resource no policy names is reachable by no one, and a seat
# receives a printer's route only through a policy that names it. Nothing else on 31 is routed.
#
#   * masquerade = true — 31 knows no way back to the mesh, so a printer sees probepi's own address.
#   * peer, not peer_groups — one router; a printer behind a dark probepi is unreachable, by design.
#   * ⚠ a res_* group holds its resource and is never edited in place: provider 0.0.10's group update
#     sends the resource ids it reads back in a shape its own request cannot carry (netbird/README.md,
#     "The routed networks").

resource "netbird_network" "printers" {
  name        = "printers"
  description = "The printers on the smart-home Wi-Fi (VLAN 31), routed through probepi — ADR-0093"
}

resource "netbird_network_router" "printers_probepi" {
  network_id = netbird_network.printers.id
  peer       = data.netbird_peer.probepi.id # groups.tf
  masquerade = true
  metric     = 9999
  enabled    = true
}

resource "netbird_network_resource" "printer_hp" {
  network_id  = netbird_network.printers.id
  name        = "printer-hp"
  description = "HP OfficeJet Pro 9120e (00-00-5E-00-53-0D), reserved at .31.7"
  address     = "192.168.31.7/32"
  groups      = [netbird_group.res_printer_hp.id]
  enabled     = true
}

resource "netbird_network_resource" "printer_a1" {
  network_id  = netbird_network.printers.id
  name        = "printer-a1"
  description = "Bambu A1 (00-00-5E-00-53-06), reserved at .31.3, in LAN-only mode"
  address     = "192.168.31.3/32"
  groups      = [netbird_group.res_printer_a1.id]
  enabled     = true
}

resource "netbird_network_resource" "printer_h2d" {
  network_id  = netbird_network.printers.id
  name        = "printer-h2d"
  description = "Bambu H2D (00-00-5E-00-53-0B), reserved at .31.5, in LAN-only mode"
  address     = "192.168.31.5/32"
  groups      = [netbird_group.res_printer_h2d.id]
  enabled     = true
}

# The plugs' network (ADR-0004's amendments #8 and #9, [[lan-power-plugs]], [[plugs-on-wallbee]]): the
# two power plugs on HouseWiFi (VLAN 36), reached from Daniel's two desks through wallbee, a box on 36
# on no smart plug (Daniel, 2026-11-12: *"B - wallbee is not on a plug"*) — buildpi until then
# (control/lan, "The power plugs"). The printers' mold: each plug one host resource at its DHCP
# reservation, wallbee its one router, and who reaches them is acc_plugs_tcp (policies.tf) — tcp/80,
# the page and the calls it makes. Nothing else on 36 is routed. The ⚠ above holds for res_plug_* too.
#
#   * masquerade = true — 36 knows no way back to the mesh, so a plug sees wallbee's own address.
#   * peer, not peer_groups — one router (Daniel, 2026-10-29: *"buildpi, no second router"*; the one
#     router became wallbee on 2026-11-12); while wallbee is dark the pages are too, and the way in is a
#     tunnel through another box on 36 (control/lan).

resource "netbird_network" "plugs" {
  name        = "plugs"
  description = "The two power plugs on HouseWiFi (VLAN 36), routed through wallbee — ADR-0004 #8, #9"
}

# One router object since the plugs' network was made: on 2026-11-12 its peer went from buildpi to
# wallbee, updated in place — the `moved` block below carries the old name's state (the plan read 0 to
# add, 2 to change, 0 to destroy).
resource "netbird_network_router" "plugs_wallbee" {
  network_id = netbird_network.plugs.id
  peer       = data.netbird_peer.wallbee.id # groups.tf
  masquerade = true
  metric     = 9999
  enabled    = true
}

moved {
  from = netbird_network_router.plugs_buildpi
  to   = netbird_network_router.plugs_wallbee
}

resource "netbird_network_resource" "plug_gear" {
  network_id  = netbird_network.plugs.id
  name        = "plug-gear"
  description = "Shelly Plug M Gen3 (00-00-5E-00-53-03) powering the network gear, reserved at .36.20"
  address     = "192.168.36.20/32"
  groups      = [netbird_group.res_plug_gear.id]
  enabled     = true
}

resource "netbird_network_resource" "plug_estate" {
  network_id  = netbird_network.plugs.id
  name        = "plug-estate"
  description = "Shelly Plug M Gen3 (00-00-5E-00-53-02) powering msa2, nas and kopia, reserved at .36.21"
  address     = "192.168.36.21/32"
  groups      = [netbird_group.res_plug_estate.id]
  enabled     = true
}

# The Hue's network (ADR-0093's amendment #10, [[lan-hue-phones]]): the Hue bridge, wired to switch port 4
# on the smart-home network (VLAN 31), reached from Daniel's and Robin's phones through probepi — Daniel,
# 2026-11-06: *"1. Yes 2. Both pixels only (mine and robins) 3. As recommended"*, and a network of its own
# rather than a fourth resource in `printers` (2026-11-21). The printers' mold: the bridge one host resource
# at its DHCP reservation (control/lan, "The Hue"), probepi its one router, and who reaches it is
# acc_hue_tcp (policies.tf) — tcp/443 alone. Nothing else on 31 is routed. The ⚠ above holds for res_hue.
#
#   * masquerade = true — 31 knows no way back to the mesh, so the bridge sees probepi's own address.
#   * peer, not peer_groups — one router; while probepi is dark the app takes Hue's cloud, which answers
#     too (measured 2026-11-21), and nothing pages for it but probepi's own row (*"5. No alert"*).
#   * This network leaves when the bridge moves alone onto network 35 ([[hue-internet-only]], Daniel).

resource "netbird_network" "hue" {
  name        = "hue"
  description = "The Hue bridge on the smart-home network (VLAN 31), routed through probepi — ADR-0093 #10"
}

resource "netbird_network_router" "hue_probepi" {
  network_id = netbird_network.hue.id
  peer       = data.netbird_peer.probepi.id # groups.tf
  masquerade = true
  metric     = 9999
  enabled    = true
}

resource "netbird_network_resource" "hue_bridge" {
  network_id  = netbird_network.hue.id
  name        = "hue-bridge"
  description = "Hue Bridge v2 (00-00-5E-00-53-16), wired on switch port 4, reserved at .31.2"
  address     = "192.168.31.2/32"
  groups      = [netbird_group.res_hue.id]
  enabled     = true
}
