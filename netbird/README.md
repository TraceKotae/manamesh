# netbird/ — Terraform for the NetBird mesh (ADR-0013)

Groups (`host_*`, `scar_*`, `frd_*`, `acc_*`, `srv_acc_*`, …), per-peer setup
keys, one-way per-protocol policies, posture checks (the `acc_baseline` floor on
human policies), the `manamesh.org` split-horizon DNS zone, and the account-wide
settings this estate pins (`account-settings.tf`) — all applied with the
`netbirdio/netbird` provider.

`account-settings.tf` is deliberately **partial**: the provider re-sends every
attribute the block does not name at its live value, so naming one setting is
safe — and equally, a setting not named there is not enforced and a dashboard
edit to it survives the reconcile. The file lists what is live-but-undeclared.

Authored in **Phase 2** (see `../implementation-checklist.md`). The single manual
dashboard step is creating the service-user API token Terraform authenticates with.
