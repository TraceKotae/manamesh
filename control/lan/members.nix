# control/lan/members.nix — who belongs on the two networks msa2's stranger check watches:
# HouseWiFi (36) and the smart-home network 31 (SmartWiFi and switch port 4).
#
# Anything else the controller lists on 36 or 31, or a device here seen on the other of the two,
# is paged to Daniel on ntfy (`lan-stranger` in hosts/msa2/omada-stats.nix; ADR-0004 #6). A device
# that joins either network for good gets its line here in the same change, or it is paged at the
# next hourly check. MACs as the controller writes them: upper case, dashes — the Wi-Fi ones are
# the MACs the PPSK entries bind (control/lan/README.md, "Wi-Fi"), each name the entry's.
{
  "36" = {
    "00-00-5E-00-53-04" = "buildpi";
    "00-00-5E-00-53-05" = "forgepi";
    "00-00-5E-00-53-0C" = "nixci";
    "00-00-5E-00-53-0F" = "watchpi"; # its standby Wi-Fi; the wire is on 26
    "00-00-5E-00-53-01" = "wallpi"; # its USB adapter, the one radio it uses since 2026-10-24
    "00-00-5E-00-53-0E" = "wallpi"; # its onboard radio, off since; no entry binds it, the controller still knows it on 36
    "00-00-5E-00-53-03" = "plug-gear";
    "00-00-5E-00-53-02" = "plug-estate";
    "00-00-5E-00-53-10" = "route36pi"; # the reaper's old board, a Pi 3 B+ (manamesh [[pi-consolidation]])
    "00-00-5E-00-53-14" = "forgebee"; # the Beelink taking the forge over, its CNVi radio's own MAC (manamesh [[beelinks-on-mesh]])
    "00-00-5E-00-53-13" = "wallbee"; # the Beelink taking the wall and Gatus over, its CNVi radio's own MAC (manamesh [[beelinks-on-mesh]])
  };
  "31" = {
    "00-00-5E-00-53-06" = "bambu-a1";
    "00-00-5E-00-53-0B" = "bambu-h2d";
    "00-00-5E-00-53-0D" = "hp-officejet";
    "00-00-5E-00-53-12" = "probepi"; # its Wi-Fi; the wire (00-00-5E-00-53-11) is no member
    "00-00-5E-00-53-16" = "hue-bridge"; # wired, switch port 4
  };
}
