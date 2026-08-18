# Applying Updates

**Interim posture (since 2026-08-18):** the estate has **no automated update
mechanism** — Renovate, the update train, the pin-bot, the tier labels and both press
lanes were retired on purpose, *before* their replacement exists
([[retire-renovate-and-train]], ADR-0073). Being days behind is the accepted state
while the one-press update job is built, not a defect to fix (Daniel's call,
2026-08-16). The old machinery's operating manual left with it; the historical record
is in git and in `docs/tasks/done/`.

## What replaces it

ADR-0073 and the [[estate-nix-native]] arc: a single `manamesh-update.service` on msa2
— timer and hub button both `systemctl start` it — that resolves ONE nixpkgs rev plus
a prefetch pass over every declared image pin into **one commit**, gates it, builds
it, snapshots + backs up everything, then reboots the estate in waves. The mechanism
task is [[update-one-press]]; read it (and its parent) before building or touching
anything update-shaped.

## Until the press lands — the manual rules

- **A bump is a deliberate MR** like any other change: literal `tag@sha256:` digests in
  compose/nix, one concern per MR, outcome-verified after the deploy.
- **Keep declared pairs in lockstep by hand** — the known ones: `app/kestra/compose.yaml`'s
  server image ↔ `hosts/msa2/services.nix` `kestraImage` (CLI), and gitlab-ee ↔
  gitlab-runner (the `gitlab-ticket` gate still enforces admissibility of those MRs).
- **`flake.lock` moves by `nix flake update`** in an MR; kernel/OS moves ride the normal
  deploy + ADR-0021 staging until always-`boot` lands with the press.
- The forge CI variables `RENOVATE_TOKEN` / `RENOVATE_GITHUB_COM_TOKEN` and the retired
  bot identities stay live but unconsumed until [[update-one-press]] inherits or deletes
  them — do not read their presence as a live lane, and do not delete them ahead of it.
