# A COMPUTED group: its members are srv_acc_beta's (gamma, seeded by gamma's key) — the deriver must
# follow `netbird_group.X.peers`, or the forbidden path below hides behind it.
resource "netbird_group" "acc_epsilon" {
  peers = sort(netbird_group.srv_acc_beta.peers)
}
