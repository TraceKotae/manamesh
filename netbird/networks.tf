# netbird/networks.tf — the printers' network (ADR-0093's amendment of 2026-10-17, [[probepi-printing]]):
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
#     "The printers' network").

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
