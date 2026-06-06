# netbird/ — Terraform for the NetBird mesh (ADR-0013)

Groups (`host_*`, `scar_*`, `acc_*`, `srv_acc_*`, …), per-host/per-service setup
keys, one-way per-protocol policies, and the `manamesh.org` split-horizon DNS
zone — all applied with the `netbirdio/netbird` provider.

Authored in **Phase 2** (see `../implementation-checklist.md`). The single manual
dashboard step is creating the service-user API token Terraform authenticates with.
