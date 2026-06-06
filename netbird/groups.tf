# Groups (ADR-0013). Referenced by ID from setup keys (auto_groups) and policies
# (sources/destinations). Group membership itself is seeded by setup keys at peer
# registration — not set here.

# --- Identity groups: what a peer IS (exactly one per peer) ---
resource "netbird_group" "host_msa2" { name = "host_msa2" }
resource "netbird_group" "host_nas" { name = "host_nas" }
resource "netbird_group" "host_kopia" { name = "host_kopia" }
resource "netbird_group" "hosts" { name = "hosts" } # aggregate; every host_* also joins it

resource "netbird_group" "frd_me_nixmain" { name = "frd_me_nixmain" } # admin workstation identity

# --- Capability groups: what a peer MAY REACH (policy sources; suffix = target) ---
resource "netbird_group" "srv_acc_nas_nfs" { name = "srv_acc_nas_nfs" } # -> host_nas:2049
resource "netbird_group" "srv_acc_kopia" { name = "srv_acc_kopia" }     # -> host_kopia:51515
resource "netbird_group" "admin" { name = "admin" }                     # -> hosts:22
