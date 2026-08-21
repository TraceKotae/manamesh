resource "netbird_setup_key" "gamma" {
  auto_groups = [
    netbird_group.scar_gamma.id,
    netbird_group.srv_acc_beta.id,
  ]
}
