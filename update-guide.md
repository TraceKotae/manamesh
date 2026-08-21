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
  Since 2026-08-21 the press's picker moves the gitlab pair together, one legal hop
  per press ([[gitlab-update-path]], ADR-0075 amendment) — hand gitlab MRs remain
  first-class and keep the lockstep themselves.
- **`flake.lock` moves by `nix flake update`** in an MR; kernel/OS moves ride the normal
  deploy + ADR-0021 staging until always-`boot` lands with the press.
- The forge CI variables `RENOVATE_TOKEN` / `RENOVATE_GITHUB_COM_TOKEN` and the retired
  bot identities stay live but unconsumed until [[update-one-press]] inherits or deletes
  them — do not read their presence as a live lane, and do not delete them ahead of it.

## During a press — reading the board (measured 2026-08-20/21, Daniel's option-4 call)

Converge-window reds are **load, not outage**: a box switching its own generation
starves its publisher (watchpi's measured worst case: 7m38s converge on 1 GB, Gatus
starved, multi-row red storm, self-cleared), and heartbeat rows lapse during the
deploy-poke churn, then clear on the next 5-min push. Rule: reds that appear while a
box is converging/rebooting and clear within ~2 heartbeat leashes are noise — verify
by timestamps after the run, never by colors during it. A red that OUTLIVES its box's
converge is real (2026-08-21's example: nas's boot-time `kopia-connect` losing the
5.6/5.7 wave race and staying `failed` — see [[update-one-press]] Log). watchpi-specific:
its own converge is the estate's blind window — when its repo joins the press resolve,
order it so that window overlaps no other box's apply. The structural fix (no on-box
assemble at all) is [[buildpi-prebuilt-systems]].
