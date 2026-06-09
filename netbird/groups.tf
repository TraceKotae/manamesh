# Groups (ADR-0013). Referenced by ID from setup keys (auto_groups) and policies
# (sources/destinations). Group membership itself is seeded by setup keys at peer
# registration — not set here.

# --- Identity groups: what a peer IS (exactly one per peer) ---
resource "netbird_group" "host_msa2" { name = "host_msa2" }
resource "netbird_group" "host_nas" { name = "host_nas" }
resource "netbird_group" "host_kopia" { name = "host_kopia" }
resource "netbird_group" "hosts" { name = "hosts" } # aggregate; every host_* also joins it

resource "netbird_group" "frd_me_nixmain" { name = "frd_me_nixmain" } # admin workstation identity
resource "netbird_group" "frd_me_rpi5" { name = "frd_me_rpi5" }       # Pi control node (terraform runner; NOT admin — off the deploy/host-SSH path)

# --- Capability groups: what a peer MAY REACH (policy sources; suffix = target) ---
resource "netbird_group" "srv_acc_nas_nfs" { name = "srv_acc_nas_nfs" } # -> host_nas:2049
resource "netbird_group" "srv_acc_kopia" { name = "srv_acc_kopia" }     # -> host_kopia:51515
resource "netbird_group" "admin" { name = "admin" }                     # -> hosts:22
resource "netbird_group" "acc_gitlab" { name = "acc_gitlab" }           # -> scar_gitlab:443 (GitLab web/API/registry, H2S)

# --- Service sidecar identities (scar_<svc>): one per pod, the policy DESTINATION ---
resource "netbird_group" "scar_hello" { name = "scar_hello" }   # throwaway Phase-5.1 TLS/DNS e2e proof; remove with the hello pod
resource "netbird_group" "scar_gitlab" { name = "scar_gitlab" } # GitLab omnibus pod (bundled nginx serves web + registry on :443)
