resource "netbird_policy" "srv_acc_beta_tcp" {
  rule {
    sources      = [netbird_group.srv_acc_beta.id]
    destinations = [netbird_group.scar_beta.id]
  }
}
