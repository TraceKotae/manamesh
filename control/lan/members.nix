# control/lan/members.nix — who belongs on the two networks msa2's stranger check watches:
# HouseWiFi (36) and the smart-home network 31 (SmartWiFi, its Wi-Fi alone since switch
# port 4 moved the Hue bridge onto 23, which this check does not watch — ADR-0004 #11).
#
# Anything else the controller lists on 36 or 31, or a device here seen on the other of the two,
# is paged to Daniel on ntfy (`lan-stranger` in hosts/msa2/omada-stats.nix; ADR-0004 #6). A device
# that joins either network for good gets its line here in the same change, or it is paged at the
# next hourly check. MACs as the controller writes them: upper case, dashes — the Wi-Fi ones are
# the MACs the PPSK entries bind (control/lan/README.md, "Wi-Fi"), each name the entry's.
{
  "36" = {
    "00-00-5E-00-53-0C" = "nixci";
    "00-00-5E-00-53-03" = "plug-gear";
    "00-00-5E-00-53-02" = "plug-estate";
    "00-00-5E-00-53-14" = "forgebee"; # the forge's Beelink, its CNVi radio's own MAC (manamesh [[beelinks-on-mesh]])
    "00-00-5E-00-53-13" = "wallbee"; # the wall's and Gatus's Beelink, its CNVi radio's own MAC (manamesh [[beelinks-on-mesh]])
  };
  "31" = {
    "00-00-5E-00-53-06" = "bambu-a1";
    "00-00-5E-00-53-0B" = "bambu-h2d";
    "00-00-5E-00-53-0D" = "hp-officejet";
    "00-00-5E-00-53-12" = "probepi"; # its Wi-Fi; the wire (00-00-5E-00-53-11) is no member
  };
}
